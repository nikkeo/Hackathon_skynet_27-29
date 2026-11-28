"""Offline export and diagnostic scoring. No application imports or API calls."""
import argparse
import collections
import hashlib
import json
import re
import shutil
from pathlib import Path

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
KINDS = {"outcome_and_sentiment", "applicability", "evidence", "factual_grounding", "recommendations"}
CRITERIA = ("needs_discovery", "price_transparency", "equipment_explanation", "objection_handling", "next_step", "accurate_promises")


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def load_keys():
    keys = {r["case_id"]: r for r in rows(HERE / "private/answer_key.draft.jsonl")}
    decisions = HERE / "private/review.decisions.jsonl"
    seen = set()
    if decisions.exists():
        for row in rows(decisions):
            ident = row["case_id"]
            if ident not in keys or ident in seen:
                raise ValueError("unknown_or_duplicate_review_case: " + ident)
            seen.add(ident)
            if row.get("review_status") not in {"approved", "changes_needed", "exclude"}:
                raise ValueError("invalid_review_status: " + ident)
            if not row.get("reviewer") or not row.get("reviewed_at"):
                raise ValueError("reviewer_and_date_required: " + ident)
            for field in ["review_status", "reviewer", "reviewed_at", "comment", "expected_verdict", "expected_findings"]:
                if field in row:
                    keys[ident][field] = row[field]
            key = keys[ident]
            if key["expected_verdict"] not in {"pass", "fail", "insufficient_data"}:
                raise ValueError("invalid_expected_verdict: " + ident)
            if key["expected_verdict"] == "fail" and not key["expected_findings"]:
                raise ValueError("fail_requires_findings: " + ident)
            if key["expected_verdict"] != "fail" and key["expected_findings"]:
                raise ValueError("nonfail_must_have_no_fail_findings: " + ident)
            task = json.loads((HERE / "public/tasks" / f"{ident}.json").read_text())
            turn_ids = {t["id"] for t in task["conversation"]["utterances"]}
            for finding in key["expected_findings"]:
                if (finding["kind"] not in KINDS or finding.get("verdict") != "fail"
                        or not pointer_exists(task["analyzer_output"], finding["field_path"])
                        or not finding.get("reason") or not set(finding["evidence_turn_ids"]) <= turn_ids):
                    raise ValueError("invalid_review_finding: " + ident)
    return keys


def pointer_exists(value, path):
    if path == "":
        return True
    if not path.startswith("/") or re.search(r"~(?![01])", path):
        return False
    try:
        for part in path[1:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if isinstance(value, list):
                if not re.fullmatch(r"0|[1-9][0-9]*", part):
                    return False
                value = value[int(part)]
            else:
                value = value[part]
        return True
    except (KeyError, IndexError, TypeError, ValueError):
        return False


def validate_response(response, task, schema):
    errors = [e.message for e in Draft202012Validator(schema).iter_errors(response)]
    if errors:
        return errors
    judgment = response["judgment"]
    if response["case_id"] != task["case_id"]:
        errors.append("case_id_mismatch")
    if judgment["conversation_id"] != task["conversation"]["conversation_id"]:
        errors.append("conversation_id_mismatch")
    checks = judgment["checks"]
    if {c["kind"] for c in checks} != KINDS:
        errors.append("missing_check_dimensions")
    applicability = {c["field_path"] for c in checks if c["kind"] == "applicability"}
    for criterion in CRITERIA:
        if f"/criteria/{criterion}/status" not in applicability:
            errors.append("criterion_check_missing:" + criterion)
    outcomes = {c["field_path"] for c in checks if c["kind"] == "outcome_and_sentiment"}
    for field in ("outcome", "sentiment_start", "sentiment_end"):
        if f"/{field}/value" not in outcomes:
            errors.append("outcome_or_sentiment_check_missing:" + field)
    ids = {t["id"] for t in task["conversation"]["utterances"]}
    for check in checks:
        if not pointer_exists(task["analyzer_output"], check["field_path"]):
            errors.append("invalid_field_pointer:" + check["field_path"])
        if not set(check["evidence_turn_ids"]) <= ids:
            errors.append("unknown_evidence_id")
        if check["verdict"] == "fail" and not check["evidence_turn_ids"]:
            errors.append("fail_requires_evidence")
    verdicts = {c["verdict"] for c in checks}
    expected = "fail" if "fail" in verdicts else "insufficient_data" if "insufficient_data" in verdicts else "pass"
    if judgment["verdict"] != expected:
        errors.append("inconsistent_overall_verdict")
    return errors


def path_matches(expected, reported):
    # A broad root-level failure must not accidentally count as finding everything.
    return bool(reported) and (reported == expected or expected.startswith(reported + "/"))


def summary(items):
    valid = [r for r in items if r["status"] == "valid"]
    fail = [r for r in valid if r["expected_verdict"] == "fail"]
    good = [r for r in valid if r["expected_verdict"] == "pass"]
    confusion = collections.Counter((r["expected_verdict"], r["actual_verdict"]) for r in valid)
    ratio = lambda n, d: n / d if d else None
    return {
        "expected_cases": len(items), "valid_responses": len(valid),
        "missing_responses": sum(r["status"] == "missing" for r in items),
        "invalid_responses": sum(r["status"] == "invalid" for r in items),
        "coverage": ratio(len(valid), len(items)),
        "verdict_accuracy_on_valid": ratio(sum(r["expected_verdict"] == r["actual_verdict"] for r in valid), len(valid)),
        "verdict_correct_over_all_expected": ratio(sum(r["expected_verdict"] == r["actual_verdict"] for r in valid), len(items)),
        "false_accusations": sum(r["actual_verdict"] == "fail" for r in good),
        "false_accusation_rate_on_valid_baselines": ratio(sum(r["actual_verdict"] == "fail" for r in good), len(good)),
        "missed_error_cases_pass": sum(r["actual_verdict"] == "pass" for r in fail),
        "missed_error_rate_on_valid_error_cases": ratio(sum(r["actual_verdict"] == "pass" for r in fail), len(fail)),
        "abstentions": sum(r["actual_verdict"] == "insufficient_data" for r in valid),
        "abstentions_on_error_cases": sum(r["actual_verdict"] == "insufficient_data" for r in fail),
        "field_match_candidates": sum(sum(f["candidate_match"] for f in r["finding_review"]) for r in valid),
        "expected_findings_in_valid_responses": sum(len(r["finding_review"]) for r in valid),
        "confusion": [{"expected": e, "actual": a, "n": n} for (e, a), n in sorted(confusion.items())],
    }


def score(responses, phase):
    keys = load_keys()
    splits = json.loads((HERE / "private/splits.json").read_text())
    ids = splits[phase]
    excluded = [ident for ident in ids if keys[ident]["review_status"] == "exclude"]
    ids = [ident for ident in ids if ident not in excluded]
    schema = json.loads((HERE / "public/response_schema.json").read_text())
    by_id = {}
    for response in responses:
        if not isinstance(response, dict) or not isinstance(response.get("case_id"), str):
            raise ValueError("every_response_requires_case_id")
        ident = response["case_id"]
        if ident not in ids or ident in by_id:
            raise ValueError("unknown_wrong_phase_excluded_or_duplicate_case: " + ident)
        by_id[ident] = response
    items = []
    for ident in ids:
        key = keys[ident]
        row = {"case_id": ident, "conversation_id": key["conversation_id"], "variant": key["variant"],
               "review_status": key["review_status"], "expected_verdict": key["expected_verdict"], "finding_review": []}
        response = by_id.get(ident)
        if response is None:
            row["status"] = "missing"
        else:
            task = json.loads((HERE / "public/tasks" / f"{ident}.json").read_text())
            errors = validate_response(response, task, schema)
            row["status"] = "invalid" if errors else "valid"
            if errors:
                row["errors"] = errors
            else:
                judgment = response["judgment"]
                row["actual_verdict"] = judgment["verdict"]
                row["verdict_agrees"] = key["expected_verdict"] == judgment["verdict"]
                reported = [c for c in judgment["checks"] if c["verdict"] == "fail"]
                for expected in key["expected_findings"]:
                    candidates = [c for c in reported if c["kind"] == expected["kind"] and path_matches(expected["field_path"], c["field_path"])]
                    row["finding_review"].append({"expected": expected, "candidate_match": bool(candidates),
                                                  "reported_candidates": candidates, "semantic_review": "required"})
                row["reported_checks"] = judgment["checks"]
                row["unmatched_reported_failures"] = [c for c in reported if not any(c["kind"] == f["kind"] and path_matches(f["field_path"], c["field_path"]) for f in key["expected_findings"])]
        items.append(row)
    approved = [r for r in items if r["review_status"] == "approved"]
    dimensions = sorted({f["kind"] for ident in ids for f in keys[ident]["expected_findings"]})
    return {
        "phase": phase, "human_gold": bool(items) and len(approved) == len(items),
        "notice": "Draft labels are diagnostic only. Field/kind matching is a candidate for human semantic review, not evidence that the judge found the right error.",
        "all_references": summary(items), "approved_references_only": summary(approved),
        "by_variant": {v: summary([r for r in items if r["variant"] == v]) for v in ["baseline", "single_error", "two_errors", "three_errors"]},
        "finding_candidates_by_kind": {kind: {
            "expected_in_all_cases": sum(f["kind"] == kind for ident in ids for f in keys[ident]["expected_findings"]),
            "candidate_matches": sum(f["expected"]["kind"] == kind and f["candidate_match"] for r in items for f in r["finding_review"]),
        } for kind in dimensions},
        "excluded_case_ids": excluded, "items": items,
    }


def prepare(args):
    destination = args.destination.expanduser().resolve()
    # Keep the exported working directory away from the answer key and source repo.
    if destination.is_relative_to(HERE.parents[1]):
        raise ValueError("export_destination_must_be_outside_source_repository")
    if destination.exists():
        raise ValueError("destination_already_exists_choose_new_directory")
    keys = load_keys()
    ids = json.loads((HERE / "private/splits.json").read_text())[args.phase]
    ids = [ident for ident in ids if keys[ident]["review_status"] not in {"exclude", "changes_needed"}]
    if args.case_id:
        if args.case_id not in ids:
            raise ValueError("case_not_in_selected_phase")
        ids = [args.case_id]
    if args.limit is not None:
        if args.limit < 1:
            raise ValueError("limit_must_be_positive")
        ids = ids[:args.limit]
    if not ids:
        raise ValueError("no_exportable_cases")
    manifest = json.loads((HERE / "manifest.json").read_text())
    files = ["public/JUDGE_TASK.md", "public/ATTRIBUTION.md", "public/LICENSE.talkmap-MIT.txt"]
    files += [f"public/tasks/{ident}.json" for ident in ids]
    for name in files:
        path = HERE / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["files_sha256"].get(name):
            raise ValueError("snapshot_hash_mismatch: " + name)
    destination.mkdir(parents=True)
    for ident in ids:
        case = destination / ident
        case.mkdir()
        shutil.copyfile(HERE / "public/tasks" / f"{ident}.json", case / "task.json")
        for name in ["JUDGE_TASK.md", "ATTRIBUTION.md", "LICENSE.talkmap-MIT.txt"]:
            shutil.copyfile(HERE / "public" / name, case / name)
    dump(destination / "run_metadata.json", {
        "pack_version": manifest["version"], "phase": args.phase, "case_ids": ids,
        "response_contract": "v2: all six criterion statuses and all three outcome/sentiment fields explicitly checked",
        "model": "FILL_ME", "agent_version": "FILL_ME", "started_at": "FILL_ME",
        "settings": {}, "instruction_sha256": manifest["files_sha256"]["public/JUDGE_TASK.md"],
        "task_sha256": {ident: manifest["files_sha256"][f"public/tasks/{ident}.json"] for ident in ids},
    })
    print(json.dumps({"exported": len(ids), "destination": str(destination), "answer_key_exported": False}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("prepare")
    export.add_argument("--phase", choices=["tuning", "control"], required=True)
    export.add_argument("--destination", type=Path, required=True)
    export.add_argument("--case-id")
    export.add_argument("--limit", type=int)
    evaluate = commands.add_parser("score")
    evaluate.add_argument("responses", type=Path, help="JSONL, one response JSON, or exported run directory with */answer.json")
    evaluate.add_argument("--phase", choices=["tuning", "control"], required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args)
        else:
            path = args.responses
            if path.is_dir():
                files = sorted(path.glob("*/answer.json"))
                responses = [json.loads(f.read_text()) for f in files]
                if not files:
                    raise ValueError("no_answer_json_files_found")
            else:
                responses = rows(path) if path.suffix == ".jsonl" else [json.loads(path.read_text())]
            result = score(responses, args.phase)
            result["responses_source"] = str(path)
            metadata = path / "run_metadata.json" if path.is_dir() else path.parent / "run_metadata.json"
            result["run_metadata"] = json.loads(metadata.read_text()) if metadata.exists() else None
            dump(args.output, result)
            print(json.dumps({"human_gold": result["human_gold"], "summary": result["all_references"], "report": str(args.output)}, ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
