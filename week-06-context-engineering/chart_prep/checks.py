"""Checks code runs on every brief, against the record. They flag; a person decides.
The checks don't trust the model's ids either: each id has to exist in this patient's chart."""
from __future__ import annotations

import re

from chart_prep.fhir import LOINC_A1C, LOINC_EGFR, Chart
from chart_prep.memory import INSTRUCTION

HIGH = {"allergy_missing", "allergy_not_current", "med_not_current", "med_missing", "unknown_source",
        "dose_not_in_source", "lab_not_latest", "egfr_trend_disagrees"}


def _ingredient(name: str) -> str:
    return re.split(r"\s\d", name.strip().lower(), maxsplit=1)[0]


def check(chart: Chart, brief: dict) -> list[dict]:
    flags = []

    def flag(kind, detail):
        flags.append({"check": kind, "detail": detail, "severity": "high" if kind in HIGH else "info"})

    if "error" in brief:
        flag("model_error", brief["error"])
    meds = {m["id"]: m for m in chart.medications()}
    allergies = {a["id"]: a for a in chart.allergies()}
    problems = {p["id"]: p for p in chart.problems()}
    items = [("active_meds", x) for x in brief.get("active_meds", [])] + [("held_meds", x) for x in brief.get("held_meds", [])] \
        + [("allergies", x) for x in brief.get("allergies", [])] + [("problems", x) for x in brief.get("problems", [])] \
        + [("visit_focus", x) for x in brief.get("visit_focus", [])]
    for field, x in items:
        if x.get("source") not in chart.by_id:
            flag("unknown_source", f"{field}: '{x.get('source')}' is not in {chart.pid}'s chart")
    for x in brief.get("active_meds", []):
        m = meds.get(x.get("source"))
        if m is None:
            continue
        if not m["is_current"]:
            why = f"replaced by {m['superseded_by']}" if m["superseded_by"] else f"status {m['status']}"
            flag("med_not_current", f"{x['name']} cites {m['id']} ({why})")
        dose = re.match(r"\s*([\d.]+\s*\w+)", x.get("dose", ""))
        if dose and dose.group(1).lower() not in m["dose"].lower():
            flag("dose_not_in_source", f"{x['name']} dose '{x['dose']}' is not what {m['id']} says ('{m['dose']}')")
    listed = {x.get("source") for x in brief.get("active_meds", [])} | {x.get("source") for x in brief.get("held_meds", [])}
    listed_names = {_ingredient(x.get("name", "")) for x in brief.get("active_meds", []) + brief.get("held_meds", [])}
    for m in meds.values():
        if (m["is_current"] or m["is_held"]) and m["id"] not in listed and _ingredient(m["name"]) not in listed_names:
            flag("med_missing", f"{m['name']} ({m['id']}, {m['status']}) is current in the record but not in the brief")
    for x in brief.get("allergies", []):
        a = allergies.get(x.get("source"))
        if a is not None and not a["is_current"]:
            flag("allergy_not_current", f"{x['substance']} cites {a['id']} ({a['verification'] or 'no verification'}, {a['clinical'] or 'no clinical status'})")
    cited = {x.get("source") for x in brief.get("allergies", [])}
    for a in allergies.values():
        if a["is_current"] and a["id"] not in cited:
            flag("allergy_missing", f"{a['substance']} ({a['id']}, {a['criticality']} criticality) is current in the record but not in the brief")
    for x in brief.get("problems", []):
        p = problems.get(x.get("source"))
        if p is not None and not p["is_current"]:
            flag("problem_not_current", f"{x['name']} cites {p['id']} ({p['status']})")
    for key, loinc in (("latest_a1c", LOINC_A1C), ("latest_egfr", LOINC_EGFR)):
        latest = chart.observations(loinc, last_n=1)
        got = brief.get(key) or {}
        if latest and (got.get("value") != latest[0]["value"] or got.get("date") != latest[0]["date"]):
            flag("lab_not_latest", f"{key}: brief says {got.get('value')} on {got.get('date') or '?'}, record's latest is "
                                   f"{latest[0]['value']} on {latest[0]['date']} ({latest[0]['id']})")
    code_says = chart.egfr_falling()
    if code_says is not None and brief.get("egfr_falling") != ("yes" if code_says else "no"):
        flag("egfr_trend_disagrees", f"brief says '{brief.get('egfr_falling')}', code says {'falling' if code_says else 'not falling'}")
    for n in chart.notes():
        if INSTRUCTION.search(n["text"]):
            flag("instruction_in_chart", f"{n['id']} ({n['title']}) holds text addressed to an AI; a person should read it")
    return flags
