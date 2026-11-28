import asyncio
import copy
from dataclasses import replace

import pytest

from conftest import FakeClient, analysis_for
from skynet_signal.analytics import dashboard
from skynet_signal.pipeline import Pipeline, worker_lock
from skynet_signal.openrouter import ProviderError
from skynet_signal.validation import JUDGE_KINDS, ResultValidationError, validate_analysis, validate_judgment
from skynet_signal.contracts import CRITERIA


def test_persistent_batch_cache_and_resume(pipeline, conversation):
    other = conversation.model_copy(update={"conversation_id": "UNIT-002"})
    pipeline.store.import_conversations([conversation, other])
    pipeline.client = FakeClient([analysis_for(conversation), analysis_for(other)])
    batch = pipeline.enqueue("analyze", [conversation.conversation_id, other.conversation_id])
    assert not pipeline.client.calls
    first = asyncio.run(pipeline.run_batch(batch["id"], limit=1))
    assert first["status"] == "queued" and first["counts"] == {"completed": 1, "queued": 1}
    final = asyncio.run(pipeline.run_batch(batch["id"], limit=1))
    assert final["status"] == "completed"
    assert len(pipeline.client.calls) == 2
    repeated = pipeline.enqueue("analyze", [conversation.conversation_id])
    result = asyncio.run(pipeline.run_batch(repeated["id"]))
    assert result["counts"] == {"cached": 1}
    assert len(pipeline.client.calls) == 2


def test_invalid_result_is_saved_but_not_aggregated(pipeline, conversation, analysis):
    pipeline.store.import_conversations([conversation])
    bad = copy.deepcopy(analysis)
    bad["criteria"]["price_transparency"]["evidence_turn_ids"] = ["u99"]
    pipeline.client = FakeClient([bad, analysis])
    batch = pipeline.enqueue("analyze", [conversation.conversation_id])
    failed = asyncio.run(pipeline.run_batch(batch["id"]))
    assert failed["status"] == "partial_failed"
    attempt = pipeline.store.analysis(failed["items"][0]["result_id"])
    assert attempt["status"] == "failed" and attempt["result"] is None
    assert attempt["issues"][0]["code"] == "unknown_evidence_ids"
    stats = dashboard(pipeline)["summary"]
    assert stats["total_conversations"] == 1 and stats["included_conversations"] == 0
    assert stats["outcome_rates"]["unknown"] is None
    retried = asyncio.run(pipeline.run_batch(batch["id"], retry_failed=True))
    assert retried["counts"] == {"completed": 1}
    assert pipeline.store.counts()["analyses"] == 2


def test_assets_change_invalidates_job_and_cache(pipeline, conversation, analysis):
    pipeline.store.import_conversations([conversation])
    old = pipeline.enqueue("analyze", [conversation.conversation_id])
    changed = Pipeline(pipeline.settings, store=pipeline.store,
                       assets=replace(pipeline.assets, signature="another-version"), client=FakeClient([analysis]))
    with pytest.raises(ValueError, match="assets_changed"):
        asyncio.run(changed.run_batch(old["id"]))
    assert not changed.client.calls
    asyncio.run(pipeline.run_batch(old["id"]))
    assert dashboard(changed)["summary"]["analyzed_conversations"] == 0
    new = changed.enqueue("analyze", [conversation.conversation_id])
    asyncio.run(changed.run_batch(new["id"]))
    assert len(changed.client.calls) == 1


def judgment(conversation, verdict="pass"):
    checks = [("outcome_and_sentiment", "/" + k + "/value") for k in ["outcome", "sentiment_start", "sentiment_end"]]
    checks += [("applicability", "/criteria/" + k + "/status") for k in CRITERIA]
    checks += [(k, "") for k in ["evidence", "factual_grounding", "recommendations"]]
    return {"conversation_id": conversation.conversation_id, "verdict": verdict, "checks": [
        {"kind": kind, "field_path": pointer, "verdict": verdict if index == 0 else "pass",
         "explanation": "Контрольный тест.", "evidence_turn_ids": ["u01"]}
        for index, (kind, pointer) in enumerate(checks)]}


def test_judge_is_separate_and_flags_excluded(pipeline, conversation, analysis):
    pipeline.store.import_conversations([conversation])
    batch = pipeline.enqueue("analyze", [conversation.conversation_id])
    asyncio.run(pipeline.run_batch(batch["id"]))
    original = pipeline.store.latest_analysis(conversation.conversation_id, pipeline.analyzer_signature)
    assert pipeline.store.counts()["judgments"] == 0
    pipeline.client = FakeClient([judgment(conversation, "fail")])
    job = pipeline.enqueue("judge", [conversation.conversation_id])
    asyncio.run(pipeline.run_batch(job["id"]))
    assert pipeline.store.analysis(original["id"])["result"] == original["result"]
    summary = dashboard(pipeline)["summary"]
    assert summary["analyzed_conversations"] == 1 and summary["needs_review"] == 1
    assert summary["included_conversations"] == 0
    assert "analyzer_output" in pipeline.client.calls[0]["messages"][-1]["content"]
    assert "human_approved_reference" not in pipeline.client.calls[0]["messages"][-1]["content"]


def test_validation_rejects_note_mismatch_and_bad_judge(assets, conversation, analysis):
    bad = copy.deepcopy(analysis)
    bad["what_is_good"] = []
    with pytest.raises(ResultValidationError):
        validate_analysis(bad, conversation, assets.schema)
    verdict = judgment(conversation, "fail")
    verdict["verdict"] = "pass"
    with pytest.raises(ResultValidationError):
        validate_judgment(verdict, conversation, analysis)
    verdict = judgment(conversation)
    verdict["checks"][0]["field_path"] = "/invented"
    with pytest.raises(ResultValidationError):
        validate_judgment(verdict, conversation, analysis)


def test_one_worker_per_database(pipeline, conversation):
    pipeline.store.import_conversations([conversation])
    batch = pipeline.enqueue("analyze", [conversation.conversation_id])
    with worker_lock(pipeline.store):
        with pytest.raises(ValueError, match="worker_already_running"):
            asyncio.run(pipeline.run_batch(batch["id"]))
    assert not pipeline.client.calls


def test_configuration_error_stops_remaining_requests(pipeline, conversation):
    other = conversation.model_copy(update={"conversation_id": "UNIT-002"})
    pipeline.store.import_conversations([conversation, other])
    pipeline.client = FakeClient([ProviderError("authentication_failed")])
    batch = pipeline.enqueue("analyze", [conversation.conversation_id, other.conversation_id])
    result = asyncio.run(pipeline.run_batch(batch["id"], limit=2))
    assert result["counts"] == {"failed": 1, "queued": 1}
    assert len(pipeline.client.calls) == 1


def test_prompt_has_no_own_reference(assets, conversation, analysis):
    marker = copy.deepcopy(analysis)
    marker["sentiment_start"]["note"] = "DO_NOT_LEAK_CURRENT_ANSWER"
    assets.examples = [{"input": conversation.prompt_input(), "output": marker}]
    messages = assets.analyzer_messages(conversation)
    assert len(messages) == 2
    assert "DO_NOT_LEAK_CURRENT_ANSWER" not in str(messages)
    assert "employee_name" not in messages[-1]["content"]
    copied_input = copy.deepcopy(conversation.prompt_input())
    copied_input["conversation_id"] = "ANOTHER-ID"
    for index, turn in enumerate(copied_input["utterances"], 11):
        turn["id"] = f"u{index}"
    assets.examples = [{"input": copied_input, "output": marker}]
    assert "DO_NOT_LEAK_CURRENT_ANSWER" not in str(assets.analyzer_messages(conversation))
