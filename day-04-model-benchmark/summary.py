"""Quality, latency and cost per 1,000 calls, per model and per task type.

Run from the repo root:
    uv run python day-04-model-benchmark/summary.py
"""

import csv
import json
from collections import defaultdict
from statistics import mean

DIR = "day-04-model-benchmark"

# Cloud price from the Day 2 table (USD per 1M tokens), claude-sonnet-5-5.
# Thinking tokens are already inside output_tokens, so they are billed here too.
CLOUD_IN, CLOUD_OUT = 2.00, 10.00

# Local "cost" = electricity only. Assumptions (change for your machine and tariff):
# a laptop CPU under full load draws about 28 W extra; electricity costs $0.15/kWh.
# Hardware, your time and ops are NOT in this number. See the article.
LOCAL_WATTS, PRICE_PER_KWH = 28, 0.15

data = json.load(open(f"{DIR}/results.json", encoding="utf-8"))
results = {r["id"]: r for r in data["results"]}
with open(f"{DIR}/scores.csv", encoding="utf-8") as f:
    scores = {int(row["id"]): row for row in csv.DictReader(f)}


def cloud_cost(r):
    return (r["cloud"]["in"] * CLOUD_IN + r["cloud"]["out"] * CLOUD_OUT) / 1_000_000


def local_cost(r):
    hours = r["local"]["ms"] / 3_600_000
    return hours * LOCAL_WATTS / 1000 * PRICE_PER_KWH


rows = defaultdict(lambda: defaultdict(list))
for i, r in results.items():
    if i not in scores:
        continue
    for task in (r["task"], "ALL"):
        row = rows[task]
        row["cq"].append(int(scores[i]["cloud_score"]))
        row["lq"].append(int(scores[i]["local_score"]))
        row["cms"].append(r["cloud"]["ms"])
        row["lms"].append(r["local"]["ms"])
        row["cc"].append(cloud_cost(r))
        row["lc"].append(local_cost(r))
        row["ltps"].append(r["local"]["out"] / (r["local"]["ms"] / 1000))

print(f"Scored prompts: {len(scores)} of {len(results)}   "
      f"(local cold start: {data['cold_start_ms'] / 1000:.1f} s, not included below)\n")
print("| Task | Cloud quality | Local quality | Cloud latency | Local latency "
      "| Cloud $/1k calls | Local $/1k calls (power) |")
print("|---|---|---|---|---|---|---|")
for task in ["summarise", "extract", "classify", "reason", "ALL"]:
    row = rows[task]
    if not row:
        continue
    name = f"**{task}**" if task == "ALL" else task
    print(f"| {name} | {mean(row['cq']):.1f} | {mean(row['lq']):.1f} "
          f"| {mean(row['cms']) / 1000:.1f} s | {mean(row['lms']) / 1000:.1f} s "
          f"| ${mean(row['cc']) * 1000:.2f} | ${mean(row['lc']) * 1000:.3f} |")

ok_cloud = sum(int(s["cloud_score"]) >= 4 for s in scores.values())
ok_local = sum(int(s["local_score"]) >= 4 for s in scores.values())
print(f"\nUsable answers (score 4 or 5): cloud {ok_cloud}/{len(scores)}, local {ok_local}/{len(scores)}")
print(f"Local generation speed: {mean(rows['ALL']['ltps']):.1f} tokens/s on average")
