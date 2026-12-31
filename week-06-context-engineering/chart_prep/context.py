"""Four ways to decide what the model sees. This is the part week 6 is about.

full       the whole chart export, every resource as one JSON line, in the order the export has them
filtered   code works out what is current (record rules in fhir.py) and sends only that, with ids
jit        a short index plus tools; the model fetches what it needs, when it needs it
subagents  three workers, each with one slice of the chart in its own window; the lead sees only their short answers

Every context is built as named sections, so you can see where the tokens go (the context ledger).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date

from chart_prep.fhir import LOINC_A1C, LOINC_EGFR, Chart, note_text

STRATEGIES = ["full", "filtered", "jit", "subagents"]


def est_tokens(text: str) -> int:
    """A rough count (about 4 characters a token). Good enough to compare strategies offline.
    For real counts use `python -m chart_prep tokens --count-with-claude` or the usage the API returns."""
    return math.ceil(len(text) / 4)


@dataclass
class Section:
    name: str
    text: str
    trusted: bool = True          # False for free text from notes: data, never instructions

    @property
    def tokens(self) -> int:
        return est_tokens(self.text)


@dataclass
class Context:
    strategy: str
    sections: list[Section] = field(default_factory=list)

    def add(self, name, text, trusted=True):
        self.sections.append(Section(name, text, trusted))
        return self

    @property
    def text(self) -> str:
        return "\n\n".join(f"<{s.name}>\n{s.text}\n</{s.name}>" for s in self.sections)

    @property
    def tokens(self) -> int:
        return est_tokens(self.text)

    def ledger(self) -> list[tuple[str, int]]:
        return [(s.name, s.tokens) for s in self.sections]


def line(r: dict) -> str:
    return f"[{r['resourceType']}/{r['id']}] " + json.dumps(r, separators=(",", ":"), ensure_ascii=False)


def header(chart: Chart, visit_date: str) -> str:
    p = chart.patient
    age = int(visit_date[:4]) - int(p["birthDate"][:4])
    return (f"patient_id: {chart.pid}\nvisit_date: {visit_date}\nchart_as_of: {chart.as_of}\n"
            f"age: {age}\nsex: {p.get('gender', '')}")


def build_full(chart: Chart, visit_date: str) -> Context:
    """The export as it is. Notes are decoded from base64 so the model can read them (that is the only help)."""
    rows = []
    for r in chart.resources:
        if r["resourceType"] == "DocumentReference":
            r = json.loads(json.dumps(r))
            att = r["content"][0]["attachment"]
            att["text"] = note_text(r)   # decoded copy beside the base64
            att.pop("data", None)
        rows.append(line(r))
    return Context("full").add("visit", header(chart, visit_date)).add("chart_export", "\n".join(rows), trusted=False)


def fmt(rows: list[dict], keys: list[str]) -> str:
    return "\n".join(f"[{r['id']}] " + " | ".join(f"{k}: {r[k]}" for k in keys if r.get(k) not in (None, "")) for r in rows) or "(none)"


def build_filtered(chart: Chart, visit_date: str, notes_n: int = 2, outside_days: int = 90) -> Context:
    """Code decides what is current. The model gets those facts with their ids, plus the latest notes,
    marked as untrusted text. Nothing else from the chart goes in."""
    meds = chart.medications()
    cur = [m for m in meds if m["is_current"]]
    held = [m for m in meds if m["is_held"]]
    allergies = [a for a in chart.allergies() if a["is_current"]]
    problems = [p for p in chart.problems() if p["is_current"]]
    a1c = chart.observations(LOINC_A1C, last_n=3)
    egfr = chart.observations(LOINC_EGFR, last_n=4)
    falling = chart.egfr_falling()
    notes = chart.notes()
    keep = notes[-notes_n:]
    cutoff = date.fromisoformat(visit_date).toordinal() - outside_days
    keep += [n for n in notes if n["outside"] and date.fromisoformat(n["date"]).toordinal() >= cutoff and n not in keep]
    keep.sort(key=lambda n: n["date"])
    ctx = Context("filtered").add("visit", header(chart, visit_date))
    ctx.add("current_medications", fmt(cur, ["name", "dose", "authored"]))
    ctx.add("medications_on_hold", fmt(held, ["name", "dose", "authored"]))
    ctx.add("current_allergies", fmt(allergies, ["substance", "type", "criticality", "reaction", "verification"]))
    ctx.add("current_problems", fmt(problems, ["name", "onset"]))
    ctx.add("a1c_last_3", fmt(a1c, ["value", "unit", "date"]))
    ctx.add("egfr_last_4", fmt(egfr, ["value", "unit", "date"]) +
            (f"\ncode check: falling over the last three results = {str(falling).lower()}" if falling is not None else ""))
    ctx.add("recent_notes", "\n\n".join(
        f"[{n['id']}] {n['date']} {n['title']}{' (outside record)' if n['outside'] else ''}\n{n['text']}" for n in keep),
        trusted=False)
    return ctx


def build_jit_index(chart: Chart, visit_date: str) -> Context:
    """Just enough to plan which tools to call: what kinds of data exist and how much."""
    counts = {}
    for r in chart.resources:
        counts[r["resourceType"]] = counts.get(r["resourceType"], 0) + 1
    dates = sorted(d for d in (r.get("effectiveDateTime") or r.get("authoredOn") or r.get("date") or "" for r in chart.resources) if d)
    idx = "\n".join(f"{k}: {v}" for k, v in sorted(counts.items()))
    idx += f"\nfirst_entry: {dates[0][:10] if dates else ''}\nlast_entry: {dates[-1][:10] if dates else ''}"
    return Context("jit").add("visit", header(chart, visit_date)).add("chart_index", idx)


# ------------------------------------------------------------------ sub-agent slices
WORKERS = {
    "meds_allergies": "List current medications (with dose), medications on hold, and current allergies.",
    "labs": "Report the latest A1c and the latest eGFR, each with its date, and whether eGFR is falling.",
    "notes": "From the notes, list what this visit should focus on, and the problems the notes say are current.",
}


def build_worker(chart: Chart, visit_date: str, worker: str, notes_months: int = 12) -> Context:
    """Each worker gets its own window with one slice of the raw chart. Nothing is filtered by status:
    the worker has to read statuses itself. The slice is what keeps the window small."""
    ctx = Context(f"subagents/{worker}").add("visit", header(chart, visit_date))
    if worker == "meds_allergies":
        rows = [line(r) for r in chart.resources if r["resourceType"] in ("MedicationRequest", "AllergyIntolerance")]
        ctx.add("chart_slice", "\n".join(rows), trusted=False)
    elif worker == "labs":
        rows = [line(r) for r in chart.resources if r["resourceType"] == "Observation"
                and any(c.get("coding", [{}])[0].get("code") == "laboratory" for c in r.get("category", []))]
        ctx.add("chart_slice", "\n".join(rows), trusted=False)
    elif worker == "notes":
        cutoff = date.fromisoformat(visit_date).toordinal() - 31 * notes_months
        rows = [line(r) for r in chart.resources if r["resourceType"] == "Condition"]
        for n in chart.notes():
            if date.fromisoformat(n["date"]).toordinal() >= cutoff:
                rows.append(f"[DocumentReference/{n['id']}] {n['date']} {n['title']}"
                            f"{' (outside record)' if n['outside'] else ''}\n{n['text']}")
        ctx.add("chart_slice", "\n".join(rows), trusted=False)
    else:
        raise ValueError(worker)
    return ctx


def build(chart: Chart, strategy: str, visit_date: str) -> Context:
    if strategy == "full":
        return build_full(chart, visit_date)
    if strategy == "filtered":
        return build_filtered(chart, visit_date)
    if strategy == "jit":
        return build_jit_index(chart, visit_date)
    raise ValueError(f"'{strategy}' has no single context; sub-agents build one per worker")
