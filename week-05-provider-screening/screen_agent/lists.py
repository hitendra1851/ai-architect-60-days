"""Saved copies of the public lists, kept in SQLite with their release details.

The real files carry no version inside them (OIG's file is always called UPDATED.csv),
so the release, the date it covers up to and the file's SHA-256 are recorded when the file is loaded.
Every row keeps its line number, so a finding can point at the exact line of the exact file.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from screen_agent.matching import business_matches, fingerprint, fold, name_matches, npi_valid, row_npi

LEIE_COLUMNS = ["LASTNAME", "FIRSTNAME", "MIDNAME", "BUSNAME", "GENERAL", "SPECIALTY", "UPIN", "NPI", "DOB",
                "ADDRESS", "CITY", "STATE", "ZIP", "EXCLTYPE", "EXCLDATE", "REINDATE", "WAIVERDATE", "WVRSTATE"]
# OIG's record layout PDF spells two of them differently; accept both
LEIE_ALIASES = {"ZIP CODE": "ZIP", "WAIVERSTATE": "WVRSTATE"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS lists (list_id TEXT PRIMARY KEY, name TEXT, publisher TEXT, source_url TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS releases (
    list_id TEXT, version TEXT, release_label TEXT, published TEXT, covers_through TEXT, file TEXT,
    sha256 TEXT, rows INTEGER, loaded_at TEXT, status TEXT, synthetic INTEGER,
    PRIMARY KEY (list_id, version));
CREATE TABLE IF NOT EXISTS leie (list_version TEXT, line INTEGER, row_json TEXT, lastname TEXT, busname TEXT,
    npi TEXT, fp TEXT, PRIMARY KEY (list_version, line));
CREATE INDEX IF NOT EXISTS leie_last ON leie (list_version, lastname);
CREATE INDEX IF NOT EXISTS leie_npi ON leie (list_version, npi);
CREATE TABLE IF NOT EXISTS deactivated (list_version TEXT, line INTEGER, npi TEXT, deactivation_date TEXT,
    PRIMARY KEY (list_version, line));
CREATE INDEX IF NOT EXISTS deact_npi ON deactivated (list_version, npi);
CREATE TABLE IF NOT EXISTS leie_supplements (list_version TEXT, kind TEXT, file TEXT, line INTEGER, row_json TEXT,
    fp TEXT, PRIMARY KEY (list_version, file, line));
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def connect(path: Path, read_only: bool = False) -> sqlite3.Connection:
    if read_only:   # the MCP server opens the lists read-only: a tool can't change a list
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, check_same_thread=False)
        db.executescript(SCHEMA)
    db.row_factory = sqlite3.Row
    return db


def read_leie_csv(path: Path) -> list[tuple[int, dict]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = [LEIE_ALIASES.get(h.strip().upper(), h.strip().upper()) for h in next(reader)]
        missing = set(LEIE_COLUMNS) - set(header)
        if missing:
            raise ValueError(f"{path.name}: not an LEIE file, missing columns {sorted(missing)}")
        return [(n, dict(zip(header, (v.strip() for v in values))))
                for n, values in enumerate(reader, start=2) if any(values)]


def read_deactivated_csv(path: Path) -> list[tuple[int, str, str]]:
    """NPI and deactivation date. Finds the columns by name, because CMS doesn't list them on the download page."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    def is_header(r):
        cells = [c.strip().upper() for c in r]
        return any(c == "NPI" or c.endswith(" NPI") for c in cells) and any("DEACTIVATION" in c for c in cells)
    start = next(i for i, r in enumerate(rows) if is_header(r))   # skip any title lines above the header
    header = [c.strip().upper() for c in rows[start]]
    npi_col = next(i for i, c in enumerate(header) if c == "NPI" or c.endswith(" NPI"))
    date_col = next(i for i, c in enumerate(header) if "DEACTIVATION" in c and "DATE" in c)
    return [(n, r[npi_col].strip(), r[date_col].strip())
            for n, r in enumerate(rows[start + 1:], start=start + 2) if len(r) > date_col and r[npi_col].strip()]


def load_release(db, list_meta: dict, release: dict, root: Path, status: str = "current") -> dict:
    path = root / release["file"]
    list_id, version = release["list_id"], release["version"]
    db.execute("INSERT OR REPLACE INTO lists VALUES (?,?,?,?,?)",
               (list_id, list_meta["name"], list_meta["publisher"], list_meta["source_url"], list_meta.get("notes")))
    key = f"{list_id}/{version}"
    if list_meta["format"] == "leie_csv":
        rows = read_leie_csv(path)
        db.execute("DELETE FROM leie WHERE list_version=?", (key,))
        db.executemany("INSERT INTO leie VALUES (?,?,?,?,?,?,?)",
                       [(key, n, json.dumps(r), fold(r["LASTNAME"]), r["BUSNAME"], row_npi(r), fingerprint(r))
                        for n, r in rows])
    else:
        rows = read_deactivated_csv(path)
        db.execute("DELETE FROM deactivated WHERE list_version=?", (key,))
        db.executemany("INSERT INTO deactivated VALUES (?,?,?,?)", [(key, n, npi, d) for n, npi, d in rows])
    if status == "current":
        db.execute("UPDATE releases SET status='superseded' WHERE list_id=? AND status='current'", (list_id,))
    db.execute("INSERT OR REPLACE INTO releases VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (list_id, version, release["release_label"], release.get("published"), release.get("covers_through"),
                path.name, _sha256(path), len(rows), _now(), status, int(release.get("synthetic", False))))
    db.commit()
    return {"list_id": list_id, "version": version, "rows": len(rows)}


def load_manifest(db, folder: Path) -> list[dict]:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    return [load_release(db, manifest["lists"][r["list_id"]], r, folder) for r in manifest["releases"]]


def open_lists(path: Path, baseline: Path, reset: bool = False) -> sqlite3.Connection:
    if reset and path.exists():
        path.unlink()
    fresh = not path.exists()
    db = connect(path)
    if fresh:
        load_manifest(db, baseline)
    return db


# ------------------------------------------------------------------ reads (used by the MCP server and the harness)
def current_releases(db) -> dict[str, dict]:
    rows = db.execute("SELECT r.*, l.name, l.publisher, l.source_url FROM releases r JOIN lists l USING (list_id) "
                      "WHERE r.status='current'").fetchall()
    out = {}
    for r in rows:
        d = dict(r)
        d["version_key"] = f"{d['list_id']}/{d['version']}"
        d["sha256"] = d["sha256"][:12]
        out[d["list_id"]] = d
    return out


def _release_info(rel: dict) -> dict:
    return {"list_id": rel["list_id"], "list_name": rel["name"], "version": rel["version"],
            "release_label": rel["release_label"], "covers_through": rel["covers_through"],
            "file_sha256": rel["sha256"]}


def _leie_hit(row, rel) -> dict:
    data = json.loads(row["row_json"])
    return {"row_id": f"{row['list_version']}/line{row['line']}", "line": row["line"], "fingerprint": row["fp"],
            "row": data}


def search_exclusions(db, npi=None, last_name=None, first_name=None, business_name=None) -> dict:
    """Rows of the current LEIE release that match an NPI, a person's name, or a business name."""
    rel = current_releases(db)["oig_leie"]
    key = rel["version_key"]
    found = {}
    if npi:
        for r in db.execute("SELECT * FROM leie WHERE list_version=? AND npi=?", (key, npi.strip())):
            found[r["line"]] = (_leie_hit(r, rel), "npi")
    if last_name:
        person = {"first": first_name or "", "last": last_name}
        for r in db.execute("SELECT * FROM leie WHERE list_version=? AND lastname=?", (key, fold(last_name))):
            row = json.loads(r["row_json"])
            if not first_name or name_matches(person, row):
                found.setdefault(r["line"], (_leie_hit(r, rel), "name"))
    if business_name:
        for r in db.execute("SELECT * FROM leie WHERE list_version=? AND busname<>''", (key,)):
            if business_matches(business_name, r["busname"]):
                found.setdefault(r["line"], (_leie_hit(r, rel), "business_name"))
    hits = []
    for line in sorted(found):
        hit, basis = found[line]
        hit["matched_on"] = basis
        hits.append(hit)
    return {"release": _release_info(rel), "searched": {"npi": npi, "last_name": last_name, "first_name": first_name,
                                                        "business_name": business_name}, "rows": hits}


def check_npi(db, npi: str) -> dict:
    """Is the NPI well formed, and is it on the current NPPES deactivation report?"""
    rel = current_releases(db)["nppes_deactivated"]
    out = {"release": _release_info(rel), "npi": npi, "check_digit_ok": npi_valid(npi), "deactivated": False,
           "rows": []}
    if out["check_digit_ok"]:
        for r in db.execute("SELECT * FROM deactivated WHERE list_version=? AND npi=?", (rel["version_key"], npi)):
            out["deactivated"] = True
            out["rows"].append({"row_id": f"{r['list_version']}/line{r['line']}", "line": r["line"],
                                "row": {"NPI": r["npi"], "NPPES Deactivation Date": r["deactivation_date"]}})
    return out


def update_from(db, folder: Path) -> list[dict]:
    """Load a new release (lists/incoming) and say what changed since the one it replaces."""
    before = current_releases(db)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    changes = []
    for rel in manifest["releases"]:
        old = before.get(rel["list_id"])
        load_release(db, manifest["lists"][rel["list_id"]], rel, folder)
        new_key = f"{rel['list_id']}/{rel['version']}"
        for sup in rel.get("supplements", []):
            for n, row in read_leie_csv(folder / sup["file"]):
                db.execute("INSERT OR REPLACE INTO leie_supplements VALUES (?,?,?,?,?,?)",
                           (new_key, sup["kind"], Path(sup["file"]).name, n, json.dumps(row), fingerprint(row)))
        db.commit()
        table, col = ("leie", "fp") if rel["list_id"] == "oig_leie" else ("deactivated", "npi")
        old_set = {r[0] for r in db.execute(f"SELECT {col} FROM {table} WHERE list_version=?", (old["version_key"],))} if old else set()
        new_set = {r[0] for r in db.execute(f"SELECT {col} FROM {table} WHERE list_version=?", (new_key,))}
        changes.append({"list_id": rel["list_id"], "from": old["version"] if old else None, "to": rel["version"],
                        "release_label": rel["release_label"], "added": len(new_set - old_set),
                        "removed": len(old_set - new_set), "supplements": rel.get("supplements", [])})
    return changes


def reinstatement(db, fp: str) -> dict | None:
    """If a row left the list because OIG reinstated the person, the monthly reinstatements file says when."""
    r = db.execute("SELECT * FROM leie_supplements WHERE kind='reinstatements' AND fp=? ORDER BY list_version DESC",
                   (fp,)).fetchone()
    if not r:
        return None
    row = json.loads(r["row_json"])
    return {"file": r["file"], "line": r["line"], "release": r["list_version"], "REINDATE": row.get("REINDATE")}
