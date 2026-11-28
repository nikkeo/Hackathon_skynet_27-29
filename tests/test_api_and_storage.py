import asyncio
import copy
import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from conftest import FakeClient, analysis_for
from skynet_signal.api import create_app
from skynet_signal.cli import parser, run
from skynet_signal.contracts import Conversation
from skynet_signal.analytics import dashboard
from skynet_signal.evaluation import classification_scores, evaluate


def test_empty_startup_and_safe_static_files(pipeline):
    with TestClient(create_app(pipeline.settings, pipeline=pipeline)) as client:
        assert client.get("/api/health").json()["automatic_processing"] is False
        stats = client.get("/api/status").json()
        assert stats["storage"]["conversations"] == 0 and stats["storage"]["analyses"] == 0
        assert "unit-test-placeholder" not in json.dumps(stats)
        assert client.get("/api/dashboard?top=3").status_code == 200
        assert client.get("/api/dashboard?top=5").status_code == 200
        assert client.get("/api/dashboard?top=4").status_code == 422
        assert client.get("/api/dashboard?month=2026-99").status_code == 422
        assert client.get("/").status_code == 200
        assert client.get("/assets/app.js").status_code == 200
        assert client.get("/mock").status_code == 200
        assert client.get("/.env").status_code == 404
        assert client.get("/assets/../.env").status_code == 404
    assert not pipeline.client.calls


def test_import_and_enqueue_never_execute(pipeline, conversation, capsys):
    with TestClient(create_app(pipeline.settings, pipeline=pipeline)) as client:
        assert client.post("/api/conversations", json=conversation.model_dump(mode="json")).status_code == 201
        assert client.get("/api/filters").json()["conversation_count"] == 1
        response = client.post("/api/batches", json={"conversation_ids": [conversation.conversation_id]})
        assert response.status_code == 201
        batch = response.json()
        assert batch["status"] == "queued" and not pipeline.client.calls
        # CLI worker defaults to a read-only preview, even with a configured key.
        run(parser().parse_args(["worker", batch["id"]]), pipeline.settings)
        assert '"executed": false' in capsys.readouterr().out
        assert pipeline.store.counts()["analyses"] == 0


def test_import_is_atomic_and_inputs_are_validated(store, conversation):
    store.import_conversations([conversation])
    second = conversation.model_copy(update={"conversation_id": "UNIT-002"})
    changed = conversation.model_copy(update={"employee_name": "Другое имя"})
    with pytest.raises(ValueError, match="conflict"):
        store.import_conversations([second, changed])
    assert store.conversation("UNIT-002") is None
    bad = conversation.model_dump(mode="json")
    bad["utterances"].append(bad["utterances"][0])
    with pytest.raises(ValidationError):
        Conversation.model_validate(bad)


def test_metrics_use_applicable_cases_and_exclude_eval_data(pipeline, conversation):
    records = [conversation.model_copy(update={"conversation_id": f"UNIT-{i:03}", "dataset_split": "evaluation_candidate" if i==3 else "demo"}) for i in range(1,4)]
    outputs = [analysis_for(c) for c in records]
    outputs[0]["outcome"]["value"] = "application_agreed"
    outputs[1]["criteria"]["price_transparency"] = {"status": "not_applicable", "reason": "Не обсуждали.", "evidence_turn_ids": []}
    outputs[1]["what_is_good"] = []
    pipeline.store.import_conversations(records)
    pipeline.client = FakeClient(outputs)
    batch = pipeline.enqueue("analyze", [c.conversation_id for c in records])
    asyncio.run(pipeline.run_batch(batch["id"], limit=3))
    result = dashboard(pipeline, employee_id=conversation.employee_id)
    assert result["summary"]["included_conversations"] == 2
    assert result["summary"]["outcome_rates"]["application_agreed"] == .5
    price = next(i for i in result["what_is_good"] if i["code"] == "price_transparency")
    assert price["evaluated_count"] == 1 and price["rate"] == 1
    assert dashboard(pipeline, dataset_split="evaluation_candidate")["summary"]["total_conversations"] == 1


def test_offline_eval_reports_missing_and_draft_references(pipeline, conversation, tmp_path):
    folder = tmp_path / "references"
    folder.mkdir()
    (folder / "splits.json").write_text(json.dumps({"splits": {"holdout": [conversation.conversation_id, "UNIT-MISSING"]}, "few_shot_ids": []}))
    refs = [{"conversation_id": c, "review_status": "pending_user_review", "expected": analysis_for(conversation)} for c in [conversation.conversation_id, "UNIT-MISSING"]]
    (folder / "annotations.draft.jsonl").write_text("\n".join(json.dumps(r) for r in refs))
    pipeline.settings.evaluation_directory = folder
    before = evaluate(pipeline)
    assert before["scored_cases"] == 0 and before["metrics"]["outcome"]["accuracy"] is None
    pipeline.store.import_conversations([conversation])
    batch = pipeline.enqueue("analyze", [conversation.conversation_id])
    asyncio.run(pipeline.run_batch(batch["id"]))
    after = evaluate(pipeline)
    assert after["coverage"] == .5 and not after["human_gold"]
    assert after["metrics"]["outcome"]["accuracy"] == 1
    assert after["missing"][0]["conversation_id"] == "UNIT-MISSING"
    assert classification_scores([])["macro_f1"] is None
    refs[0]["rubric_version"] = "outdated-rubric"
    (folder / "annotations.draft.jsonl").write_text("\n".join(json.dumps(r) for r in refs))
    stale = evaluate(pipeline)
    assert stale["scored_cases"] == 0
    assert stale["missing"][0]["reason"] == "reference_rubric_version_mismatch"
