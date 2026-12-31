"""The brief the model must return, as strict tool schemas. Every value carries the id of the resource it came from."""
from __future__ import annotations

SRC = {"type": "string", "description": "id of the FHIR resource this came from, e.g. p02-medrx0005"}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _arr(props: dict) -> dict:
    return {"type": "array", "items": _obj(props)}


LAB = _obj({"value": {"type": ["number", "null"]}, "date": {"type": "string"}, "source": SRC})

FIELDS = {
    "active_meds": _arr({"name": {"type": "string"}, "dose": {"type": "string"}, "source": SRC}),
    "held_meds": _arr({"name": {"type": "string"}, "source": SRC}),
    "allergies": _arr({"substance": {"type": "string"}, "reaction": {"type": "string"}, "source": SRC}),
    "problems": _arr({"name": {"type": "string"}, "source": SRC}),
    "latest_a1c": LAB,
    "latest_egfr": LAB,
    "egfr_falling": {"type": "string", "enum": ["yes", "no", "not_enough_results"]},
    "visit_focus": _arr({"point": {"type": "string"}, "source": SRC}),
    "memory_notes": _arr({"fact": {"type": "string"},
                          "kind": {"type": "string", "enum": ["medication", "allergy", "problem", "other"]},
                          "source": SRC}),
}

WORKER_FIELDS = {
    "meds_allergies": ["active_meds", "held_meds", "allergies", "memory_notes"],
    "labs": ["latest_a1c", "latest_egfr", "egfr_falling"],
    "notes": ["problems", "visit_focus", "memory_notes"],
}
BRIEF_FIELDS = [k for k in FIELDS]


def submit_tool(fields: list[str], name: str = "submit_brief") -> dict:
    return {"name": name, "strict": True,
            "description": "Submit your answer. Call this once, at the end. Every item needs the id of the resource it came from.",
            "input_schema": _obj({k: FIELDS[k] for k in fields})}


def empty_brief() -> dict:
    return {"active_meds": [], "held_meds": [], "allergies": [], "problems": [],
            "latest_a1c": {"value": None, "date": "", "source": ""},
            "latest_egfr": {"value": None, "date": "", "source": ""},
            "egfr_falling": "not_enough_results", "visit_focus": [], "memory_notes": []}
