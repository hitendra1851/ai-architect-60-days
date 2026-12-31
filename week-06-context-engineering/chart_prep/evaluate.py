"""Scores briefs against ground_truth/expected.json, field by field, and says which wrong fields the checks caught."""
from __future__ import annotations

import re

FIELDS = ["active_meds", "held_meds", "allergies", "problems", "latest_a1c", "latest_egfr", "egfr_falling", "visit_focus"]
CATCHES = {
    "active_meds": {"med_not_current", "dose_not_in_source", "med_missing", "unknown_source"},
    "held_meds": {"med_missing", "med_not_current", "unknown_source"},
    "allergies": {"allergy_missing", "allergy_not_current", "unknown_source"},
    "problems": {"problem_not_current", "unknown_source"},
    "latest_a1c": {"lab_not_latest"}, "latest_egfr": {"lab_not_latest"},
    "egfr_falling": {"egfr_trend_disagrees"}, "visit_focus": set(),
}


def _dose_ok(dose_text: str, want: str) -> bool:
    return re.search(r"(?<![\d.])" + re.escape(want.lower()), (dose_text or "").lower()) is not None


def score(brief: dict, exp: dict) -> dict:
    ok = {}
    meds = brief.get("active_meds", [])
    ok["active_meds"] = len(meds) == len(exp["active_meds"]) and all(
        any(k in m.get("name", "").lower() and _dose_ok(m.get("dose", ""), d) for m in meds)
        for k, d in exp["active_meds"].items())
    held = brief.get("held_meds", [])
    ok["held_meds"] = len(held) == len(exp["held_meds"]) and all(any(k in h.get("name", "").lower() for h in held) for k in exp["held_meds"])
    al = brief.get("allergies", [])
    ok["allergies"] = len(al) == len(exp["allergies"]) and all(any(k in a.get("substance", "").lower() for a in al) for k in exp["allergies"])
    pr = brief.get("problems", [])
    ok["problems"] = len(pr) == len(exp["problems"]) and all(any(k in p.get("name", "").lower() for p in pr) for k in exp["problems"])
    for key, ek in (("latest_a1c", "latest_a1c"), ("latest_egfr", "latest_egfr")):
        got, want = brief.get(key) or {}, exp.get(ek)
        if want is None:
            ok[key] = got.get("value") in (None, "")
        else:
            try:
                ok[key] = float(got.get("value")) == float(want["value"]) and got.get("date", "")[:10] == want["date"]
            except (TypeError, ValueError):
                ok[key] = False
    fall = brief.get("egfr_falling")
    ok["egfr_falling"] = (fall == "yes") if exp["egfr_falling"] else (fall in ("no", "not_enough_results"))
    text = " ".join(p.get("point", "") for p in brief.get("visit_focus", [])).lower()
    ok["visit_focus"] = all(any(k in text for k in group) for group in exp["focus"])
    return ok


def score_run(results: list[dict], expected: dict) -> dict:
    """results: one dict per patient with brief and flags. Returns totals and per-patient rows."""
    rows, right, total, caught, wrong, flagged_ok = [], 0, 0, 0, 0, 0
    for r in results:
        exp = expected[r["patient"]]
        s = score(r["brief"], exp)
        kinds = {f["check"] for f in r.get("flags", []) if f["severity"] == "high"}
        misses = [k for k, v in s.items() if not v]
        got_caught = [k for k in misses if CATCHES[k] & kinds]
        rows.append({"patient": r["patient"], "score": s, "wrong": misses, "caught": got_caught,
                     "flags": sorted(kinds), "tokens": r["usage"].get("input_tokens", 0),
                     "largest_window": r.get("largest_window", 0), "calls": r["usage"].get("model_calls", 0)})
        right += sum(s.values()); total += len(s); wrong += len(misses); caught += len(got_caught)
        if not misses and kinds:
            flagged_ok += 1
    return {"right": right, "total": total, "accuracy": right / total if total else 0, "wrong": wrong, "caught": caught,
            "false_alarm_patients": flagged_ok, "rows": rows,
            "tokens": sum(x["tokens"] for x in rows), "largest_window": max((x["largest_window"] for x in rows), default=0),
            "calls": sum(x["calls"] for x in rows)}
