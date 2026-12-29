"""SQLite: every screening, every reviewer decision, and an audit table that can't be edited."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS screenings (
    id INTEGER PRIMARY KEY AUTOINCREMENT, report TEXT, mode TEXT, ts TEXT, agent TEXT, model TEXT,
    prompt_version TEXT, releases_json TEXT, packet_json TEXT, transcript_json TEXT, output_json TEXT,
    final_json TEXT, issues_json TEXT, instruction_text TEXT, decision TEXT, seconds REAL, tool_calls INTEGER);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, reviewer TEXT, report TEXT, screening_id INTEGER,
    check_name TEXT, status_at_review TEXT, entity_key TEXT, row_id TEXT, fingerprint TEXT, release TEXT,
    decision TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, action TEXT, report TEXT, detail TEXT,
    model TEXT, prompt_version TEXT, releases TEXT);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'audit rows cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'audit rows cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS reviews_no_update BEFORE UPDATE ON reviews
BEGIN SELECT RAISE(ABORT, 'review decisions cannot be changed; record a new one'); END;
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def audit(self, actor, action, report=None, detail=None, model=None, prompt_version=None, releases=None):
        self.db.execute("INSERT INTO audit (ts, actor, action, report, detail, model, prompt_version, releases)"
                        " VALUES (?,?,?,?,?,?,?,?)",
                        (now(), actor, action, report, detail, model, prompt_version,
                         None if releases is None else json.dumps(releases)))
        self.db.commit()

    def add_screening(self, **cols) -> int:
        cols["ts"] = now()
        for k in ("releases", "packet", "transcript", "output", "final", "issues"):
            if k in cols:
                cols[k + "_json"] = json.dumps(cols.pop(k), ensure_ascii=False, default=list)
        keys = ", ".join(cols)
        cur = self.db.execute(f"INSERT INTO screenings ({keys}) VALUES ({', '.join('?' * len(cols))})",
                              tuple(cols.values()))
        self.db.commit()
        return cur.lastrowid

    def set_decision(self, screening_id: int, decision: str):
        self.db.execute("UPDATE screenings SET decision=? WHERE id=?", (decision, screening_id))
        self.db.commit()

    @staticmethod
    def _row(r):
        if r is None:
            return None
        d = dict(r)
        for k in list(d):
            if k.endswith("_json") and d[k] is not None:
                d[k[:-5]] = json.loads(d.pop(k))
        return d

    def latest(self, report: str | None = None, mode: str | None = None) -> list[dict]:
        q = "SELECT * FROM screenings s WHERE id = (SELECT MAX(id) FROM screenings t WHERE t.report=s.report"
        args = []
        if mode:
            q += " AND t.mode=?"
            args.append(mode)
        q += ")"
        if report:
            q += " AND report=?"
            args.append(report)
        return [self._row(r) for r in self.db.execute(q + " ORDER BY report", args)]

    def history(self, report: str) -> list[dict]:
        return [self._row(r) for r in self.db.execute("SELECT * FROM screenings WHERE report=? ORDER BY id", (report,))]

    def add_review(self, **cols):
        cols["ts"] = now()
        keys = ", ".join(cols)
        self.db.execute(f"INSERT INTO reviews ({keys}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))
        self.db.commit()

    def reviews(self, report: str | None = None) -> list[dict]:
        if report:
            return [dict(r) for r in self.db.execute("SELECT * FROM reviews WHERE report=? ORDER BY id", (report,))]
        return [dict(r) for r in self.db.execute("SELECT * FROM reviews ORDER BY id")]

    def dispositions(self) -> dict:
        """The newest decision per (provider or lab, check, list row). Used so nobody reviews the same row twice."""
        out = {}
        for r in self.reviews():
            if r["fingerprint"]:
                out[(r["entity_key"], r["check_name"], r["fingerprint"])] = r
        return out

    def audit_rows(self, report: str | None = None):
        if report:
            return self.db.execute("SELECT * FROM audit WHERE report=? ORDER BY id", (report,)).fetchall()
        return self.db.execute("SELECT * FROM audit ORDER BY id").fetchall()
