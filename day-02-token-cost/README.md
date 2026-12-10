# Day 2: Tokens and cost

How many tokens does the same sentence use in different languages and formats, what does a realistic workload cost per month, and what happens when a prompt is too long?

Article: [I Priced the Same Task on 3 Claude Models: a 40x Difference](article.md)

## Scripts

| Script | What it does | API cost |
|---|---|---|
| [`token_compare.py`](token_compare.py) | Counts tokens for 5 texts with Claude (`count_tokens`) and OpenAI's `o200k_base` (tiktoken), then measures Claude's message overhead | Free (`count_tokens` doesn't generate) |
| [`cost_calculator.py`](cost_calculator.py) | `PRICES` dict + `monthly_cost()` for a 10K-requests/day scenario | None (local math) |
| [`context_limit.py`](context_limit.py) | Sends a prompt that is 2x the context window on purpose and captures the error | Free (rejected requests aren't billed) |

Run from the repo root:

```powershell
$env:PYTHONPATH = "."
uv run python day-02-token-cost/token_compare.py
uv run python day-02-token-cost/cost_calculator.py
uv run python day-02-token-cost/context_limit.py
```

## 1. Token counts

Measured on 2026-12-10. Same meaning in English, Hindi and Gujarati, plus JSON and code.

**Raw counts:**

| Text | Chars | Claude (raw) | OpenAI o200k |
|---|---:|---:|---:|
| English | 54 | 24 | 12 |
| Hindi | 54 | 46 | 21 |
| Gujarati | 57 | 59 | 18 |
| JSON | 67 | 36 | 24 |
| Code | 60 | 30 | 16 |

**Message overhead:** a message containing only `"x"` counts as 9 tokens, so every Claude message carries about **8 tokens of wrapper**. `count_tokens` counts the whole message; `tiktoken` counts only the raw text. Subtracting the overhead gives a fair comparison:

| Text | Claude (text only) | OpenAI o200k | Claude ÷ OpenAI |
|---|---:|---:|---:|
| English | 16 | 12 | 1.3x |
| Hindi | 38 | 21 | 1.8x |
| Gujarati | 51 | 18 | 2.8x |
| JSON | 28 | 24 | 1.2x |
| Code | 22 | 16 | 1.4x |

**Gujarati ÷ English:** 3.2x on Claude (51 vs 16), 1.5x on OpenAI's tokenizer (18 vs 12).

## 2. Monthly cost

Scenario: **10,000 requests/day, 1,500 input tokens, 300 output tokens, 30 days** (300,000 requests).
Prices checked on **2026-12-10** from https://claude.com/pricing (standard API rates; prices change, so re-check before reuse).

| Model | Input $/1M | Output $/1M | Per request | Per month |
|---|---:|---:|---:|---:|
| Claude Haiku 5.5 | 0.10 | 0.50 | $0.00030 | **$90** |
| Claude Sonnet 5.5 | 2.00 | 10.00 | $0.00600 | **$1,800** |
| Claude Opus 5.5 | 4.00 | 20.00 | $0.01200 | **$3,600** |

**Gap: 40x** ($3,510/month) between the cheapest and most expensive model for the same traffic.

On Sonnet 5.5, input and output each cost $0.003 per request: output is only 300 of the 1,800 tokens but **half the bill**.

## 3. Context limit

`claude-sonnet-5-5` reports `max_input_tokens = 1,000,000` via `client.models.retrieve()`. The script builds a 6,875,000-character prompt:

```text
count_tokens says: 2,000,008 tokens (2.0x the limit)

400 BadRequestError:
400 prompt is too long: 2000057 tokens > 1000000 maximum (type: invalid_request_error)
```

- The request is rejected **before** processing, so it isn't billed.
- I aimed for 1.5x using ~12 tokens per sentence (the OpenAI count). Claude uses 16 per sentence, so it landed at 2.0x.
- `count_tokens` (2,000,008) and the real request (2,000,057) differ slightly: the count is an estimate. Leave headroom.

## Key findings

- Same meaning, very different token counts: Gujarati costs **3.2x** English on Claude.
- Tokenizers differ by provider, so price per million tokens is not comparable across providers without counting your own text.
- Model choice is the biggest cost lever: **40x** between Haiku 5.5 and Opus 5.5 for the same workload.
- Output tokens are expensive: 17% of the tokens, 50% of the Sonnet bill.
- Count before you send: `count_tokens` is free, and a too-long prompt fails with a hard 400.

## What I learned (in my own words)

- TODO
- TODO
- TODO
