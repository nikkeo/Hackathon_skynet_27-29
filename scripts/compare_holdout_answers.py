"""Compare external analyzer answers with explicitly unapproved assistant labels."""
import argparse
from collections import Counter
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from skynet_signal.agent_handoff import accept
from skynet_signal.config import Settings
from skynet_signal.contracts import CRITERIA
from skynet_signal.pipeline import Pipeline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("runtime/holdout_v2/manifest.json"))
    parser.add_argument("--output", type=Path, default=Path("reports/holdout-v2"))
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    settings = Settings().model_copy(update={"execution_backend": "agent",
                                            "database_path": Path(manifest["database_path"])})
    service = Pipeline(settings)
    if service.assets.signature != manifest["assets_signature"]:
        raise ValueError("Configuration changed after holdout export")
    main_path = Path(manifest["main_database_path"]).resolve()
    if service.store.path == main_path:
        raise ValueError("Holdout must use a separate database")
    original = Pipeline(settings.model_copy(update={"database_path": main_path}))
    before = original.store.counts()
    raw_refs = [json.loads(line) for line in Path(manifest["assistant_draft"]["annotations"]).read_text().splitlines()]
    refs = {row["conversation_id"]: row for row in raw_refs}
    if len(refs) != len(raw_refs) or set(refs) != set(manifest["conversation_ids"]):
        raise ValueError("Reference IDs are duplicated or incomplete")
    rows, cases, pending = [], [], []
    fields = ["outcome", "sentiment_start", "sentiment_end", *CRITERIA]
    for task in manifest["tasks"]:
        folder = Path(task["destination"])
        metadata = folder / "run_metadata.json"
        options = dict(task_id=task["task_id"], answer_path=folder / "answer.json",
                       metadata_path=metadata if metadata.exists() else None)
        validation = accept(service, **options)
        answer = json.loads((folder / "answer.json").read_text())
        reference = refs[task["conversation_id"]]
        if reference["rubric_version"] != manifest["rubric_version"] or reference["human_approved"]:
            raise ValueError("This comparison expects the frozen, unapproved assistant draft")
        if reference["source_content_hash"] != manifest["source_hashes"][task["conversation_id"]]:
            raise ValueError("Reference source changed")
        if set(reference["fields"]) != set(fields):
            raise ValueError("Reference fields are incomplete")
        receipt = json.loads((service.store.path.parent / "agent_tasks" / (task["task_id"] + ".json")).read_text())
        turns = receipt["conversation"]["utterances"]
        for field in fields:
            ref = reference["fields"][field]
            pred = answer[field] if field in fields[:3] else answer["criteria"][field]
            value = pred["value"] if field in fields[:3] else pred["status"]
            if not set(ref["evidence_turn_ids"]) <= {turn["id"] for turn in turns}:
                raise ValueError("Unknown reference evidence ID")
            selected = set(ref["evidence_turn_ids"]) | set(pred["evidence_turn_ids"])
            rows.append({"conversation_id": task["conversation_id"], "field": field,
                "draft_value": ref["value"], "analyzer_value": value, "match": ref["value"] == value,
                "draft_evidence": ref["evidence_turn_ids"], "analyzer_evidence": pred["evidence_turn_ids"],
                "draft_reason": ref["reason"], "analyzer_reason": pred.get("reason", pred.get("note", "")),
                "previous_review_question": ref.get("review_question"),
                "quotes": [turn for turn in turns if turn["id"] in selected]})
        cases.append({"conversation_id": task["conversation_id"], "transcript": turns,
            "all_fields_match": all(row["match"] for row in rows if row["conversation_id"] == task["conversation_id"]),
            "identity_complete": validation["identity_complete"]})
        pending.append(options)
    # All inputs were validated before importing; only the separate holdout DB is used.
    for case, options in zip(cases, pending, strict=True):
        case["import"] = accept(service, **options, execute=True)
    differences = [row for row in rows if not row["match"]]
    metrics = {}
    for field in fields:
        selected = [row for row in rows if row["field"] == field]
        matched = sum(row["match"] for row in selected)
        metrics[field] = {"matched": matched, "total": len(selected), "agreement": matched / len(selected),
            "confusion": [dict(draft=draft, analyzer=pred, count=count) for (draft, pred), count
                          in Counter((row["draft_value"], row["analyzer_value"]) for row in selected).items()]}
    report = {"phase": "comparison_against_unapproved_assistant_draft", "human_gold": False,
        "rubric_version": manifest["rubric_version"], "assets_signature": manifest["assets_signature"],
        "case_count": len(cases), "validated_answers": len(pending), "field_count": len(rows),
        "matched_fields": sum(row["match"] for row in rows), "different_fields": len(differences),
        "field_agreement": sum(row["match"] for row in rows) / len(rows),
        "fully_matching_cases": sum(case["all_fields_match"] for case in cases),
        "cases_with_differences": sorted({row["conversation_id"] for row in differences}),
        "per_field": metrics, "differences": differences, "cases": cases,
        "limitations": ["Agreement with assistant draft is not accuracy against human gold.",
            "The reference remains frozen; no mismatch was automatically turned into an error.",
            "Only nine classification values per conversation are compared; not recommendation quality.",
            "Historical dataset availability prevents claiming a strictly secret holdout."]}
    assert original.store.counts() == before, "Main database changed during comparison"
    report["main_database_unchanged"] = True
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "comparison.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    workbook = Workbook()
    overview = workbook.active
    overview.title = "Итог"
    for row in [["Показатель", "Значение"], ["Статус", "Сравнение с черновиком ассистента, не точность по человеческому эталону"],
                ["Разговоров", len(cases)], ["Совпало полей", report["matched_fields"]],
                ["Всего полей", len(rows)], ["Расхождений", len(differences)],
                ["Совпадение", report["field_agreement"]], ["Полностью совпало разговоров", report["fully_matching_cases"]]]:
        overview.append(row)
    headers = ["Разговор", "Поле", "Черновик ассистента", "Анализатор", "Совпало", "Реплики черновика",
               "Реплики анализатора", "Объяснение черновика", "Объяснение анализатора", "Ранее отмеченный вопрос", "Цитаты"]
    for title, subset in [("Расхождения", differences), ("Все 180 оценок", rows)]:
        sheet = workbook.create_sheet(title)
        sheet.append(headers)
        for row in subset:
            sheet.append([row["conversation_id"], row["field"], row["draft_value"], row["analyzer_value"],
                "да" if row["match"] else "нет", ", ".join(row["draft_evidence"]), ", ".join(row["analyzer_evidence"]),
                row["draft_reason"], row["analyzer_reason"], row["previous_review_question"],
                "\n".join(f"{turn['id']} {turn['role']}: {turn['text']}" for turn in row["quotes"])])
    transcript = workbook.create_sheet("Разговоры")
    transcript.append(["Разговор", "Реплика", "Роль", "Текст"])
    for case in cases:
        for turn in case["transcript"]:
            transcript.append([case["conversation_id"], turn["id"], turn["role"], turn["text"]])
    for sheet in workbook:
        sheet.freeze_panes = "C2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.fill = PatternFill("solid", fgColor="17365D")
            cell.font = Font(color="FFFFFF", bold=True)
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 30
        for name in ["H", "I", "J", "K"]:
            sheet.column_dimensions[name].width = 65
        for row in sheet.iter_rows(min_row=2):
            sheet.row_dimensions[row[0].row].height = 100
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if isinstance(cell.value, str) and cell.value.startswith(("=", "+", "-", "@")):
                    cell.value = "'" + cell.value
    transcript.column_dimensions["D"].width = 110
    overview.column_dimensions["B"].width = 100
    workbook.save(args.output / "comparison.xlsx")
    lines = ["# Сравнение 20 разговоров с черновиком ассистента", "",
        f"Проверено ответов: {len(cases)}. Совпало {report['matched_fields']}/{len(rows)} полей ({report['field_agreement']:.1%}).",
        f"Полностью совпало разговоров: {report['fully_matching_cases']}/{len(cases)}.",
        "Это согласованность с неутверждённым черновиком, не точность относительно человеческого эталона.", "",
        "| Разговор | Поле | Черновик | Анализатор |", "|---|---|---|---|"]
    for row in differences:
        lines.append(f"| {row['conversation_id']} | {row['field']} | {row['draft_value']} | {row['analyzer_value']} |")
    lines += ["", "## Подробные расхождения", ""]
    for row in differences:
        lines.extend([f"### {row['conversation_id']} · {row['field']}", "",
            f"Черновик ({row['draft_value']}): {row['draft_reason']}", "",
            f"Анализатор ({row['analyzer_value']}): {row['analyzer_reason']}", ""])
        if row["previous_review_question"]:
            lines += ["Вопрос, отмеченный до сравнения: " + row["previous_review_question"], ""]
        for turn in row["quotes"]:
            lines += [f"> {turn['id']} {turn['role']}: {turn['text']}", ""]
    lines += ["Исходы и тональности проверяются отдельно от шести критериев.",
        "Тексты рекомендаций и семантика доказательств не оценивались автоматически этим сравнением.",
        "Результаты сохранены в отдельной holdout-базе, исходный черновик и основная база не изменены.", ""]
    (args.output / "summary.md").write_text("\n".join(lines))
    print(json.dumps({key: value for key, value in report.items() if key not in {"per_field", "differences", "cases", "limitations"}},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
