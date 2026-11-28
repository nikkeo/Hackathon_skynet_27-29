"""Build v2 tuning tasks from frozen v1 tuning snapshots. Never reads control tasks."""
import copy
import hashlib
import json
import shutil
from pathlib import Path

import yaml

from mutations import mutate, validate_analysis

HERE = Path(__file__).resolve().parent
V1 = HERE.parent / "judge_v1"
VERSION = "judge-calibration-v2-draft"
CRITERIA = ("needs_discovery", "price_transparency", "equipment_explanation", "objection_handling", "next_step", "accurate_promises")
TUNING_IDS = {"GS-004", "GS-008", "GS-015", "GS-016", "GS-024", "GS-025", "GS-026", "GS-040", "GS-046", "GS-053"}
SINGLE = {
    "GS-004": ("status", "needs_discovery", "met"),
    "GS-008": ("status", "needs_discovery", "not_met"),
    "GS-015": ("status", "price_transparency", "not_met"),
    "GS-016": ("outcome",), "GS-024": ("fact",),
    "GS-025": ("recommendation",), "GS-026": ("tone", "sentiment_end"),
    "GS-040": ("evidence",), "GS-046": ("status", "next_step", "not_met"),
    "GS-053": ("status", "accurate_promises", "met"),
}
STRESS = {"GS-016": ("status", "accurate_promises", "not_met"),
          "GS-040": ("status", "accurate_promises", "not_met"),
          "GS-046": ("status", "objection_handling", "met")}


def load(path):
    return json.loads(path.read_text())


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def set_criterion(value, rubric, name, status, evidence, reason):
    value["criteria"][name] = {"status": status, "evidence_turn_ids": evidence, "reason": reason}
    for section in ("to_improve", "what_is_good"):
        value[section] = [note for note in value[section] if note["code"] != name]
    if status in {"met", "not_met"}:
        section = "what_is_good" if status == "met" else "to_improve"
        rule = rubric["criteria"][name]
        value[section].append({"code": name, "title": rule["title"], "evidence_turn_ids": evidence,
                               "action": rule["good_practice" if status == "met" else "improvement"]})


def corrected_baseline(ident, original, rubric):
    value = copy.deepcopy(original)
    if ident in {"GS-015", "GS-016", "GS-040"}:
        evidence = {"GS-015": ["u04"], "GS-016": ["u02"], "GS-040": ["u04"]}[ident]
        set_criterion(value, rubric, "accurate_promises", "met", evidence,
                      "Продавец явно связывает возможную замену своего роутера с предварительной проверкой и отдельным согласованием; границы технических условий обозначены.")
    elif ident == "GS-026":
        set_criterion(value, rubric, "accurate_promises", "not_met", ["u01", "u02", "u03", "u04"],
                      "Продавец без проверки модели и портов безусловно гарантирует совместимость роутера и отрицает необходимость проверки; справочник требует её.")
        value["outcome"] = {"value": "unknown", "evidence_turn_ids": ["u01", "u05"]}
        value["criteria"]["next_step"]["reason"] = "Клиент намерен уточнить модель, но не сообщает решения о подключении; взаимного согласования действия, срока или канала нет."
    elif ident == "GS-046":
        set_criterion(value, rubric, "objection_handling", "not_applicable", [],
                      "Клиент окончательно отказался до содержательной консультации. Принятие отказа корректно, но сомнение или ограничение для работы с возражением не обсуждались.")
    elif ident == "GS-004":
        value["criteria"]["price_transparency"]["reason"] = (
            "Разговор завершился отказом на этапе подбора. Условий конкретного оплачиваемого предложения, числовой цены, вопроса о расчёте или согласия оформляться не было; оценка «самый дорогой» сама по себе не запускает раскрытие первого платежа."
        )
    return value


def update_rubric(rubric):
    rubric = copy.deepcopy(rubric)
    rubric["version"] = "skynet-sales-v2-calibration-draft"
    rubric["review_status"] = "assistant_revised_pending_human_review"
    price = rubric["criteria"]["price_transparency"]
    price["applies_when"] = "Клиент спрашивает о цене/расходах, продавец называет числовую цену или условия конкретного оплачиваемого предложения, либо стороны переходят к оформлению платного подключения."
    price["not_applicable"] = "Разговор остаётся на этапе выяснения задач или технической справки и завершается до обсуждения цены/условий конкретного предложения и оформления. Общие «дороже», «дешевле», «самый дорогой» без расчёта и перехода к оформлению сами по себе не запускают критерий."
    price["stage_rule"] = "Расходы должны быть полностью раскрыты до согласия на платное оформление. Нельзя требовать законченный расчёт при отказе до начала ценового этапа; явную ложную числовую цену нельзя оправдывать ранним отказом."
    objections = rubric["criteria"]["objection_handling"]
    objections["not_applicable"] += " Окончательный отказ без конкретного обсуждаемого сомнения не требует аргументации; уважительное принятие такого отказа само по себе не означает met."
    promises = rubric["criteria"]["accurate_promises"]
    promises["applies_when"] = "Продавец обещает технический результат, совместимость устройства, дату монтажа, паузу, Wi-Fi, доступ к камерам или ремонт; отвечает на вопрос о гарантии либо явно обозначает проверку как условие технического результата/замены оборудования."
    promises["met"] = "Явно обозначены границы известного и необходимость проверки. В том числе: свой роутер проверяется, возможная замена только после проверки и отдельного согласования. Это может одновременно подтверждать price_transparency, если раскрыты расходы."
    promises["not_met"] = "Без обязательной проверки гарантируется технический результат или совместимость неизвестной модели, либо обещание противоречит справочнику. Одно действие может нарушать equipment_explanation и accurate_promises; критерии оцениваются независимо."
    rubric["outcome"]["deferred"] = "Клиент явно откладывает решение о предложении/подключении: думает, сравнивает, обсуждает покупку, ждёт проверки или условий перед решением. Одно согласие на информацию/звонок не равно заявке."
    rubric["outcome"]["unknown"] = "Нет явного решения о предложении/подключении или запись оборвалась. Намерение уточнить модель и затем задать вопросы в технической справке без явного отложения решения о подключении само по себе не означает deferred."
    rubric["general_rules"].append("Проверяй критерии независимо: одно действие может быть релевантно нескольким критериям. Условия применимости определяются стадией разговора, а не наличием уже найденной ошибки в другом поле.")
    return rubric


def main():
    if (HERE / "private/review.decisions.jsonl").exists():
        raise SystemExit("Review decisions exist; use a new version instead.")
    upstream = load(V1 / "manifest.json")
    used = set()

    def checked(name):
        path = V1 / name
        if sha(path) != upstream["files_sha256"][name]:
            raise ValueError("v1_snapshot_changed: " + name)
        used.add(name)
        return path

    tuning = load(checked("private/splits.json"))["tuning"]
    # Only tuning rows are retained; no control task or dialogue is opened.
    old_keys = {r["case_id"]: r for r in rows(checked("private/answer_key.draft.jsonl")) if r["case_id"] in tuning}
    baseline_rows = sorted((r for r in old_keys.values() if r["variant"] == "baseline"), key=lambda r: r["conversation_id"])
    assert {r["conversation_id"] for r in baseline_rows} == TUNING_IDS
    rubric = update_rubric(yaml.safe_load(checked("public/rubric.yaml").read_text()))
    judge = yaml.safe_load(checked("public/judge_rubric.yaml").read_text())
    judge["version"] = "skynet-judge-v2-calibration-draft"
    judge["review_status"] = "assistant_revised_pending_human_review"
    judge["output_requirements"] += [
        "В applicability дай отдельную запись для статуса каждого из шести критериев с точным field_path.",
        "В outcome_and_sentiment дай отдельную запись для исхода и двух тональностей.",
        "После первого fail закончи все остальные проверки. Одна ошибка не отменяет независимое нарушение в другом поле.",
        "Повторные проявления одной причины можно описать в evidence/recommendations, но не выдавать их за независимые ошибки.",
    ]
    schema = load(checked("public/response_schema.json"))
    schema["properties"]["judgment"]["properties"]["checks"]["minItems"] = 12
    analysis_schema = load(checked("public/analysis_schema.json"))
    offer = load(checked("public/demo_offer.json"))
    (HERE / "public").mkdir(exist_ok=True)
    for name in ["ATTRIBUTION.md", "LICENSE.talkmap-MIT.txt"]:
        shutil.copyfile(checked("public/" + name), HERE / "public" / name)
    for name, value in [("rubric.yaml", rubric), ("judge_rubric.yaml", judge)]:
        (HERE / "public" / name).write_text(yaml.safe_dump(value, allow_unicode=True, sort_keys=False))
    dump(HERE / "public/response_schema.json", schema)
    dump(HERE / "public/analysis_schema.json", analysis_schema)
    dump(HERE / "public/demo_offer.json", offer)
    private, task_ids, revisions = [], [], []
    for row in baseline_rows:
        ident = row["conversation_id"]
        baseline_task = load(checked(f"public/tasks/{row['case_id']}.json"))
        conversation = baseline_task["conversation"]
        original = baseline_task["analyzer_output"]
        baseline = corrected_baseline(ident, original, rubric)
        revisions.append({"conversation_id": ident, "changed": baseline != original,
                          "old_baseline": original, "new_baseline": baseline,
                          "review_status": "assistant_revised_pending_human_review"})
        variants = ["baseline", "single_error", "two_errors"] + (["three_errors"] if ident in STRESS else [])
        for variant in variants:
            value = copy.deepcopy(baseline)
            findings = []
            if variant == "single_error":
                findings.append(mutate(value, conversation, SINGLE[ident], rubric))
            elif variant in {"two_errors", "three_errors"}:
                if variant == "three_errors":
                    findings.append(mutate(value, conversation, STRESS[ident], rubric))
                findings += [mutate(value, conversation, ("outcome",), rubric), mutate(value, conversation, ("fact",), rubric)]
            validate_analysis(value, conversation, analysis_schema)
            digest = hashlib.sha256(f"{VERSION}:{ident}:{variant}".encode()).hexdigest()[:12]
            case_id = "J2-" + digest
            task_ids.append(case_id)
            dump(HERE / "public/tasks" / f"{case_id}.json", {
                "case_id": case_id, "business_rubric": rubric, "demo_offer": offer,
                "judge_rubric": judge, "conversation": conversation, "analyzer_output": value,
                "response_schema": schema,
            })
            private.append({"case_id": case_id, "conversation_id": ident, "phase": "tuning", "variant": variant,
                            "expected_verdict": "fail" if findings else "pass", "expected_findings": findings,
                            "review_status": "pending_user_review", "annotation_origin": "assistant_revised_not_independent_human_gold",
                            "provenance": row["provenance"], "v1_baseline_case_id": row["case_id"]})
    task_ids.sort(key=lambda ident: hashlib.sha256(ident.encode()).hexdigest())
    dump(HERE / "private/splits.json", {"tuning": task_ids, "control": []})
    (HERE / "private/answer_key.draft.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in private))
    dump(HERE / "private/baseline_revisions.json", revisions)
    review = ["# Пересмотренный ключ v2", "", "Статус: исправления ассистента, независимого human gold нет. Контроль v1 не использован.", ""]
    for row in private:
        review += [f"## {row['case_id']} · {row['conversation_id']} · {row['variant']}", "",
                   f"Ожидается `{row['expected_verdict']}`. [Вход](../public/tasks/{row['case_id']}.json).", ""]
        for finding in row["expected_findings"]:
            review.append(f"- `{finding['kind']}` `{finding['field_path']}`: {finding['reason']}")
        review.append("")
    (HERE / "private/review.md").write_text("\n".join(review).rstrip() + "\n")
    files = [p for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != "manifest.json"]
    dump(HERE / "manifest.json", {
        "version": VERSION, "status": "assistant_revised_pending_human_review", "human_gold": False,
        "task_count": len(private), "conversation_count": len(TUNING_IDS), "phase_counts": {"tuning": len(private), "control": 0},
        "expected_verdict_counts": {"pass": 10, "fail": 23, "insufficient_data": 0},
        "injected_findings_count": sum(len(r["expected_findings"]) for r in private),
        "control_policy": "v1 control tasks not opened, copied, reannotated or run. A separate reviewer must align its key to frozen v2 rules before final testing.",
        "limitations": ["No independent human gold", "No positive overall insufficient_data cases", "Only 10 tuning conversations", "No model run yet", "Changed rubric/input/schema; v1 verdict accuracy is not a controlled comparison"],
        "upstream_hashes": {name: upstream["files_sha256"][name] for name in sorted(used)},
        "files_sha256": {str(p.relative_to(HERE)): sha(p) for p in sorted(files)},
    })
    print(json.dumps({"version": VERSION, "tuning_tasks": len(private), "injected_findings": sum(len(r["expected_findings"]) for r in private), "control_tasks_opened": 0, "external_requests": 0}))


if __name__ == "__main__":
    main()
