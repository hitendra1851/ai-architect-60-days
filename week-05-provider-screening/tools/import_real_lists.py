"""Load the real lists you downloaded into a separate lists database (never the synthetic one).

    python tools/import_real_lists.py --leie data/UPDATED.csv --leie-release "11-2026" --leie-covers-through 2026-11-30
                                      --nppes data/NPPES_Deactivated_NPI_Report_121426_V2.xlsx --nppes-release 2026-12-14
    python -m screen_agent --lists-db data/lists-real.db --results results-real run --fresh

The real LEIE names real people. Keep the files and the results in data/ and results-real/ (git ignores both),
and never copy rows from them into notes, slides or posts.
The NPPES report comes as an .xlsx inside the zip; reading it needs:  pip install openpyxl
"""
from __future__ import annotations

import argparse
import csv
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from screen_agent import lists as L  # noqa: E402
from tools.make_data import LISTS  # noqa: E402


def xlsx_to_csv(path: Path) -> Path:
    from openpyxl import load_workbook
    ws = load_workbook(path, read_only=True).active
    out = Path(tempfile.mkdtemp()) / (path.stem + ".csv")
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        for row in ws.iter_rows(values_only=True):
            w.writerow(["" if v is None else (v.strftime("%m/%d/%Y") if hasattr(v, "strftime") else v) for v in row])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/lists-real.db")
    ap.add_argument("--leie", required=True, help="UPDATED.csv from oig.hhs.gov")
    ap.add_argument("--leie-release", required=True, help='the label on OIG\'s page, e.g. "11-2026"')
    ap.add_argument("--leie-covers-through", required=True, help="the last day the release covers, e.g. 2026-11-30")
    ap.add_argument("--nppes", required=True, help="the NPPES Deactivated NPI Report (.xlsx or .csv)")
    ap.add_argument("--nppes-release", required=True, help="the date in the file name, e.g. 2026-12-14")
    a = ap.parse_args()
    db = L.connect(Path(a.db))
    leie, nppes = Path(a.leie).resolve(), Path(a.nppes).resolve()
    if nppes.suffix.lower() == ".xlsx":
        nppes = xlsx_to_csv(nppes)
    for meta, rel in (
            (LISTS["oig_leie"], {"list_id": "oig_leie", "version": a.leie_release,
                                 "release_label": f"{a.leie_release} Updated LEIE Database",
                                 "covers_through": a.leie_covers_through, "file": str(leie)}),
            (LISTS["nppes_deactivated"], {"list_id": "nppes_deactivated", "version": a.nppes_release,
                                          "release_label": f"NPPES Deactivated NPI Report {a.nppes_release}",
                                          "covers_through": a.nppes_release, "file": str(nppes)})):
        meta = dict(meta, notes="REAL data: contains real people's names. Keep it private.")
        print(L.load_release(db, meta, rel, Path("/")))


if __name__ == "__main__":
    main()
