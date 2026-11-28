"""Offline comparison only. Expected labels never enter analyzer prompts."""
import collections
import json
from pathlib import Path

from .contracts import CRITERIA


def classification_scores(pairs):
    if not pairs:
        return {"n": 0, "accuracy": None, "macro_f1": None, "by_class": {}}
    classes = sorted({v for pair in pairs for v in pair})
    by_class = {}
    for label in classes:
        tp = sum(expected == label and actual == label for expected, actual in pairs)
        fp = sum(expected != label and actual == label for expected, actual in pairs)
        fn = sum(expected == label and actual != label for expected, actual in pairs)
        precision = tp / (tp + fp) if tp + fp else 0
        recall = tp / (tp + fn) if tp + fn else 0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
        by_class[label] = {"precision": precision, "recall": recall, "f1": f1,
                           "support": sum(e == label for e, _ in pairs)}
    return {"n": len(pairs), "accuracy": sum(e == a for e, a in pairs) / len(pairs),
            "macro_f1": sum(c["f1"] for c in by_class.values()) / len(classes), "by_class": by_class}


def evaluate(pipeline, split="holdout"):
    folder = pipeline.settings.artifacts_directory
    spec = json.loads((folder / "splits.json").read_text())
    ids = spec["splits"][split]
    approved = folder / "annotations.approved.jsonl"
    reference_file = approved if approved.exists() else folder / "annotations.draft.jsonl"
    references = {row["conversation_id"]: row for row in map(json.loads, reference_file.open())}
    overlap = set(ids) & set(spec["few_shot_ids"])
    pairs = collections.defaultdict(list)
    missing, used, unapproved = [], [], []
    for ident in ids:
        reference = references.get(ident)
        if reference is None:
            missing.append({"conversation_id": ident, "reason": "reference_missing"})
            continue
        if reference.get("rubric_version") not in {None, pipeline.assets.rubric["version"]}:
            missing.append({"conversation_id": ident, "reason": "reference_rubric_version_mismatch"})
            continue
        if ident in overlap:
            continue  # Do not report own few-shot examples as independent evals.
        current = pipeline.store.latest_analysis(ident, pipeline.analyzer_signature)
        if current is None:
            missing.append({"conversation_id": ident, "reason": "current_analysis_missing"})
            continue
        expected = reference.get("expected", reference)
        actual = current["result"]
        for field in ["outcome", "sentiment_start", "sentiment_end"]:
            pairs[field].append((expected[field]["value"], actual[field]["value"]))
        for criterion in CRITERIA:
            pairs[criterion].append((expected["criteria"][criterion]["status"], actual["criteria"][criterion]["status"]))
        used.append(ident)
        if reference.get("review_status") != "approved":
            unapproved.append(ident)
    return {"split": split, "expected_cases": len(ids), "scored_cases": len(used),
            "coverage": len(used) / (len(ids) - len(overlap)) if len(ids) > len(overlap) else None,
            "excluded_few_shot_ids": sorted(overlap), "missing": missing,
            "reference_file": reference_file.name, "unapproved_reference_ids": unapproved,
            "human_gold": bool(used) and not unapproved, "assets_are_draft": pipeline.assets.draft,
            "analyzer_signature": pipeline.analyzer_signature,
            "metrics": {key: classification_scores(pairs[key]) for key in ["outcome", "sentiment_start", "sentiment_end", *CRITERIA]},
            "notice": "Draft and small-sample scores are diagnostic only. No recommendation text exact-match or real-world quality claim."}


def evaluate_judge(pipeline, reference_path: Path):
    """Reference rows: analysis_id, expected_verdict, review_status=approved."""
    refs = [json.loads(line) for line in reference_path.read_text().splitlines() if line.strip()]
    pairs, missing, unapproved = [], [], []
    signature = pipeline.assets.judge_signature(pipeline.settings.openrouter_judge_model)
    seen = set()
    for ref in refs:
        aid = ref["analysis_id"]
        if aid in seen or ref["expected_verdict"] not in {"pass", "fail", "insufficient_data"}:
            raise ValueError("invalid_judge_reference")
        seen.add(aid)
        judgment = pipeline.store.latest_judgment(aid, signature)
        if judgment is None:
            missing.append(aid)
            continue
        pairs.append((ref["expected_verdict"], judgment["result"]["verdict"]))
        if ref.get("review_status") != "approved":
            unapproved.append(aid)
    return {"expected_cases": len(refs), "scored_cases": len(pairs), "missing_analysis_ids": missing,
            "human_gold": bool(pairs) and not unapproved, "unapproved_reference_ids": unapproved,
            "metrics": classification_scores(pairs)}
