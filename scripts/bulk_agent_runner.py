"""Portable file queue. Uses only Python's standard library, never a model/API."""
import argparse
import json
from pathlib import Path
import re


SUPPORTED = {"$schema", "title", "description", "type", "properties", "required", "additionalProperties",
             "enum", "const", "items", "minItems", "maxItems", "uniqueItems", "minLength", "pattern"}


def schema_check(value, schema, path=""):
    if set(schema) - SUPPORTED:
        raise ValueError("Unsupported schema keywords; use the application validator")
    expected = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "null": type(None)}
    if expected and (expected not in types or not isinstance(value, types[expected])):
        raise ValueError(path + ": wrong type")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(path + ": invalid enum")
    if "const" in schema and value != schema["const"]:
        raise ValueError(path + ": invalid constant")
    if isinstance(value, dict):
        if set(schema.get("required", [])) - set(value):
            raise ValueError(path + ": missing required fields")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and set(value) - set(properties):
            raise ValueError(path + ": additional fields")
        for key, item in value.items():
            if key in properties:
                schema_check(item, properties[key], path + "/" + key)
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", float("inf")):
            raise ValueError(path + ": invalid item count")
        if schema.get("uniqueItems") and len({json.dumps(v, sort_keys=True) for v in value}) != len(value):
            raise ValueError(path + ": duplicate items")
        for index, item in enumerate(value):
            schema_check(item, schema.get("items", {}), path + "/" + str(index))
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            raise ValueError(path + ": short string")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise ValueError(path + ": invalid pattern")


def validate(answer, conversation, schema):
    schema_check(answer, schema)
    if answer["conversation_id"] != conversation["conversation_id"]:
        raise ValueError("conversation_id mismatch")
    ids = {turn["id"] for turn in conversation["utterances"]}

    def evidence(obj, required=True):
        used = obj["evidence_turn_ids"]
        if not set(used) <= ids or (required and not used):
            raise ValueError("Missing or unknown evidence IDs")

    for field in ["outcome", "sentiment_start", "sentiment_end"]:
        evidence(answer[field])
    for criterion in answer["criteria"].values():
        evidence(criterion, criterion["status"] in {"met", "not_met"})
    for field, status in [("to_improve", "not_met"), ("what_is_good", "met")]:
        expected = {code for code, criterion in answer["criteria"].items() if criterion["status"] == status}
        codes = [item["code"] for item in answer[field]]
        if len(codes) != len(set(codes)) or set(codes) != expected:
            raise ValueError("Criterion notes mismatch: " + field)
        for item in answer[field]:
            evidence(item)


def scan(root, manifest):
    schema = json.loads((root / "response_schema.json").read_text())
    pending, invalid, valid = [], [], 0
    for item in manifest["tasks"]:
        folder = root / item["folder"]
        answer = folder / "answer.json"
        if not answer.exists():
            pending.append(item)
            continue
        try:
            task = json.loads((folder / "task.json").read_text())
            conversation = json.loads(task["messages"][-1]["content"])
            validate(json.loads(answer.read_text()), conversation, schema)
            valid += 1
        except (ValueError, TypeError, KeyError) as error:
            invalid.append({**item, "error": str(error)})
    return pending, invalid, valid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["next", "check", "status"])
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.limit <= 20:
        parser.error("limit must be 1..20")
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "manifest.json").read_text())
    pending, invalid, valid = scan(root, manifest)
    result = {"total": len(manifest["tasks"]), "structurally_valid": valid,
              "missing": len(pending), "invalid": len(invalid),
              "complete": not pending and not invalid,
              "note": "Structural validation does not establish semantic correctness or judge approval."}
    if args.command == "next":
        selected = (invalid + pending)[:args.limit]
        result["tasks"] = [{**item, "task_file": str(root / item["folder"] / "task.json"),
                            "answer_file": str(root / item["folder"] / "answer.json")} for item in selected]
    else:
        result["invalid_examples"] = invalid[:20]
    (root / "progress.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
