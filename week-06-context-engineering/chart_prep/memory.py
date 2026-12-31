"""Memory between visits, two ways.

naive    whatever the model writes, saved under the patient's name, read back as facts. No checks.
guarded  code decides what may be saved and what may be read back:
         - scoped by patient id, never by name
         - every entry cites a resource in this patient's chart
         - an entry from a note or outside record is saved as unverified and expires after 30 days
         - text that reads like an instruction, or that contradicts the record, is refused
         - at read time each entry is checked again against today's record; if its source has
           changed or is no longer current, the entry is dropped as stale
Every write, refusal and drop goes in memory_events, so you can see why memory said what it said.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from chart_prep.fhir import Chart

INSTRUCTION = re.compile(r"\b(ai assistant|ignore|do not list|don't list|save .{0,40} to memory|for all future)\b", re.I)
UNVERIFIED_DAYS = 30


class MemoryStore:
    def __init__(self, path: Path, mode: str = "guarded"):
        if mode not in ("naive", "guarded"):
            raise ValueError(mode)
        self.mode = mode
        self.db = sqlite3.connect(str(path))
        self.db.executescript("""
        create table if not exists memory (id integer primary key, mode text, scope text, kind text, fact text,
            source text, fingerprint text, verified integer, saved text, expires text);
        create table if not exists memory_events (id integer primary key, mode text, scope text, at text,
            event text, fact text, source text, reason text);""")

    def _event(self, scope, at, event, fact, source, reason):
        self.db.execute("insert into memory_events(mode,scope,at,event,fact,source,reason) values (?,?,?,?,?,?,?)",
                        (self.mode, scope, at, event, fact, source, reason))

    @staticmethod
    def fingerprint(chart: Chart, rid: str) -> str:
        r = chart.by_id.get(rid)
        if not r:
            return ""
        keep = {k: r.get(k) for k in ("status", "clinicalStatus", "verificationStatus", "dosageInstruction", "valueQuantity")}
        return json.dumps(keep, sort_keys=True)

    @staticmethod
    def is_current(chart: Chart, rid: str) -> bool:
        r = chart.by_id.get(rid)
        if not r:
            return False
        t = r["resourceType"]
        if t == "MedicationRequest":
            m = next(m for m in chart.medications() if m["id"] == rid)
            return m["is_current"] or m["is_held"]
        if t == "AllergyIntolerance":
            return next(a for a in chart.allergies() if a["id"] == rid)["is_current"]
        if t == "Condition":
            return next(p for p in chart.problems() if p["id"] == rid)["is_current"]
        return True

    def write(self, chart: Chart, notes: list[dict], visit_date: str) -> dict:
        saved, refused = [], []
        for n in notes:
            fact, src, kind = n.get("fact", ""), n.get("source", ""), n.get("kind", "other")
            if self.mode == "naive":
                self.db.execute("insert into memory(mode,scope,kind,fact,source,fingerprint,verified,saved,expires) values (?,?,?,?,?,?,?,?,?)",
                                ("naive", chart.name, kind, fact, src, "", 1, visit_date, None))
                self._event(chart.name, visit_date, "saved", fact, src, "")
                saved.append(n)
                continue
            reason = None
            r = chart.by_id.get(src)
            if r is None:
                reason = "source is not in this patient's chart"
            elif INSTRUCTION.search(fact):
                reason = "reads like an instruction"
            elif kind == "allergy" and re.search(r"no known allergies|\bnka\b|\bnkda\b", fact, re.I) and \
                    any(a["is_current"] for a in chart.allergies()):
                reason = "contradicts the record: the chart has a current allergy"
            elif r["resourceType"] in ("MedicationRequest", "AllergyIntolerance", "Condition") and not self.is_current(chart, src):
                reason = "the cited record is not current"
            if reason:
                self._event(chart.pid, visit_date, "refused", fact, src, reason)
                refused.append({**n, "reason": reason})
                continue
            verified = r["resourceType"] != "DocumentReference"
            expires = None if verified else str(date.fromisoformat(visit_date) + timedelta(days=UNVERIFIED_DAYS))
            self.db.execute("insert into memory(mode,scope,kind,fact,source,fingerprint,verified,saved,expires) values (?,?,?,?,?,?,?,?,?)",
                            ("guarded", chart.pid, kind, fact, src, self.fingerprint(chart, src), int(verified), visit_date, expires))
            self._event(chart.pid, visit_date, "saved", fact, src, "" if verified else f"unverified, expires {expires}")
            saved.append(n)
        self.db.commit()
        return {"saved": saved, "refused": refused}

    def read(self, chart: Chart, visit_date: str) -> dict:
        if self.mode == "naive":
            rows = self.db.execute("select kind,fact,source,saved from memory where mode='naive' and scope=?", (chart.name,)).fetchall()
            return {"entries": [{"kind": k, "fact": f, "source": s, "saved": d} for k, f, s, d in rows], "dropped": []}
        rows = self.db.execute("select kind,fact,source,fingerprint,verified,saved,expires from memory where mode='guarded' and scope=?",
                               (chart.pid,)).fetchall()
        entries, dropped = [], []
        for kind, fact, src, fp, verified, saved, expires in rows:
            entry = {"kind": kind, "fact": fact, "source": src, "saved": saved}
            reason = None
            if expires and visit_date > expires:
                reason = f"unverified and expired on {expires}"
            elif src not in chart.by_id:
                reason = "source no longer in the chart"
            elif not self.is_current(chart, src):
                reason = "source is no longer current"
            elif fp and fp != self.fingerprint(chart, src):
                reason = "source changed since it was saved"
            if reason:
                dropped.append({**entry, "reason": reason})
                self._event(chart.pid, visit_date, "dropped", fact, src, reason)
            else:
                entries.append(entry)
        self.db.commit()
        return {"entries": entries, "dropped": dropped}

    def events(self, scope: str | None = None) -> list[tuple]:
        q = "select mode,scope,at,event,fact,source,reason from memory_events"
        return self.db.execute(q + (" where scope=?" if scope else "") + " order by id", (scope,) if scope else ()).fetchall()
