"""Offline tests of v2 inputs, corrections, completeness and scoring."""
import argparse
import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from mutations import validate_analysis
from run import CRITERIA, HERE, KINDS, load_keys, prepare, score, validate_response


def answer(task, key):
    checks = []
    for field in ("outcome", "sentiment_start", "sentiment_end"):
        checks.append({"kind": "outcome_and_sentiment", "field_path": f"/{field}/value", "verdict": "pass", "explanation": "Synthetic scorer test only", "evidence_turn_ids": []})
    for criterion in CRITERIA:
        checks.append({"kind": "applicability", "field_path": f"/criteria/{criterion}/status", "verdict": "pass", "explanation": "Synthetic scorer test only", "evidence_turn_ids": []})
    for kind in ("evidence", "factual_grounding", "recommendations"):
        checks.append({"kind": kind, "field_path": "", "verdict": "pass", "explanation": "Synthetic scorer test only", "evidence_turn_ids": []})
    for finding in key["expected_findings"]:
        check = {"kind": finding["kind"], "field_path": finding["field_path"], "verdict": "fail", "explanation": finding["reason"], "evidence_turn_ids": finding["evidence_turn_ids"]}
        existing = next((c for c in checks if c["kind"] == check["kind"] and c["field_path"] == check["field_path"]), None)
        if existing is not None:
            existing.update(check)
        else:
            checks.append(check)
    return {"case_id": task["case_id"], "judgment": {"conversation_id": task["conversation"]["conversation_id"], "verdict": key["expected_verdict"], "checks": checks}}


class V2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = load_keys()
        cls.tasks = {ident: json.loads((HERE / "public/tasks" / f"{ident}.json").read_text()) for ident in cls.keys}
        cls.schema = json.loads((HERE / "public/response_schema.json").read_text())
        cls.baselines = {cls.keys[i]["conversation_id"]: t["analyzer_output"] for i, t in cls.tasks.items() if cls.keys[i]["variant"] == "baseline"}

    def test_case_and_finding_counts(self):
        self.assertEqual(len(self.tasks), 33)
        self.assertEqual(len(self.baselines), 10)
        self.assertEqual(sum(len(k["expected_findings"]) for k in self.keys.values()), 39)
        self.assertEqual(sum(k["expected_verdict"] == "pass" for k in self.keys.values()), 10)
        self.assertEqual(json.loads((HERE / "private/splits.json").read_text())["control"], [])

    def test_all_analysis_variants_valid(self):
        schema = json.loads((HERE / "public/analysis_schema.json").read_text())
        for task in self.tasks.values():
            validate_analysis(task["analyzer_output"], task["conversation"], schema)

    def test_baseline_corrections(self):
        for ident in ("GS-015", "GS-016", "GS-040"):
            value = self.baselines[ident]
            self.assertEqual(value["criteria"]["accurate_promises"]["status"], "met")
            self.assertIn("accurate_promises", [n["code"] for n in value["what_is_good"]])
        value = self.baselines["GS-026"]
        self.assertEqual(value["outcome"]["value"], "unknown")
        self.assertEqual(value["criteria"]["accurate_promises"]["status"], "not_met")
        self.assertIn("accurate_promises", [n["code"] for n in value["to_improve"]])
        value = self.baselines["GS-046"]
        self.assertEqual(value["criteria"]["objection_handling"]["status"], "not_applicable")
        self.assertEqual(value["what_is_good"], [])
        self.assertEqual(self.baselines["GS-004"]["criteria"]["price_transparency"]["status"], "not_applicable")

    def test_stress_keeps_three_independent_errors(self):
        stress = [k for k in self.keys.values() if k["variant"] == "three_errors"]
        self.assertEqual(len(stress), 3)
        for key in stress:
            self.assertEqual({f["kind"] for f in key["expected_findings"]}, {"applicability", "outcome_and_sentiment", "factual_grounding"})
            self.assertEqual(len({f["field_path"] for f in key["expected_findings"]}), 3)
            output = self.tasks[key["case_id"]]["analyzer_output"]
            self.assertEqual(output["outcome"]["value"], "application_agreed")
            self.assertIn("оплатил 6100", json.dumps(output, ensure_ascii=False))

    def test_full_synthetic_run(self):
        responses = [answer(self.tasks[i], k) for i, k in self.keys.items()]
        report = score(responses, "tuning")
        self.assertEqual(report["all_references"]["coverage"], 1)
        self.assertEqual(report["all_references"]["field_match_candidates"], 39)
        self.assertEqual(report["by_variant"]["three_errors"]["valid_responses"], 3)
        self.assertFalse(report["human_gold"])

    def test_old_aggregated_coverage_not_accepted(self):
        ident, task = next(iter(self.tasks.items()))
        response = answer(task, self.keys[ident])
        response["judgment"]["checks"] = [c for c in response["judgment"]["checks"] if c["kind"] != "applicability"]
        for _ in CRITERIA:
            response["judgment"]["checks"].append({"kind": "applicability", "field_path": "/criteria", "verdict": "pass", "explanation": "All good", "evidence_turn_ids": []})
        errors = validate_response(response, task, self.schema)
        self.assertTrue(all("criterion_check_missing:" + c in errors for c in CRITERIA))

    def test_all_tone_fields_required(self):
        ident, task = next(iter(self.tasks.items()))
        response = answer(task, self.keys[ident])
        next(c for c in response["judgment"]["checks"] if c["field_path"] == "/sentiment_end/value")["field_path"] = ""
        self.assertIn("outcome_or_sentiment_check_missing:sentiment_end", validate_response(response, task, self.schema))

    def test_format_and_duplicate_errors(self):
        ident, task = next(iter(self.tasks.items()))
        good = answer(task, self.keys[ident])
        bad = copy.deepcopy(good)
        bad["judgment"]["checks"][0]["evidence_turn_ids"] = ["u999"]
        report = score([bad], "tuning")
        self.assertEqual(report["all_references"]["invalid_responses"], 1)
        with self.assertRaises(ValueError):
            score([good, good], "tuning")

    def test_missed_stress_status_not_hidden_by_fail(self):
        key = next(k for k in self.keys.values() if k["variant"] == "three_errors")
        response = answer(self.tasks[key["case_id"]], key)
        check = next(c for c in response["judgment"]["checks"] if c["kind"] == "applicability" and c["verdict"] == "fail")
        check.update(verdict="pass", explanation="Synthetic deliberate miss")
        report = score([response], "tuning")
        item = next(i for i in report["items"] if i["case_id"] == key["case_id"])
        self.assertTrue(item["verdict_agrees"])
        self.assertEqual(sum(f["candidate_match"] for f in item["finding_review"]), 2)

    def test_export_is_blind_and_does_not_overwrite(self):
        with tempfile.TemporaryDirectory(prefix="judge-v2-selftest-") as temp:
            args = argparse.Namespace(destination=Path(temp)/"export", phase="tuning", limit=None, case_id=None)
            with contextlib.redirect_stdout(io.StringIO()):
                prepare(args)
            self.assertEqual(len(list(args.destination.glob("*/task.json"))), 33)
            files = {p.name for p in args.destination.rglob("*") if p.is_file()}
            self.assertEqual(files, {"task.json", "JUDGE_TASK.md", "ATTRIBUTION.md", "LICENSE.talkmap-MIT.txt", "run_metadata.json"})
            with self.assertRaises(ValueError):
                prepare(args)
            args.destination = Path(temp)/"control"
            args.phase = "control"
            with self.assertRaisesRegex(ValueError, "no_exportable_cases"):
                prepare(args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
