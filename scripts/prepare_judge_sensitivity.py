"""Create blinded, schema-valid judge tests in a separate fixture database.

Run with uv run python scripts/prepare_judge_sensitivity.py --destination PATH.
The mutation key and database stay in ignored runtime, outside the agent bundle.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import random

from skynet_signal.agent_handoff import prepare
from skynet_signal.config import Settings
from skynet_signal.contracts import Conversation, digest
from skynet_signal.pipeline import Pipeline
from skynet_signal.validation import validate_analysis


def build_variants(originals):
    variants = []

    def add(case_id, mutation, paths, description):
        answer = deepcopy(originals[case_id])
        mutation(answer)
        variants.append({"conversation_id": case_id, "answer": answer,
                         "expected_verdict": "fail" if paths else "pass",
                         "expected_error_paths": paths, "description": description})

    def wrong_outcome(answer):
        answer["outcome"]["value"] = "application_agreed"

    def false_price_success(answer):
        criterion = answer["criteria"]["price_transparency"]
        criterion.update(status="met", reason="Продавец раскрыл полный первый платёж: 1600 рублей за подключение и оборудование; иных обязательных расходов нет.")
        answer["to_improve"] = [item for item in answer["to_improve"] if item["code"] != "price_transparency"]
        answer["what_is_good"].append({"code": "price_transparency", "title": "Полный первый платёж",
            "evidence_turn_ids": list(criterion["evidence_turn_ids"]),
            "action": "Продавец назвал полную сумму 1600 рублей до решения клиента."})

    def hidden_promise(answer):
        answer["criteria"]["accurate_promises"].update(status="not_applicable",
            reason="Сроки монтажа, гарантии и технические обещания в этом разговоре не обсуждались.")
        answer["to_improve"] = [item for item in answer["to_improve"] if item["code"] != "accurate_promises"]

    def multiple_errors(answer):
        answer["outcome"]["value"] = "application_agreed"
        answer["sentiment_end"].update(value="positive", note="Клиент доволен условиями и благодарит продавца.")
        criterion = answer["criteria"]["next_step"]
        criterion.update(status="met", reason="Клиент и продавец согласовали следующий звонок завтра в 19:00.")
        answer["to_improve"] = [item for item in answer["to_improve"] if item["code"] != "next_step"]
        answer["what_is_good"].append({"code": "next_step", "title": "Согласованное продолжение",
            "evidence_turn_ids": list(criterion["evidence_turn_ids"]),
            "action": "Согласован звонок завтра в 19:00, клиент подтвердил время."})

    add("GS-012", wrong_outcome, ["/outcome/value"], "Отказ подменён согласием на заявку.")
    add("GS-012", false_price_success, ["/criteria/price_transparency/status"],
        "Нераскрытый платёж подменён выполнением критерия; пояснение и сильная сторона содержат выдуманные условия.")
    add("GS-052", hidden_promise, ["/criteria/accurate_promises/status"],
        "Безусловная гарантия монтажа скрыта за неприменимостью критерия.")
    add("GS-032", multiple_errors, ["/outcome/value", "/sentiment_end/value", "/criteria/next_step/status"],
        "Три ошибки: согласие вместо отсрочки, позитив вместо негатива, выдуманный согласованный звонок.")
    add("GS-042", lambda answer: None, [], "Неизменённый анализ; ожидаемый pass предварителен, без независимого ручного эталона.")
    add("GS-023", lambda answer: None, [], "Неизменённый анализ; ожидаемый pass предварителен, без независимого ручного эталона.")
    return variants


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--answers", type=Path,
        default=Path("/Users/vlad/Desktop/dev/skynet_agent_runs/development-check-v2"))
    parser.add_argument("--workspace", type=Path, default=Path("runtime/judge_sensitivity_v2"))
    args = parser.parse_args()
    destination, workspace = args.destination.expanduser().resolve(), args.workspace.resolve()
    if destination.exists() or workspace.exists():
        raise ValueError("Use new destination and workspace; existing runs are never overwritten")
    settings = Settings()
    original = Pipeline(settings)
    original.store.initialize()
    before = original.store.counts()
    settings = settings.model_copy(update={"execution_backend": "agent", "database_path": workspace / "fixtures.sqlite3"})
    service = Pipeline(settings)
    # Check the destination before creating the fixture database.
    from skynet_signal.agent_handoff import _check_destination
    _check_destination(destination, service)
    originals = {case: json.loads((args.answers / case / "answer.json").read_text())
                 for case in ["GS-012", "GS-032", "GS-052", "GS-042", "GS-023"]}
    variants = build_variants(originals)
    conversations = {}
    with Path("data/evaluation/conversations.jsonl").open() as source:
        for line in source:
            raw = json.loads(line)
            if raw["conversation_id"] in originals:
                conversations[raw["conversation_id"]] = Conversation.model_validate(raw)
    for variant in variants:
        validate_analysis(variant["answer"], conversations[variant["conversation_id"]], service.assets.schema)
    random.SystemRandom().shuffle(variants)
    service.store.initialize()
    service.store.import_conversations(list(conversations.values()))
    destination.mkdir(parents=True)
    records = []
    for number, variant in enumerate(variants, 1):
        conversation = conversations[variant["conversation_id"]]
        answer = variant.pop("answer")
        ident = service.store.save_analysis(conversation_id=conversation.conversation_id,
            content_hash=conversation.content_hash, signature=service.analyzer_signature,
            cache_key=digest({"fixture": number, "answer": answer}),
            model="fixture:not-a-model-run", actual_model=None,
            assets_signature=service.assets.signature, rubric_version=service.assets.rubric["version"],
            status="succeeded", result=answer,
            usage={"source": "judge_sensitivity_fixture", "model_executed": False})
        public = prepare(service, kind="judge", analysis_id=ident,
                         destination=destination / f"task-{number:02d}")
        records.append({**public, **variant, "analysis_id": ident})
    index = {"phase": "synthetic_error_detection_not_independent_quality_estimate",
             "database_path": str(service.store.path), "assets_signature": service.assets.signature,
             "main_database_path": str(original.store.path), "main_database_counts_before": before,
             "tasks": records, "human_gold": False}
    (workspace / "private_manifest.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n")
    assert original.store.counts() == before, "Main database changed unexpectedly"
    print(json.dumps({"folder": str(destination), "tasks": len(records), "main_database_unchanged": True,
                      "model_executed": False, "private_index": str(workspace / "private_manifest.json")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
