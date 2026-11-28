"""Exercise the standalone pack without a model, service or persistent database."""
import argparse
import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from build import validate_analysis
from run import HERE, KINDS, load_keys, path_matches, pointer_exists, prepare, score, validate_response


def synthetic_response(task, key):
    """Use the hidden key ONLY to test the scorer; never export this as judge input."""
    checks = [{"kind": k, "field_path": "", "verdict": "pass", "explanation": "Synthetic scorer test.", "evidence_turn_ids": []} for k in sorted(KINDS)]
    for finding in key["expected_findings"]:
        checks.append({
            "kind": finding["kind"], "field_path": finding["field_path"], "verdict": "fail",
            "explanation": finding["reason"], "evidence_turn_ids": finding["evidence_turn_ids"],
        })
    return {"case_id": task["case_id"], "judgment": {
        "conversation_id": task["conversation"]["conversation_id"],
        "verdict": key["expected_verdict"], "checks": checks,
    }}


class PackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = load_keys()
        cls.splits = json.loads((HERE / "private/splits.json").read_text())
        cls.tasks = {ident: json.loads((HERE / "public/tasks" / f"{ident}.json").read_text()) for ident in cls.keys}
        cls.schema = json.loads((HERE / "public/response_schema.json").read_text())

    def test_all_inputs_are_formally_valid(self):
        schema = json.loads((HERE / "public/analysis_schema.json").read_text())
        self.assertEqual(len(self.tasks), 60)
        for ident, task in self.tasks.items():
            with self.subTest(case=ident):
                validate_analysis(task["analyzer_output"], task["conversation"], schema)
                for finding in self.keys[ident]["expected_findings"]:
                    self.assertTrue(pointer_exists(task["analyzer_output"], finding["field_path"]))

    def test_phases_have_no_conversation_or_source_family_overlap(self):
        conversation_sets = []
        source_sets = []
        sources = {r["reference_id"]: r for r in map(json.loads, (HERE / "private/source_references.jsonl").read_text().splitlines())}
        upstream = json.loads((HERE.parents[1] / "data/evaluation/splits.json").read_text())
        for phase in ["tuning", "control"]:
            ids = self.splits[phase]
            self.assertEqual(len(ids), 30)
            conversations = {self.keys[i]["conversation_id"] for i in ids}
            self.assertEqual(len(conversations), 10)
            self.assertFalse(conversations & set(upstream["splits"]["holdout"]))
            self.assertFalse(conversations & set(upstream["few_shot_ids"]))
            self.assertEqual({f["kind"] for i in ids for f in self.keys[i]["expected_findings"]}, KINDS)
            families = {sources[self.keys[i]["provenance"]["reference_id"]]["source_family_id"] for i in ids}
            self.assertEqual(len(families), 10)
            conversation_sets.append(conversations)
            source_sets.append(families)
        self.assertFalse(conversation_sets[0] & conversation_sets[1])
        self.assertFalse(source_sets[0] & source_sets[1])

    def test_variant_counts_and_valid_synthetic_answers(self):
        for key in self.keys.values():
            expected_count = {"baseline": 0, "single_error": 1, "two_errors": 2}[key["variant"]]
            self.assertEqual(len(key["expected_findings"]), expected_count)
            task = self.tasks[key["case_id"]]
            self.assertEqual(validate_response(synthetic_response(task, key), task, self.schema), [])

    def test_perfect_synthetic_run_scores_and_stays_draft(self):
        answers = [synthetic_response(self.tasks[i], self.keys[i]) for i in self.splits["tuning"]]
        report = score(answers, "tuning")
        self.assertEqual(report["all_references"]["coverage"], 1)
        self.assertEqual(report["all_references"]["verdict_accuracy_on_valid"], 1)
        self.assertEqual(report["all_references"]["field_match_candidates"], 30)
        self.assertFalse(report["human_gold"])
        self.assertEqual(report["approved_references_only"]["expected_cases"], 0)

    def test_no_responses_are_missing_not_perfect(self):
        result = score([], "tuning")["all_references"]
        self.assertEqual(result["missing_responses"], 30)
        self.assertEqual(result["coverage"], 0)
        self.assertIsNone(result["verdict_accuracy_on_valid"])

    def test_wrong_verdicts_count_false_accusations_and_misses(self):
        ids = self.splits["tuning"]
        baseline = next(i for i in ids if self.keys[i]["variant"] == "baseline")
        broken = next(i for i in ids if self.keys[i]["variant"] == "single_error")
        a = synthetic_response(self.tasks[baseline], self.keys[baseline])
        a["judgment"]["checks"][0].update(verdict="fail", field_path="/outcome/value", evidence_turn_ids=["u01"])
        a["judgment"]["verdict"] = "fail"
        b = synthetic_response(self.tasks[broken], self.keys[broken])
        b["judgment"]["checks"] = [c for c in b["judgment"]["checks"] if c["verdict"] == "pass"]
        b["judgment"]["verdict"] = "pass"
        result = score([a, b], "tuning")["all_references"]
        self.assertEqual(result["false_accusations"], 1)
        self.assertEqual(result["missed_error_cases_pass"], 1)
        self.assertEqual(result["missing_responses"], 28)

    def test_invalid_answers_never_enter_accuracy(self):
        ident = self.splits["tuning"][0]
        answer = synthetic_response(self.tasks[ident], self.keys[ident])
        answer["judgment"]["conversation_id"] = "wrong"
        result = score([answer], "tuning")["all_references"]
        self.assertEqual(result["invalid_responses"], 1)
        self.assertEqual(result["valid_responses"], 0)
        self.assertEqual(result["verdict_correct_over_all_expected"], 0)

    def test_duplicate_and_wrong_phase_are_rejected(self):
        ident = self.splits["tuning"][0]
        answer = synthetic_response(self.tasks[ident], self.keys[ident])
        with self.assertRaises(ValueError):
            score([answer, answer], "tuning")
        with self.assertRaises(ValueError):
            score([answer], "control")

    def test_format_validation_catches_semantic_invariants(self):
        ident = self.splits["tuning"][0]
        task = self.tasks[ident]
        base = synthetic_response(task, self.keys[ident])
        for change, expected in [
            (lambda a: a["judgment"]["checks"][0].update(field_path="/missing"), "invalid_field_pointer:/missing"),
            (lambda a: a["judgment"]["checks"][0].update(evidence_turn_ids=["u999"]), "unknown_evidence_id"),
            (lambda a: a["judgment"]["checks"].__setitem__(0, copy.deepcopy(a["judgment"]["checks"][1])), "missing_check_dimensions"),
        ]:
            answer = copy.deepcopy(base)
            change(answer)
            self.assertIn(expected, validate_response(answer, task, self.schema))

    def test_root_failure_does_not_match_every_error(self):
        self.assertFalse(path_matches("/outcome/value", ""))
        self.assertTrue(path_matches("/outcome/value", "/outcome"))
        self.assertFalse(path_matches("/outcome/value", "/out"))
        self.assertFalse(pointer_exists({"a": [1]}, "/a/-1"))
        self.assertFalse(pointer_exists({"a": [1]}, "/a/00"))
        self.assertFalse(pointer_exists({"a~2": 1}, "/a~2"))
        self.assertTrue(pointer_exists({"a/b": 1}, "/a~1b"))

    def test_export_contains_no_key_and_never_overwrites(self):
        with tempfile.TemporaryDirectory(prefix="judge-pack-test-") as temp:
            destination = Path(temp) / "export"
            args = argparse.Namespace(destination=destination, phase="tuning", limit=1, case_id=None)
            with contextlib.redirect_stdout(io.StringIO()):
                prepare(args)
            files = {p.name for p in destination.rglob("*") if p.is_file()}
            self.assertEqual(files, {"task.json", "JUDGE_TASK.md", "ATTRIBUTION.md", "LICENSE.talkmap-MIT.txt", "run_metadata.json"})
            task_path = next(destination.glob("*/task.json"))
            self.assertNotIn("expected_findings", task_path.read_text())
            self.assertNotIn("baseline_annotation", task_path.read_text())
            with self.assertRaises(ValueError):
                prepare(args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
