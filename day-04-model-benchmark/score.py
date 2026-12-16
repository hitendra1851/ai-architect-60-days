"""Blind scoring: see both answers as A and B in random order, type a 1-5 score for each.

Run from the repo root:
    uv run python day-04-model-benchmark/score.py            # score what's not scored yet
    uv run python day-04-model-benchmark/score.py --fresh    # throw away scores.csv and start over

Scoring guide (use the reference answer shown above A and B):
    5 = correct and follows every instruction (format, length, labels)
    4 = correct, small format slip (extra text, code fences, cut-off after the answer)
    3 = partly correct or missing an important detail
    2 = mostly wrong, but something useful in it
    1 = wrong, or would be harmful if used

On Day 32 an LLM judge takes over this job.
"""

import csv
import json
import random
import sys
from pathlib import Path

DIR = Path("day-04-model-benchmark")
SCORES = DIR / "scores.csv"
FIELDS = ["id", "task", "cloud_score", "local_score", "scorer"]

results = json.load(open(DIR / "results.json", encoding="utf-8"))["results"]
expected = {p["id"]: p["expected"] for p in json.load(open(DIR / "prompts.json", encoding="utf-8"))}

if "--fresh" in sys.argv and SCORES.exists():
    SCORES.unlink()

done = set()
if SCORES.exists():
    with open(SCORES, encoding="utf-8") as f:
        done = {int(row["id"]) for row in csv.DictReader(f)}


def ask_score(label: str) -> int:
    while True:
        value = input(f"Score for {label} (1-5): ").strip()
        if value in {"1", "2", "3", "4", "5"}:
            return int(value)
        print("  Please type a number from 1 to 5.")


new_file = not SCORES.exists()
with open(SCORES, "a", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=FIELDS)
    if new_file:
        writer.writeheader()

    for r in results:
        if r["id"] in done:
            continue
        order = ["cloud", "local"]
        random.shuffle(order)  # you never see which model is A

        print("\n" + "=" * 70)
        print(f"#{r['id']}  task: {r['task']}")
        print(f"Reference: {expected[r['id']]}")
        print("-" * 30 + " A " + "-" * 30)
        print(r[order[0]]["text"])
        print("-" * 30 + " B " + "-" * 30)
        print(r[order[1]]["text"])
        print("-" * 63)

        a, b = ask_score("A"), ask_score("B")
        scores = {order[0]: a, order[1]: b}
        writer.writerow({"id": r["id"], "task": r["task"],
                         "cloud_score": scores["cloud"], "local_score": scores["local"],
                         "scorer": "human"})
        f.flush()  # safe to stop with Ctrl+C and continue later
        print(f"  saved. (A was {order[0]}, B was {order[1]})")

print(f"\nAll scores are in {SCORES}")
