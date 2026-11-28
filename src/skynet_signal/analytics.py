import collections
from datetime import date, timedelta

from .contracts import CRITERIA, OUTCOMES, STATUSES, TONES


def proportion(n, total):
    return n / total if total else None


def accepted(row):
    return row["analysis"] is not None and (row["judgment"] is None or row["judgment"]["verdict"] == "pass")


def summary(rows):
    included = [r for r in rows if accepted(r)]
    outcomes = dict.fromkeys(OUTCOMES, 0)
    tones = dict.fromkeys(TONES, 0)
    criteria = {c: dict.fromkeys(STATUSES, 0) for c in CRITERIA}
    for row in included:
        a = row["analysis"]
        outcomes[a["outcome"]["value"]] += 1
        tones[a["sentiment_end"]["value"]] += 1
        for key in CRITERIA:
            criteria[key][a["criteria"][key]["status"]] += 1
    total = len(rows)
    return {
        "total_conversations": total, "analyzed_conversations": sum(r["analysis"] is not None for r in rows),
        "included_conversations": len(included), "needs_review": sum(r["analysis"] is not None and not accepted(r) for r in rows),
        "without_current_analysis": sum(r["analysis"] is None for r in rows),
        "analysis_coverage": proportion(sum(r["analysis"] is not None for r in rows), total),
        "judge_checked": sum(r["judgment"] is not None for r in rows),
        "outcomes": outcomes, "outcome_rates": {k: proportion(v, len(included)) for k, v in outcomes.items()},
        "sentiment_end": tones, "sentiment_rates": {k: proportion(v, len(included)) for k, v in tones.items()},
        "criteria": criteria,
    }


def previous_month(month):
    year, number = map(int, month.split("-"))
    return (date(year, number, 1) - timedelta(days=1)).strftime("%Y-%m")


def dashboard(pipeline, *, employee_id=None, month=None, top=3, dataset_split=None):
    rows = pipeline.store.dashboard_rows(pipeline.analyzer_signature,
        pipeline.assets.judge_signature(pipeline.settings.openrouter_judge_model),
        employee_id=employee_id, dataset_split=dataset_split)
    months = sorted({r["month"] for r in rows})
    selected = month or (months[-1] if months else None)
    current = [r for r in rows if r["month"] == selected]
    before_month = previous_month(selected) if selected else None
    before = [r for r in rows if r["month"] == before_month]
    stats, previous = summary(current), summary(before)
    ranking = {"to_improve": [], "what_is_good": []}
    for kind, status in [("to_improve", "not_met"), ("what_is_good", "met")]:
        for criterion in CRITERIA:
            counts, old = stats["criteria"][criterion], previous["criteria"][criterion]
            denominator = counts["met"] + counts["not_met"]
            old_denominator = old["met"] + old["not_met"]
            count = counts[status]
            if not count:
                continue
            rate = proportion(count, denominator)
            old_rate = proportion(old[status], old_denominator)
            definition = pipeline.assets.rubric["criteria"][criterion]
            examples = [r["id"] for r in current if accepted(r) and r["analysis"]["criteria"][criterion]["status"] == status][:3]
            ranking[kind].append({"code": criterion, "title": definition["title"], "count": count,
                "evaluated_count": denominator, "rate": rate, "previous_rate": old_rate,
                "delta_pp": (rate-old_rate)*100 if rate is not None and old_rate is not None else None,
                "action": definition["improvement"] if kind == "to_improve" else definition["good_practice"],
                "conversation_ids": examples})
        ranking[kind].sort(key=lambda r: (-r["count"], r["code"]))
        ranking[kind] = ranking[kind][:top]
    return {"employee_id": employee_id, "month": selected, "previous_month": before_month,
            "summary": stats, "previous_summary": previous, **ranking,
            "monthly": [{"month": m, **summary([r for r in rows if r["month"] == m])} for m in months],
            "assets_are_draft": pipeline.assets.draft,
            "is_synthetic": bool(current) and all(r["payload"]["is_synthetic"] for r in current),
            "rate_denominator": "included_conversations; judge-failed/uncertain and missing analyses excluded"}


def journal(pipeline, *, employee_id=None, month=None, sort="date_desc", page=1, page_size=20, dataset_split=None):
    rows = pipeline.store.dashboard_rows(pipeline.analyzer_signature,
        pipeline.assets.judge_signature(pipeline.settings.openrouter_judge_model),
        employee_id=employee_id, dataset_split=dataset_split)
    if month:
        rows = [r for r in rows if r["month"] == month]
    result = []
    for row in rows:
        a, judgment = row["analysis"], row["judgment"]
        result.append({"conversation_id": row["id"], "employee_id": row["employee_id"], "employee_name": row["employee_name"],
            "started_at": row["started_at"], "duration_seconds": row["payload"].get("duration_seconds"),
            "outcome": a["outcome"]["value"] if a else None,
            "sentiment_end": a["sentiment_end"]["value"] if a else None,
            "issue_count": len(a["to_improve"]) if a else None,
            "judge_verdict": judgment["verdict"] if judgment else None,
            "processing_status": "needs_review" if a and not accepted(row) else "analyzed" if a else "not_analyzed"})
    keys = {
        "date_desc": (lambda r: (r["started_at"], r["conversation_id"]), True),
        "date_asc": (lambda r: (r["started_at"], r["conversation_id"]), False),
        "issues_desc": (lambda r: (r["issue_count"] if r["issue_count"] is not None else -1, r["conversation_id"]), True),
        "issues_asc": (lambda r: (r["issue_count"] if r["issue_count"] is not None else float("inf"), r["conversation_id"]), False),
        "duration_desc": (lambda r: r["duration_seconds"] if r["duration_seconds"] is not None else -1, True),
        "duration_asc": (lambda r: r["duration_seconds"] if r["duration_seconds"] is not None else float("inf"), False),
        "outcome": (lambda r: r["outcome"] or "zz", False),
        "tone": (lambda r: {"negative": 0, "neutral": 1, "positive": 2, "unclear": 3}.get(r["sentiment_end"], 4), False),
    }
    key, reverse = keys[sort]
    result.sort(key=key, reverse=reverse)
    start = (page-1)*page_size
    return {"total": len(result), "page": page, "page_size": page_size, "items": result[start:start+page_size]}
