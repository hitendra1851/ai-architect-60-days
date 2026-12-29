"""Matching rules. Everything here is plain code, so the same input always gives the same answer.

The model never decides what counts as a hit. It can search with extra name variants,
but the rows it finds go through these same rules.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

HIT_STATUSES = ("match", "possible_match", "deactivated", "not_screened")   # each one sends the report to a person
QUIET_STATUSES = ("clear", "not_applicable", "cleared_by_review")
SEVERITY = {"match": 5, "deactivated": 4, "possible_match": 3, "not_screened": 2,
            "cleared_by_review": 1, "clear": 0, "not_applicable": 0}

US_ADDRESS = re.compile(r",\s*([A-Z]{2})\s+(\d{5})(?:-\d{4})?\s*$")
TITLES = {"dr", "dra", "med", "md", "do", "phd", "np", "pa", "rn", "dnp", "mbbs", "facp", "prof"}
BUSINESS_WORDS = {"lab", "labs", "laboratory", "laboratories", "clinical", "clinic", "services", "service",
                  "inc", "llc", "corp", "co", "ltd", "the", "of", "and", "medical", "diagnostic",
                  "diagnostics", "regional", "center", "centre", "group", "pc", "pllc", "lp"}


def npi_valid(npi: str | None) -> bool:
    """NPI check digit: Luhn over '80840' + the first 9 digits (CMS's NPI check digit rule)."""
    if not npi or not re.fullmatch(r"\d{10}", npi):
        return False
    digits = [int(c) for c in "80840" + npi[:9]]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10 == int(npi[9])


def fold(text: str) -> str:
    """Upper case, no accents, letters and digits only (O'NEIL -> ONEIL, Ibáñez -> IBANEZ)."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def person_name(printed: str | None) -> dict | None:
    """'Dr. Thomas J. Wade, MD' or 'WADE, THOMAS J' -> first, middle, last. Stops at any note after the name."""
    if not printed:
        return None
    name = re.split(r"\s[-\u2013\u2014]\s|[(\[;:]", printed)[0].strip()
    if "," in name:
        last, rest = name.split(",", 1)
        words = [w for w in re.split(r"[\s.]+", rest) if w and fold(w).lower() not in TITLES]
        if not words:   # 'Thomas Wade, MD': the comma was before a title
            return person_name(last)
        first, middle = words[0], " ".join(words[1:])
    else:
        words = [w for w in re.split(r"[\s.]+", name) if w and fold(w).lower() not in TITLES]
        if len(words) < 2:
            return None
        first, last, middle = words[0], words[-1], " ".join(words[1:-1])
    return {"first": first, "middle": middle, "last": last.strip()}


def us_state(address: str | None) -> str | None:
    m = US_ADDRESS.search(address or "")
    return m.group(1) if m else None


def business_tokens(name: str | None) -> set[str]:
    words = {fold(w) for w in re.split(r"[\s,.&/-]+", name or "") if w}
    return {w for w in words if w and w.lower() not in BUSINESS_WORDS}


def business_matches(report_name: str, list_name: str) -> bool:
    """Every distinctive word of the lab's name is in the list's business name."""
    mine = business_tokens(report_name)
    return bool(mine) and mine <= business_tokens(list_name)


def name_matches(person: dict, row: dict, first_letters: int = 3) -> bool:
    """Same last name, first name starting with the same few letters (what OIG's own search tips suggest)."""
    if fold(person["last"]) != fold(row.get("LASTNAME", "")):
        return False
    a, b = fold(person["first"]), fold(row.get("FIRSTNAME", ""))
    n = min(first_letters, len(a), len(b))
    return n > 0 and a[:n] == b[:n]


def row_npi(row: dict) -> str | None:
    npi = (row.get("NPI") or "").strip()
    return None if not npi or set(npi) == {"0"} else npi


def fingerprint(row: dict) -> str:
    """The same person on the same row, across list releases. A changed row gets a new fingerprint."""
    keys = ("LASTNAME", "FIRSTNAME", "MIDNAME", "BUSNAME", "NPI", "DOB", "STATE", "EXCLTYPE", "EXCLDATE")
    raw = "|".join((row.get(k) or "").strip().upper() for k in keys)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def judge_exclusion_row(row: dict, report_npi: str | None, entity: str) -> str:
    """One list row against one provider or lab. Returns match, possible_match or ruled_out."""
    listed = row_npi(row)
    if entity == "provider" and listed and npi_valid(report_npi):
        return "match" if listed == report_npi else "ruled_out"   # a different real NPI is a different person
    return "possible_match"      # name only: OIG says a name match alone is not enough, so a person checks


def worst(statuses) -> str:
    statuses = list(statuses)
    return max(statuses, key=lambda s: SEVERITY[s]) if statuses else "clear"
