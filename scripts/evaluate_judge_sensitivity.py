"""Validate external judge answers against the private synthetic-error key."""
import argparse
import json
from pathlib import Path

from skynet_signal.agent_handoff import accept
from skynet_signal.config import Settings
from skynet_signal.pipeline import Pipeline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path,
        default=Path("runtime/judge_sensitivity_v2/private_manifest.json"))
    parser.add_argument("--output", type=Path, default=Path("reports/judge-sensitivity-v2"))
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    settings = Settings().model_copy(update={"execution_backend": "agent",
        "database_path": Path(manifest["database_path"])})
    service = Pipeline(settings)
    if service.assets.signature != manifest["assets_signature"]:
        raise ValueError("Rules changed since export; do not mix configurations")
    main_db = Path(manifest["main_database_path"]).resolve()
    if service.store.path == main_db:
        raise ValueError("Fixture database must differ from main database")
    original = Pipeline(settings.model_copy(update={"database_path": main_db}))
    before = original.store.counts()
    pending, rows = [], []
    # Validate every answer before importing any of this run's judgments.
    for task in manifest["tasks"]:
        folder = Path(task["destination"])
        metadata = folder / "run_metadata.json"
        options = dict(task_id=task["task_id"], answer_path=folder / "answer.json",
                       metadata_path=metadata if metadata.exists() else None)
        validation = accept(service, **options)
        answer = json.loads((folder / "answer.json").read_text())
        errors = []
        for path in task["expected_error_paths"]:
            kind = "applicability" if path.startswith("/criteria/") else "outcome_and_sentiment"
            matches = [check for check in answer["checks"] if check["field_path"] == path
                       and check["kind"] == kind and check["verdict"] == "fail"]
            errors.append({"path": path, "detected": bool(matches), "matches": matches})
        rows.append({"task": folder.name, "conversation_id": task["conversation_id"],
            "expected_verdict": task["expected_verdict"], "actual_verdict": answer["verdict"],
            "verdict_matches": answer["verdict"] == task["expected_verdict"],
            "check_count": len(answer["checks"]), "injected_errors": errors,
            "all_injected_errors_detected": all(error["detected"] for error in errors),
            "non_pass_checks": [check for check in answer["checks"] if check["verdict"] != "pass"],
            "identity_complete": validation["identity_complete"]})
        pending.append(options)
    for row, options in zip(rows, pending, strict=True):
        row["import"] = accept(service, **options, execute=True)
    positive = [row for row in rows if row["expected_verdict"] == "fail"]
    controls = [row for row in rows if row["expected_verdict"] == "pass"]
    report = {"phase": manifest["phase"], "human_gold": False,
        "case_count": len(rows), "check_count": sum(row["check_count"] for row in rows),
        "corrupted_cases": len(positive),
        "corrupted_cases_rejected": sum(row["actual_verdict"] == "fail" for row in positive),
        "injected_errors": sum(len(row["injected_errors"]) for row in positive),
        "detected_errors": sum(error["detected"] for row in positive for error in row["injected_errors"]),
        "fully_detected_corrupted_cases": sum(row["all_injected_errors_detected"] for row in positive),
        "controls": len(controls), "controls_passed": sum(row["actual_verdict"] == "pass" for row in controls),
        "controls_with_fail": sum(any(check["verdict"] == "fail" for check in row["non_pass_checks"]) for row in controls),
        "controls_insufficient": sum(row["actual_verdict"] == "insufficient_data" for row in controls),
        "limitations": ["Six small development-derived cases, not an independent quality estimate.",
            "Expected control passes have no independent human approval.",
            "Only exact field and check-kind matches count as detected injected errors.",
            "Repeated manifestations of one injected error are not separate root errors.",
            "Additional failures in corrupted answers require manual review before calling them false positives."],
        "cases": rows}
    assert original.store.counts() == before, "Main database changed during fixture evaluation"
    report["main_database_unchanged"] = True
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    lines = ["# Проверка судьи на намеренных ошибках", "",
        f"Изменённых анализов отклонено: {report['corrupted_cases_rejected']}/{len(positive)}.",
        f"Внесённых ошибок найдено по конкретным полям: {report['detected_errors']}/{report['injected_errors']}.",
        f"Неизменённых контролей принято: {report['controls_passed']}/{len(controls)}.",
        f"Проверок всего: {report['check_count']}.", "",
        "| Задание | Разговор | Ожидается | Судья | Найдено ошибок |",
        "|---|---|---|---|---|"]
    for row in rows:
        found = sum(error["detected"] for error in row["injected_errors"])
        count = len(row["injected_errors"])
        lines.append(f"| {row['task']} | {row['conversation_id']} | {row['expected_verdict']} | {row['actual_verdict']} | {found}/{count} |")
    lines += ["", "В составном случае проверяется обнаружение каждого внесённого поля, а не только общий fail.",
        "Повторные замечания к доказательствам, объяснениям и похвале могут описывать одну корневую ошибку.", "",
        "Ограничения: маленький синтетический тест на development; контроли без независимого ручного эталона.",
        "Результат не является оценкой точности на реальных звонках. Следующий шаг — независимая ручная проверка отложенных случаев.",
        "Все результаты сохранены в отдельной тестовой базе. Основная база не изменена.", ""]
    (args.output / "summary.md").write_text("\n".join(lines))
    print(json.dumps({key: value for key, value in report.items() if key not in {"cases", "limitations"}},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
