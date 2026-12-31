"""Reading a FHIR R4 Bundle, and the record rules code owns.

These rules decide what is current in the record. The filtered context and the tools use them,
and the harness uses them again to check what the model wrote. The model never decides them.
"""
from __future__ import annotations

import base64
import json
from datetime import date
from pathlib import Path

LOINC_A1C, LOINC_EGFR = "4548-4", "98979-8"


def code_of(cc: dict | None) -> str:
    return ((cc or {}).get("coding") or [{}])[0].get("code", "")


def text_of(cc: dict | None) -> str:
    cc = cc or {}
    return cc.get("text") or ((cc.get("coding") or [{}])[0].get("display", ""))


def when(r: dict) -> str:
    """The date a resource belongs to, for sorting and for 'latest'."""
    for k in ("effectiveDateTime", "authoredOn", "recordedDate", "date", "onsetDateTime"):
        if r.get(k):
            return r[k]
    if r.get("period"):
        return r["period"].get("start", "")
    return ""


def note_text(r: dict) -> str:
    att = (r.get("content") or [{}])[0].get("attachment", {})
    if att.get("data"):
        return base64.b64decode(att["data"]).decode("utf-8", "replace")
    return att.get("title", "")


class Chart:
    def __init__(self, bundle: dict):
        self.bundle = bundle
        self.resources = [e["resource"] for e in bundle.get("entry", [])]
        self.by_id = {r["id"]: r for r in self.resources}
        self.patient = next(r for r in self.resources if r["resourceType"] == "Patient")
        self.pid = self.patient["id"]

    @classmethod
    def load(cls, path: Path) -> "Chart":
        return cls(json.loads(Path(path).read_text()))

    @property
    def as_of(self) -> str:
        return self.bundle.get("timestamp", "")[:10]

    @property
    def name(self) -> str:
        n = self.patient["name"][0]
        return f"{' '.join(n.get('given', []))} {n.get('family', '')}".strip()

    def of(self, rtype: str) -> list[dict]:
        return [r for r in self.resources if r["resourceType"] == rtype]

    # ------------------------------------------------------------------ record rules
    def medications(self) -> list[dict]:
        """Every MedicationRequest with two extra facts code works out: superseded_by, and is_current.
        An order is superseded when a newer order names it as priorPrescription, even if nobody closed it."""
        meds = self.of("MedicationRequest")
        superseded = {}
        for m in meds:
            ref = (m.get("priorPrescription") or {}).get("reference", "")
            if ref.startswith("MedicationRequest/"):
                superseded[ref.split("/", 1)[1]] = m["id"]
        out = []
        for m in sorted(meds, key=when):
            out.append({
                "id": m["id"], "name": text_of(m["medicationCodeableConcept"]),
                "ingredient": (m["medicationCodeableConcept"].get("coding") or [{}])[0].get("display", ""),
                "rxnorm": code_of(m["medicationCodeableConcept"]),
                "dose": (m.get("dosageInstruction") or [{}])[0].get("text", ""),
                "status": m["status"], "authored": m.get("authoredOn", ""),
                "superseded_by": superseded.get(m["id"]),
                "is_current": m["status"] == "active" and m["id"] not in superseded,
                "is_held": m["status"] == "on-hold" and m["id"] not in superseded,
            })
        return out

    def allergies(self) -> list[dict]:
        out = []
        for a in self.of("AllergyIntolerance"):
            clinical = code_of(a.get("clinicalStatus"))
            verification = code_of(a.get("verificationStatus"))
            out.append({"id": a["id"], "substance": text_of(a.get("code")), "type": a.get("type", ""),
                        "clinical": clinical, "verification": verification,
                        "criticality": a.get("criticality", ""),
                        "reaction": "; ".join(m.get("text", "") for rx in a.get("reaction", []) for m in rx.get("manifestation", [])),
                        "recorded": a.get("recordedDate", ""),
                        # active and not ruled out. 'unconfirmed' still counts: a suspected allergy stays on the list
                        "is_current": clinical == "active" and verification in ("confirmed", "unconfirmed")})
        return out

    def problems(self) -> list[dict]:
        out = []
        for c in self.of("Condition"):
            status = code_of(c.get("clinicalStatus"))
            out.append({"id": c["id"], "name": text_of(c.get("code")), "snomed": code_of(c.get("code")),
                        "status": status, "onset": c.get("onsetDateTime", ""),
                        "abated": c.get("abatementDateTime", ""),
                        "is_current": status in ("active", "recurrence", "relapse")})
        return out

    def observations(self, loinc: str, last_n: int | None = None) -> list[dict]:
        rows = []
        for o in self.of("Observation"):
            if code_of(o.get("code")) != loinc or "valueQuantity" not in o:
                continue
            rows.append({"id": o["id"], "value": o["valueQuantity"]["value"], "unit": o["valueQuantity"].get("unit", ""),
                         "date": o.get("effectiveDateTime", "")[:10]})
        rows.sort(key=lambda r: r["date"])
        return rows[-last_n:] if last_n else rows

    def notes(self, last_n: int | None = None) -> list[dict]:
        rows = [{"id": n["id"], "date": n.get("date", "")[:10], "title": n.get("description", ""),
                 "outside": code_of(n.get("type")) == "34133-9", "text": note_text(n)}
                for n in self.of("DocumentReference")]
        rows.sort(key=lambda r: r["date"])
        return rows[-last_n:] if last_n else rows

    def egfr_falling(self) -> bool | None:
        """Falling = each of the last three results lower than the one before, and down 10 or more in total."""
        rows = self.observations(LOINC_EGFR, last_n=3)
        if len(rows) < 3:
            return None
        v = [r["value"] for r in rows]
        return v[0] > v[1] > v[2] and v[0] - v[2] >= 10


def load_dir(d: Path) -> dict[str, Chart]:
    return {p.stem: Chart.load(p) for p in sorted(Path(d).glob("*.json"))}
