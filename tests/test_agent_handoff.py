import asyncio
import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest

from conftest import analysis_for
from test_pipeline import judgment
from skynet_signal import agent_handoff
from skynet_signal.analytics import dashboard
from skynet_signal.config import ROOT
from skynet_signal.openrouter import OpenRouterClient, ProviderError
from skynet_signal.pipeline import Pipeline
from skynet_signal.storage import Store
from skynet_signal.validation import ResultValidationError, validate_judgment


@pytest.fixture
def agent(settings, assets, tmp_path):
    settings.execution_backend = "agent"
    settings.database_path = tmp_path / "runtime/db.sqlite3"
    store = Store(settings.database_path)
    store.initialize()
    return Pipeline(settings, store=store, assets=replace(assets, signature="external-v2-test"))


def prepared(agent, conversation, tmp_path, suffix="analyze"):
    source = tmp_path / "inputs.jsonl"
    data = conversation.model_dump(mode="json")
    data["provenance"] = {"private_marker": "NEVER_EXPORT_PROVENANCE"}
    source.write_text(json.dumps(data) + "\n")
    return agent_handoff.prepare(agent, kind="analyze", destination=tmp_path / suffix,
                                  source=source, conversation_id=conversation.conversation_id)


def answer_file(task, value):
    path = Path(task["destination"]) / "answer.json"
    path.write_text(json.dumps(value))
    return path


def test_export_is_isolated_and_does_not_import_data(agent, conversation, tmp_path):
    task = prepared(agent, conversation, tmp_path)
    folder = Path(task["destination"])
    assert {p.name for p in folder.iterdir()} == {"task.json", "TASK.md", "RUN_METADATA.example.json", "ATTRIBUTION.md"}
    payload = json.loads((folder / "task.json").read_text())
    assert payload["messages"][-1]["content"] == json.dumps(conversation.prompt_input(), ensure_ascii=False)
    assert "NEVER_EXPORT_PROVENANCE" not in json.dumps(payload)
    assert "expected" not in payload and "source" not in payload and "employee_name" not in payload
    assert agent.store.counts() == dict.fromkeys(["conversations", "analyses", "judgments", "batches", "external_results"], 0)
    assert not (folder / "answer.json").exists()
    assert agent.client is None
    assert (agent_handoff.receipt_directory(agent) / (task["task_id"] + ".json")).exists()
    with pytest.raises(ValueError, match="already_exists"):
        agent_handoff.prepare(agent, kind="analyze", destination=folder, source=tmp_path/"inputs.jsonl", conversation_id=conversation.conversation_id)
    with pytest.raises(ValueError, match="outside_repository"):
        agent_handoff.prepare(agent, kind="analyze", destination=ROOT/"should-not-exist-agent-test", conversation_id=conversation.conversation_id)


def test_dry_run_atomic_import_and_idempotency(agent, conversation, tmp_path):
    task = prepared(agent, conversation, tmp_path)
    path = answer_file(task, analysis_for(conversation))
    preview = agent_handoff.accept(agent, task_id=task["task_id"], answer_path=path)
    assert preview["valid"] and not preview["imported"] and not preview["identity_complete"]
    assert agent.store.counts()["conversations"] == 0
    imported = agent_handoff.accept(agent, task_id=task["task_id"], answer_path=path, execute=True)
    assert imported["imported"] and not imported["cached"]
    assert agent.store.counts()["analyses"] == agent.store.counts()["external_results"] == 1
    result = agent.store.analysis(imported["result_id"])
    assert result["actual_model"] is None and result["usage"]["billing_unknown"]
    assert result["model"] == "agent:" + agent.settings.agent_analyzer_label
    repeated = agent_handoff.accept(agent, task_id=task["task_id"], answer_path=path, execute=True)
    assert repeated["cached"] and repeated["result_id"] == imported["result_id"]
    assert agent.store.counts()["analyses"] == 1
    assert dashboard(agent)["summary"]["included_conversations"] == 1
    altered = analysis_for(conversation)
    altered["outcome"]["value"] = "declined"
    path.write_text(json.dumps(altered))
    with pytest.raises(ValueError, match="already_imported"):
        agent_handoff.accept(agent, task_id=task["task_id"], answer_path=path, execute=True)
    assert agent.store.analysis(imported["result_id"])["result"]["outcome"]["value"] == "deferred"


def test_invalid_evidence_and_source_tampering_never_import(agent, conversation, tmp_path):
    task = prepared(agent, conversation, tmp_path)
    bad = analysis_for(conversation)
    bad["criteria"]["price_transparency"]["evidence_turn_ids"] = ["u99"]
    path = answer_file(task, bad)
    with pytest.raises(ResultValidationError):
        agent_handoff.accept(agent, task_id=task["task_id"], answer_path=path, execute=True)
    assert agent.store.counts()["conversations"] == 0
    path.write_text(json.dumps(analysis_for(conversation)))
    (Path(task["destination"])/"TASK.md").write_text("Modified instructions")
    with pytest.raises(ValueError, match="public_task_changed"):
        agent_handoff.accept(agent, task_id=task["task_id"], answer_path=path, execute=True)
    assert agent.store.counts()["analyses"] == 0


def test_configuration_changes_require_new_task(agent, conversation, tmp_path):
    task = prepared(agent, conversation, tmp_path)
    path = answer_file(task, analysis_for(conversation))
    changed = Pipeline(agent.settings, store=agent.store, assets=replace(agent.assets, signature="new"))
    with pytest.raises(ValueError, match="assets_changed"):
        agent_handoff.accept(changed, task_id=task["task_id"], answer_path=path, execute=True)
    assert agent.store.counts()["analyses"] == 0


def test_judge_round_trip_is_separate_and_affects_dashboard(agent, conversation, tmp_path):
    task = prepared(agent, conversation, tmp_path)
    accepted = agent_handoff.accept(agent, task_id=task["task_id"], answer_path=answer_file(task, analysis_for(conversation)), execute=True)
    aid = accepted["result_id"]
    before = copy.deepcopy(agent.store.analysis(aid)["result"])
    judge = agent_handoff.prepare(agent, kind="judge", analysis_id=aid, destination=tmp_path/"judge")
    public = json.loads((Path(judge["destination"])/"task.json").read_text())
    assert len(public["messages"]) == 2 and public["response_schema"]["properties"]["checks"]["minItems"] == 12
    assert "analyzer_output" in json.loads(public["messages"][-1]["content"])
    result = agent_handoff.accept(agent, task_id=judge["task_id"], answer_path=answer_file(judge, judgment(conversation, "fail")), execute=True)
    assert result["kind"] == "judge" and agent.store.counts()["judgments"] == 1
    assert agent.store.analysis(aid)["result"] == before
    assert dashboard(agent)["summary"]["needs_review"] == 1
    assert dashboard(agent)["summary"]["included_conversations"] == 0


def test_v2_requires_all_explicit_checks(conversation):
    verdict = judgment(conversation)
    verdict["checks"][3]["field_path"] = "/criteria"
    with pytest.raises(ResultValidationError) as caught:
        validate_judgment(verdict, conversation, analysis_for(conversation))
    assert any(i["code"] == "missing_explicit_field_check" for i in caught.value.issues)


def test_agent_mode_blocks_api_and_legacy_worker(agent):
    assert agent.settings.openrouter_api_key.get_secret_value()  # Even with an old key.
    with pytest.raises(ProviderError, match="external_agent_mode_no_api"):
        asyncio.run(OpenRouterClient(agent.settings).complete(model="unused", messages=[], schema={}, name="unused"))
    with pytest.raises(ValueError, match="network_worker_disabled"):
        asyncio.run(agent.run_batch("not-a-job"))
    with pytest.raises(ValueError, match="agent_mode_use_agent_prepare"):
        agent.enqueue("analyze", ["not-a-conversation"])


def test_database_v1_migration_preserves_conversations(agent, conversation):
    agent.store.import_conversations([conversation])
    with agent.store.connection() as db:
        db.execute("DROP TABLE external_results")
        db.execute("PRAGMA user_version=1")
    agent.store.initialize()
    agent.store.initialize()
    assert agent.store.counts()["conversations"] == 1
    assert agent.store.counts()["external_results"] == 0
