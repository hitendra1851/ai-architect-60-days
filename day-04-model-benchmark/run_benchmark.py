"""Send all 20 prompts to the cloud model (Claude) and a local model (Ollama) and save the answers.

Run from the repo root:
    $env:PYTHONPATH = "."
    uv run python day-04-model-benchmark/run_benchmark.py
"""

import json
import time

import ollama

from shared.llm_client import MODEL, ask

LOCAL = "llama3.2:3b"
MAX_TOKENS = 400  # same output cap for both models, so neither can "win" by writing more

prompts = json.load(open("day-04-model-benchmark/prompts.json", encoding="utf-8"))

# Warm-up: the first local call loads the model from disk into RAM.
# We time it separately so it doesn't distort the per-prompt latency.
t0 = time.perf_counter()
ollama.chat(model=LOCAL, messages=[{"role": "user", "content": "hi"}], options={"num_predict": 5})
cold_start_ms = round((time.perf_counter() - t0) * 1000)
print(f"Local model cold start: {cold_start_ms} ms")

results = []
for p in prompts:
    # Cloud: ask() doesn't return latency, so we time the call here.
    t0 = time.perf_counter()
    cloud = ask(p["prompt"], max_tokens=MAX_TOKENS)
    cloud_ms = round((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    r = ollama.chat(
        model=LOCAL,
        messages=[{"role": "user", "content": p["prompt"]}],
        options={"num_predict": MAX_TOKENS},
    )
    local_ms = round((time.perf_counter() - t0) * 1000)

    results.append({
        "id": p["id"], "task": p["task"],
        "cloud": {"model": MODEL, "text": cloud.text, "ms": cloud_ms,
                  "in": cloud.input_tokens, "out": cloud.output_tokens},
        "local": {"model": LOCAL, "text": r.message.content, "ms": local_ms,
                  "in": r.prompt_eval_count, "out": r.eval_count},
    })
    print(f"#{p['id']:>2} {p['task']:<9} cloud {cloud_ms:>6} ms | local {local_ms:>6} ms")

json.dump(
    {"cold_start_ms": cold_start_ms, "results": results},
    open("day-04-model-benchmark/results.json", "w", encoding="utf-8"),
    indent=2, ensure_ascii=False,
)
print(f"\nSaved {len(results)} results to day-04-model-benchmark/results.json")
