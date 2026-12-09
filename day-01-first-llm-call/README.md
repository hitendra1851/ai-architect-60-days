# Day 1 — What really happens when you call an LLM

**Goal:** see that an LLM API is a stateless request, measure how long it takes, and see how temperature changes the output.

| File | What it shows |
|------|---------------|
| [`main.py`](main.py) | Streams a reply and measures time to first token (TTFT) vs total time |
| [`memory_demo.py`](memory_demo.py) | The API is stateless: no history → no memory; resend history → it remembers |
| [`temperature_demo.py`](temperature_demo.py) | Same creative prompt, 3× at temperature 0 and 3× at 1 → [`results.md`](results.md) |
| [`article.md`](article.md) | Write-up: "What Actually Happens When You Call an LLM API" |

## Run

From the repo root, so `shared` imports work:

```powershell
# PowerShell
$env:PYTHONPATH="."
uv run python day-01-first-llm-call/main.py
uv run python day-01-first-llm-call/memory_demo.py
uv run python day-01-first-llm-call/temperature_demo.py   # needs: ollama pull llama3.2:3b
```

```bash
# bash
PYTHONPATH=. uv run python day-01-first-llm-call/main.py
```

## Measurements — `main.py`, 5 runs

Model `claude-sonnet-5-5`, prompt *"Explain what a prior authorization is in 3 sentences."*, `max_tokens=300`, measured 2026-12-09 from Windows over home broadband.

| Run | TTFT (ms) | Total (ms) | Output tokens |
|----:|----------:|-----------:|--------------:|
| 1 | 930 | 1936 | 134 |
| 2 | 963 | 1951 | 135 |
| 3 | 823 | 1754 | 130 |
| 4 | 805 | 1535 | 107 |
| 5 | 868 | 1741 | 131 |
| **Median** | **868** | **1754** | **131** |
| **Mean** | **878** | **1783** | **127** |

**What it says:** TTFT was about half of total time (median 868 ms of 1754 ms). For that first ~0.9 s the user sees nothing; the full answer then streams in roughly another second. These runs were steady (805–963 ms TTFT), but an earlier session the same day measured 1.1–2.4 s with identical code, so latency depends heavily on when you measure. Input was 27 tokens every run, while output varied from 107 to 135 tokens and the wording changed each time.

## Gotcha: `temperature` is gone on current Claude models

The plan called for a temperature demo against Claude. That no longer works:

- `anthropic` SDK 2.x removed the `temperature` argument (`TypeError: unexpected keyword argument`).
- Sending it raw returns `400 temperature: Extra inputs are not permitted` on `claude-sonnet-5-5`, `claude-sonnet-4-6` and `claude-haiku-4-5`. The current API version rejects sampling parameters (`temperature`, `top_p`, `top_k`) on every model.

Randomness is no longer a knob on Claude, so consistency vs. variety is steered through the prompt. Local models still expose temperature, so the demo runs on `llama3.2:3b` through Ollama → [`results.md`](results.md).

## Cost

About **$0.01** for the day: 7 Claude calls of roughly 30 input and 130 output tokens at Sonnet 5.5's $2 / $10 per million tokens. The temperature demo is local and free.
