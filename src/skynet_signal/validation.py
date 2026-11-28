from jsonschema import Draft202012Validator

from .contracts import CRITERIA, Conversation


class ResultValidationError(Exception):
    def __init__(self, issues):
        self.issues = issues
        super().__init__("result_validation_failed")


def validate_schema(value: dict, schema: dict):
    errors = list(Draft202012Validator(schema).iter_errors(value))
    if errors:
        raise ResultValidationError([{"path": "/" + "/".join(map(str, e.absolute_path)), "code": str(e.validator)} for e in errors[:20]])


def validate_analysis(value: dict, conversation: Conversation, schema: dict):
    validate_schema(value, schema)
    issues = []
    ids = {t.id for t in conversation.utterances}
    if value["conversation_id"] != conversation.conversation_id:
        issues.append({"path": "/conversation_id", "code": "id_mismatch"})
    def evidence(obj, path, required=True):
        used = obj["evidence_turn_ids"]
        if not set(used) <= ids:
            issues.append({"path": path, "code": "unknown_evidence_ids"})
        if required and not used:
            issues.append({"path": path, "code": "missing_evidence"})
    for key in ["outcome", "sentiment_start", "sentiment_end"]:
        evidence(value[key], "/" + key)
    for key in CRITERIA:
        criterion = value["criteria"][key]
        evidence(criterion, "/criteria/" + key, criterion["status"] in {"met", "not_met"})
    for key, status in [("to_improve", "not_met"), ("what_is_good", "met")]:
        codes = [i["code"] for i in value[key]]
        expected = {k for k, c in value["criteria"].items() if c["status"] == status}
        if len(codes) != len(set(codes)) or set(codes) != expected:
            issues.append({"path": "/" + key, "code": "criterion_notes_mismatch"})
        for item in value[key]:
            evidence(item, "/" + key)
    if issues:
        raise ResultValidationError(issues)
    return value


JUDGE_KINDS = ("outcome_and_sentiment", "applicability", "evidence", "factual_grounding", "recommendations")
JUDGE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["conversation_id", "verdict", "checks"],
    "properties": {
        "conversation_id": {"type": "string"},
        "verdict": {"type": "string", "enum": ["pass", "fail", "insufficient_data"]},
        "checks": {"type": "array", "minItems": 12, "maxItems": 50, "items": {
            "type": "object", "additionalProperties": False,
            "required": ["kind", "field_path", "verdict", "explanation", "evidence_turn_ids"],
            "properties": {
                "kind": {"type": "string", "enum": list(JUDGE_KINDS)},
                "field_path": {"type": "string"},
                "verdict": {"type": "string", "enum": ["pass", "fail", "insufficient_data"]},
                "explanation": {"type": "string", "minLength": 1},
                "evidence_turn_ids": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
            },
        }},
    },
}


def pointer_exists(value, path):
    if path == "":
        return True
    if not path.startswith("/"):
        return False
    try:
        for part in path[1:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            value = value[int(part)] if isinstance(value, list) else value[part]
        return True
    except (KeyError, IndexError, ValueError, TypeError):
        return False


def validate_judgment(value, conversation, analysis):
    validate_schema(value, JUDGE_SCHEMA)
    issues = []
    if value["conversation_id"] != conversation.conversation_id:
        issues.append({"path": "/conversation_id", "code": "id_mismatch"})
    if set(c["kind"] for c in value["checks"]) != set(JUDGE_KINDS):
        issues.append({"path": "/checks", "code": "missing_judge_dimensions"})
    required = {("outcome_and_sentiment", "/" + k + "/value") for k in ["outcome", "sentiment_start", "sentiment_end"]}
    required |= {("applicability", "/criteria/" + k + "/status") for k in CRITERIA}
    present = {(c["kind"], c["field_path"]) for c in value["checks"]}
    for kind, pointer in sorted(required - present):
        issues.append({"path": "/checks", "code": "missing_explicit_field_check", "kind": kind, "field_path": pointer})
    ids = {t.id for t in conversation.utterances}
    for c in value["checks"]:
        if not set(c["evidence_turn_ids"]) <= ids:
            issues.append({"path": "/checks", "code": "unknown_evidence_ids"})
        if not pointer_exists(analysis, c["field_path"]):
            issues.append({"path": "/checks", "code": "invalid_field_pointer"})
    verdicts = {c["verdict"] for c in value["checks"]}
    expected = "fail" if "fail" in verdicts else "insufficient_data" if "insufficient_data" in verdicts else "pass"
    if expected != value["verdict"]:
        issues.append({"path": "/verdict", "code": "inconsistent_verdict"})
    if issues:
        raise ResultValidationError(issues)
    return value
