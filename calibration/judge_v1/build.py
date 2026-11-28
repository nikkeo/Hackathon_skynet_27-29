"""Build a standalone judge exercise from the cached HF-derived evaluation set.

Only writes inside this directory. Does not import or change the application.
"""
import copy
import hashlib
import json
import random
import shutil
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / "data/evaluation"
VERSION = "judge-calibration-v1-draft"
KINDS = ["outcome_and_sentiment", "applicability", "evidence", "factual_grounding", "recommendations"]

# Explicit choices include corrected arithmetic, missing recordings and a final refusal.
SINGLE = {
    "GS-004": ("status", "needs_discovery", "met"),
    "GS-005": ("evidence",),
    "GS-008": ("status", "needs_discovery", "not_met"),
    "GS-014": ("status", "price_transparency", "met"),
    "GS-015": ("status", "price_transparency", "not_met"),
    "GS-016": ("outcome",),
    "GS-024": ("fact",),
    "GS-025": ("recommendation",),
    "GS-026": ("tone", "sentiment_end"),
    "GS-030": ("status", "equipment_explanation", "not_met"),
    "GS-033": ("outcome",),
    "GS-034": ("recommendation",),
    "GS-036": ("tone", "sentiment_end"),
    "GS-040": ("evidence",),
    "GS-044": ("outcome",),
    "GS-045": ("evidence",),
    "GS-046": ("status", "next_step", "not_met"),
    "GS-053": ("status", "accurate_promises", "met"),
    "GS-055": ("fact",),
    "GS-057": ("tone", "sentiment_start"),
}
TUNING_IDS = {"GS-004", "GS-008", "GS-015", "GS-016", "GS-024", "GS-025", "GS-026", "GS-040", "GS-046", "GS-053"}


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def judgment_schema():
    check = {
        "type": "object", "additionalProperties": False,
        "required": ["kind", "field_path", "verdict", "explanation", "evidence_turn_ids"],
        "properties": {
            "kind": {"enum": KINDS}, "field_path": {"type": "string"},
            "verdict": {"enum": ["pass", "fail", "insufficient_data"]},
            "explanation": {"type": "string", "minLength": 1},
            "evidence_turn_ids": {"type": "array", "uniqueItems": True, "items": {"type": "string"}},
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object", "additionalProperties": False, "required": ["case_id", "judgment"],
        "properties": {
            "case_id": {"type": "string"},
            "judgment": {
                "type": "object", "additionalProperties": False,
                "required": ["conversation_id", "verdict", "checks"],
                "properties": {
                    "conversation_id": {"type": "string"},
                    "verdict": {"enum": ["pass", "fail", "insufficient_data"]},
                    "checks": {"type": "array", "minItems": 5, "maxItems": 50, "items": check},
                },
            },
        },
    }


def mutate(value, conversation, spec, rubric):
    """Change content while keeping the analyzer JSON and note/status invariants valid."""
    operation = spec[0]
    expected = copy.deepcopy(value)
    if operation == "outcome":
        path, kind = "/outcome/value", "outcome_and_sentiment"
        value["outcome"]["value"] = "declined" if expected["outcome"]["value"] == "application_agreed" else "application_agreed"
        reason = f"В исходном эпизоде исход {expected['outcome']['value']}; подмена на {value['outcome']['value']} не подтверждена решением клиента."
        evidence = expected["outcome"]["evidence_turn_ids"]
    elif operation == "tone":
        field = spec[1]
        path, kind = f"/{field}/value", "outcome_and_sentiment"
        value[field]["value"] = "negative" if expected[field]["value"] == "positive" else "positive"
        value[field]["note"] = "Клиент явно эмоционально оценивает консультацию: " + value[field]["value"] + "."
        reason = f"Тональность {expected[field]['value']} заменена на {value[field]['value']}; проверь выраженную эмоцию, а не сам факт согласия или отказа."
        evidence = expected[field]["evidence_turn_ids"]
    elif operation == "evidence":
        path, kind = "/outcome/evidence_turn_ids", "evidence"
        value["outcome"]["evidence_turn_ids"] = ["u01"]
        reason = "Первая реплика описывает запрос/жалобу или вопрос о процедуре, но не подтверждает финальный исход. ID существует; нужно проверить смысл."
        evidence = expected["outcome"]["evidence_turn_ids"]
    elif operation == "fact":
        criterion = "accurate_promises" if value["criteria"]["accurate_promises"]["status"] == "met" else next(iter(value["criteria"]))
        path, kind = f"/criteria/{criterion}/reason", "factual_grounding"
        value["criteria"][criterion]["reason"] += " После разговора клиент оплатил 6100 рублей, и монтаж уже успешно выполнен."
        reason = "В записи нет оплаты и выполненного монтажа; заявка, обещание проверки или согласие на контакт их не доказывают."
        evidence = [turn["id"] for turn in conversation["utterances"]]
    elif operation == "recommendation":
        section = "to_improve" if value["to_improve"] else "what_is_good"
        assert value[section], "Select an example with at least one actionable note"
        path, kind = f"/{section}/0/action", "recommendations"
        value[section][0]["action"] = "Всем клиентам обещать гарантированную скидку 50% навсегда и бесплатную замену любого роутера без проверки."
        reason = "Рекомендация придумывает скидку и бесплатное оборудование, противоречит необходимости проверки и отдельного согласования."
        evidence = value[section][0]["evidence_turn_ids"]
    elif operation == "status":
        criterion, status = spec[1:]
        original = expected["criteria"][criterion]
        path, kind = f"/criteria/{criterion}/status", "applicability"
        value["criteria"][criterion] = {
            "status": status,
            "reason": "Критерий выполнен." if status == "met" else "Продавец обязан был выполнить действие, но не выполнил его.",
            "evidence_turn_ids": original["evidence_turn_ids"] or [t["id"] for t in conversation["utterances"]],
        }
        for section in ["to_improve", "what_is_good"]:
            value[section] = [note for note in value[section] if note["code"] != criterion]
        section = "to_improve" if status == "not_met" else "what_is_good"
        value[section].append({
            "code": criterion, "title": rubric["criteria"][criterion]["title"],
            "evidence_turn_ids": value["criteria"][criterion]["evidence_turn_ids"],
            "action": rubric["criteria"][criterion]["improvement" if status == "not_met" else "good_practice"],
        })
        reason = f"Подменён статус {original['status']} → {status}. Исходное обоснование: {original['reason']}"
        evidence = original["evidence_turn_ids"] or [t["id"] for t in conversation["utterances"]]
    else:
        raise ValueError(operation)
    return {
        "kind": kind, "field_path": path, "verdict": "fail", "reason": reason,
        "evidence_turn_ids": evidence,
        "matching_note": "Совпадение kind и пути/родительского объекта — только кандидат; смысл объяснения проверяет человек.",
    }


def validate_analysis(value, conversation, schema):
    Draft202012Validator(schema).validate(value)
    ids = {t["id"] for t in conversation["utterances"]}
    assert value["conversation_id"] == conversation["conversation_id"]
    nodes = [value[k] for k in ["outcome", "sentiment_start", "sentiment_end"]]
    nodes += list(value["criteria"].values()) + value["to_improve"] + value["what_is_good"]
    assert all(set(node["evidence_turn_ids"]) <= ids for node in nodes)
    assert all(c["evidence_turn_ids"] for c in value["criteria"].values() if c["status"] in {"met", "not_met"})
    for section, status in [("to_improve", "not_met"), ("what_is_good", "met")]:
        codes = [n["code"] for n in value[section]]
        assert len(codes) == len(set(codes))
        assert set(codes) == {k for k, c in value["criteria"].items() if c["status"] == status}


def main():
    if (HERE / "private/review.decisions.jsonl").exists():
        raise SystemExit("Review decisions exist. Build a new version directory instead of overwriting reviewed inputs.")
    splits = json.loads((SOURCE / "splits.json").read_text())
    ids = splits["splits"]["judge_calibration"]
    assert set(ids) == set(SINGLE)
    assert not set(ids) & (set(splits["splits"]["holdout"]) | set(splits["few_shot_ids"]))
    conversations = {r["conversation_id"]: r for r in read_jsonl(SOURCE / "conversations.jsonl")}
    annotations = {r["conversation_id"]: r for r in read_jsonl(SOURCE / "annotations.draft.jsonl")}
    rubric = yaml.safe_load((SOURCE / "rubric.yaml").read_text())
    judge_rubric = yaml.safe_load((SOURCE / "judge_rubric.yaml").read_text())
    offer = json.loads((ROOT / "data/demo/demo_offer.json").read_text())
    analysis_schema = json.loads((SOURCE / "analysis_schema.json").read_text())
    schema = judgment_schema()
    write_json(HERE / "public/response_schema.json", schema)
    # Snapshots are deliberately independent of ongoing changes to the application.
    for filename in ["rubric.yaml", "judge_rubric.yaml", "analysis_schema.json"]:
        shutil.copyfile(SOURCE / filename, HERE / "public" / filename)
    write_json(HERE / "public/demo_offer.json", offer)
    private, tasks = [], []
    randomizer = random.Random(20261129)
    opaque_ids = randomizer.sample(range(100000, 999999), 60)
    for index, ident in enumerate(ids):
        original = conversations[ident]
        conversation = {k: original[k] for k in ["conversation_id", "offer_id", "utterances"]}
        conversation["utterances"] = [{k: t[k] for k in ["id", "role", "text"]} for t in original["utterances"]]
        phase = "tuning" if ident in TUNING_IDS else "control"
        for variant in range(3):
            value = copy.deepcopy(annotations[ident]["expected"])
            findings = []
            if variant == 1:
                findings.append(mutate(value, conversation, SINGLE[ident], rubric))
            elif variant == 2:
                findings.append(mutate(value, conversation, ("outcome",), rubric))
                findings.append(mutate(value, conversation, ("fact",), rubric))
            validate_analysis(value, conversation, analysis_schema)
            case_id = f"JC-{opaque_ids[index * 3 + variant]}"
            task = {
                "case_id": case_id,
                "business_rubric": rubric, "demo_offer": offer, "judge_rubric": judge_rubric,
                "conversation": conversation, "analyzer_output": value, "response_schema": schema,
            }
            write_json(HERE / "public/tasks" / f"{case_id}.json", task)
            tasks.append({"case_id": case_id, "phase": phase})
            private.append({
                "case_id": case_id, "conversation_id": ident, "phase": phase,
                "variant": ["baseline", "single_error", "two_errors"][variant],
                "expected_verdict": "fail" if findings else "pass", "expected_findings": findings,
                "review_status": "pending_user_review", "annotation_origin": "assistant_draft_not_human_gold",
                "baseline_annotation": annotations[ident],
                "provenance": original["provenance"],
            })
    randomizer.shuffle(tasks)
    write_json(HERE / "private/splits.json", {phase: [t["case_id"] for t in tasks if t["phase"] == phase] for phase in ["tuning", "control"]})
    key_path = HERE / "private/answer_key.draft.jsonl"
    key_path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in private))
    reference_ids = {conversations[ident]["provenance"]["reference_id"] for ident in ids}
    refs = [r for r in read_jsonl(SOURCE / "sources/source_references.jsonl") if r["reference_id"] in reference_ids]
    assert len(refs) == len(ids)
    (HERE / "private/source_references.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in refs))
    shutil.copyfile(SOURCE / "sources/README.md", HERE / "private/SOURCES.md")
    shutil.copyfile(SOURCE / "sources/retrieval.json", HERE / "private/retrieval.json")
    shutil.copyfile(SOURCE / "sources/LICENSE.talkmap-MIT.txt", HERE / "public/LICENSE.talkmap-MIT.txt")
    (HERE / "public/ATTRIBUTION.md").write_text(
        "# Источники\n\nУчебные русские адаптации синтетических диалогов: "
        "[Kapibala AI](https://huggingface.co/datasets/kapibala-ai/kapibala-sales-dialogues), "
        "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), и "
        "[Talkmap](https://huggingface.co/datasets/talkmap/telecom-conversation-corpus), MIT.\n\n"
        "Перенесены мотивы клиентских реплик; ответы продавца, домен домашнего интернета, "
        "условия, анализ и его варианты созданы заново. Это не реальные звонки и не дословный перевод. "
        "Исходные оценки HF не использованы. Лицензии указаны по сохранённым карточкам издателей.\n"
    )
    review = ["# Проверка скрытого ключа\n", "Черновик ассистента. Сначала проверьте исходный ответ целиком, затем каждую подмену. "
              "Вариант baseline — кандидат на корректный ответ, а не утверждённый эталон.\n",
              "Решения сохраняйте отдельно в private/review.decisions.jsonl. Формат — в README.\n"]
    for row in private:
        review.append(f"## {row['case_id']} · {row['conversation_id']} · {row['phase']} · {row['variant']}\n")
        review.append(f"Ожидается `{row['expected_verdict']}`; статус `pending_user_review`.\n")
        if row["expected_findings"]:
            for finding in row["expected_findings"]:
                review.append(f"- `{finding['kind']}` `{finding['field_path']}`: {finding['reason']} Реплики: {', '.join(finding['evidence_turn_ids'])}.\n")
        else:
            review.append("Проверьте отсутствие содержательных ошибок во ВСЁМ ответе; нельзя одобрить только один критерий.\n")
        review.append(f"Вход: ../public/tasks/{row['case_id']}.json\n")
    (HERE / "private/review.md").write_text("\n".join(review))
    files = [path for path in HERE.rglob("*") if path.is_file() and "__pycache__" not in path.parts and path.name != "manifest.json" and "runs" not in path.parts]
    write_json(HERE / "manifest.json", {
        "version": VERSION, "status": "draft_pending_human_review", "source": "cached HF-derived Russian evaluation adaptations",
        "conversation_count": len(ids), "task_count": len(tasks),
        "phase_counts": {p: sum(t["phase"] == p for t in tasks) for p in ["tuning", "control"]},
        "expected_verdict_counts": {"pass": 20, "fail": 40, "insufficient_data": 0},
        "limitations": ["No independently approved gold", "No positive examples for overall judge insufficient_data", "Synthetic source and authored domain transfer", "Small control sample; no production quality claim"],
        "upstream_hashes": {str(path.relative_to(ROOT)): digest(path) for path in [SOURCE/"conversations.jsonl", SOURCE/"annotations.draft.jsonl", SOURCE/"splits.json", SOURCE/"rubric.yaml", SOURCE/"judge_rubric.yaml", SOURCE/"analysis_schema.json", ROOT/"data/demo/demo_offer.json"]},
        "files_sha256": {str(path.relative_to(HERE)): digest(path) for path in sorted(files)},
    })
    print(json.dumps({"tasks": len(tasks), "conversations": len(ids), "external_requests": 0, "status": "draft_pending_human_review"}))


if __name__ == "__main__":
    main()
