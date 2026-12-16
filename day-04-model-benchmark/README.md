# Day 4: Cloud LLM vs local LLM benchmark

**Goal:** get my own evidence on when a small local model is good enough and when a frontier model is needed.

**Article:** [Cloud LLM vs Laptop LLM: An Honest Benchmark](article.md)

## Setup

| | Cloud | Local |
|---|---|---|
| Model | `claude-sonnet-5-5` | `llama3.2:3b` (3.2B, Q4_K_M, 2.0 GB) |
| Runs on | Anthropic API | Ollama on an i5-1135G7 laptop, 16 GB RAM, no GPU |
| Output cap | 400 tokens | 400 tokens (`num_predict`) |

## Files

| File | What it does |
|---|---|
| `prompts.json` | 20 prompts with fake healthcare data, 5 each of summarise / extract / classify / reason, each with a reference answer (`expected`) |
| `run_benchmark.py` | Sends every prompt to both models, times each call, saves `results.json` (plus the local cold-start time) |
| `results.json` | Raw answers, latency and token counts for both models |
| `score.py` | Blind scoring: shows answers as A/B in random order next to the reference answer, saves 1–5 scores to `scores.csv` |
| `scores.csv` | Scores per prompt (first pass: blind, by Claude Code against the reference answers) |
| `summary.py` | Quality, latency and cost per 1,000 calls, per model and task type |

## Run it

```powershell
ollama pull llama3.2:3b
$env:PYTHONPATH = "."
uv run python day-04-model-benchmark/run_benchmark.py   # ~5 min on a CPU laptop
uv run python day-04-model-benchmark/score.py --fresh   # score it yourself, blind
uv run python day-04-model-benchmark/summary.py
```

Changes from the original plan:
- `ask()` returns an `LLMResponse` object without latency, so the cloud call is timed in the script.
- Both models get the same 400-token output cap.
- A warm-up call measures the local cold start separately.
- `prompts.json` has an `expected` field, so scoring is against a written reference.

## Results

| Task | Cloud quality | Local quality | Cloud latency | Local latency | Cloud $/1k calls | Local $/1k calls (power) |
|---|---|---|---|---|---|---|
| summarise | 5.0 | 3.0 | 1.7 s | 10.0 s | $1.80 | $0.012 |
| extract | 4.2 | 3.8 | 1.7 s | 9.9 s | $1.90 | $0.012 |
| classify | 5.0 | 3.4 | 1.5 s | 1.1 s | $0.75 | $0.001 |
| reason | 4.6 | 1.6 | 3.0 s | 28.2 s | $3.68 | $0.033 |
| **ALL** | **4.7** | **3.0** | **1.9 s** | **12.3 s** | **$2.03** | **$0.014** |

- Usable answers (score 4–5): **cloud 19/20, local 7/20**
- Local cold start: 12.8 s
- Local speed: ~6.6 tokens/s
- Local cost is electricity only (28 W, $0.15/kWh); no hardware or ops
- Total API cost of the run: ~$0.04

## Key findings

- **Local held up** on clean extraction (#6 identical to cloud, #10 better: no code fence) and on easy labels. It was faster than the cloud on one-word answers (1.1 s vs 1.5 s).
- **Local fell over on reasoning (1.6/5):**
  - child's dose 1.2 mL instead of 6.2 mL
  - bill $1,960 instead of $640
  - business-day count never finished
  - filing deadline "late" when it was on time
- **Local failed the dangerous classification:**
  - stroke signs → "Urgent" instead of "emergency"
  - portal-session problem → "billing" (keyword trap)
- **Local missed the unit conversion:** 99.5 (°F) went into `temperature_c`.
- **Cloud surprises:**
  - One-word answers used ~276 output tokens. Hidden reasoning is billed as output.
  - 3 reasoning answers hit the 400-token cap; they still scored because the answer came first.
- **Both models** listed the *stopped* ibuprofen as a medication (#7).

## What I learned

- TODO: (write in your own words)
- TODO:
- TODO:
