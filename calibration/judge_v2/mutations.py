"""Frozen v1 mutation/validation helpers; no application imports."""
import copy
from jsonschema import Draft202012Validator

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
