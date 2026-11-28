import copy
import importlib.util
import json
from pathlib import Path
import hashlib

import pytest

from skynet_signal.config import ROOT
from skynet_signal.validation import ResultValidationError, validate_analysis
from skynet_signal.agent_handoff import prepare
from skynet_signal.pipeline import Pipeline


def runner():
    spec = importlib.util.spec_from_file_location("bulk_runner", ROOT / "scripts/bulk_agent_runner.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_portable_validation_matches_server_for_semantic_links(analysis, conversation, assets):
    validator = runner()
    validator.validate(analysis, conversation.prompt_input(), assets.schema)
    variants = []
    wrong_id = copy.deepcopy(analysis)
    wrong_id["conversation_id"] = "OTHER"
    variants.append(wrong_id)
    unknown_evidence = copy.deepcopy(analysis)
    unknown_evidence["outcome"]["evidence_turn_ids"] = ["u99"]
    variants.append(unknown_evidence)
    absent_good = copy.deepcopy(analysis)
    absent_good["what_is_good"] = []
    variants.append(absent_good)
    empty_evidence = copy.deepcopy(analysis)
    empty_evidence["criteria"]["price_transparency"]["evidence_turn_ids"] = []
    variants.append(empty_evidence)
    extra_field = copy.deepcopy(analysis)
    extra_field["fabricated"] = True
    variants.append(extra_field)
    for value in variants:
        with pytest.raises(ValueError):
            validator.validate(value, conversation.prompt_input(), assets.schema)
        with pytest.raises(ResultValidationError):
            validate_analysis(value, conversation, assets.schema)


def test_queue_resumes_skips_only_valid_answers(tmp_path, analysis, conversation, assets):
    validator = runner()
    (tmp_path / "response_schema.json").write_text(json.dumps(assets.schema))
    tasks = []
    for name in ["valid", "invalid", "pending"]:
        folder = tmp_path / name
        folder.mkdir()
        tasks.append({"folder": name})
        (folder / "task.json").write_text(json.dumps({"messages": [
            {"role": "user", "content": json.dumps(conversation.prompt_input())}]}))
    (tmp_path / "valid/answer.json").write_text(json.dumps(analysis))
    (tmp_path / "invalid/answer.json").write_text('{}')
    pending, invalid, count = validator.scan(tmp_path, {"tasks": tasks})
    assert count == 1
    assert [task["folder"] for task in pending] == ["pending"]
    assert [task["folder"] for task in invalid] == ["invalid"]


def test_bulk_publication_waits_for_complete_valid_set_and_is_idempotent(tmp_path, settings, conversation, analysis):
    from conftest import analysis_for
    spec = importlib.util.spec_from_file_location("bulk_import", ROOT / "scripts/import_demo_run.py")
    importer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(importer)
    settings = settings.model_copy(update={"execution_backend": "agent", "database_path": tmp_path / "main.sqlite3"})
    main = Pipeline(settings)
    main.store.initialize()
    staging = Pipeline(settings.model_copy(update={"database_path": tmp_path / "stage/db.sqlite3"}))
    staging.store.initialize()
    second = conversation.model_copy(update={"conversation_id": "UNIT-002"})
    staging.store.import_conversations([conversation, second])
    root = tmp_path / "public"
    tasks = [prepare(staging, kind="analyze", conversation_id=c.conversation_id,
                     destination=root/c.conversation_id) for c in [conversation, second]]
    (root / "README.md").write_text("Unit test package")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"database_path": str(staging.store.path),
        "main_database_path": str(main.store.path), "destination": str(root),
        "assets_signature": staging.assets.signature, "tasks": tasks,
        "root_file_hashes": {"README.md": hashlib.sha256((root/"README.md").read_bytes()).hexdigest()}}))
    (root/conversation.conversation_id/"answer.json").write_text(json.dumps(analysis))
    options = dict(execute=True, publish=True, output=tmp_path/"report.json", settings=settings)
    blocked = importer.import_run(manifest, **options)
    assert blocked["write_blocked"] and blocked["missing"] == 1
    assert main.store.counts()["analyses"] == staging.store.counts()["analyses"] == 0
    (root/second.conversation_id/"answer.json").write_text('{}')
    invalid = importer.import_run(manifest, **options)
    assert invalid["invalid"] == 1 and invalid["write_blocked"]
    assert main.store.counts()["analyses"] == 0
    (root/second.conversation_id/"answer.json").write_text(json.dumps(analysis_for(second)))
    result = importer.import_run(manifest, **options)
    assert result["published"] == result["accepted"] == 2
    assert main.store.counts()["analyses"] == main.store.counts()["conversations"] == 2
    assert main.store.counts()["judgments"] == 0
    again = importer.import_run(manifest, **options)
    assert again["published"] == 2 and main.store.counts()["analyses"] == 2
