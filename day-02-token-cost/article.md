---
title: "I Priced the Same Task on 3 Claude Models: a 40x Difference"
seo_title: "LLM Token Cost Explained: Same Task, 3 Models, 40x Price Gap"
meta_description: "A senior engineer measures LLM token costs: English vs Hindi vs Gujarati token counts, JSON and code, monthly cost for 10K requests/day, and the context window limit."
slug: llm-token-cost-same-task-3-models-40x
primary_keyword: LLM token cost
secondary_keywords:
  - what is a token in LLM
  - LLM pricing per million tokens
  - Claude API pricing
  - tokenizer comparison
  - token count Hindi Gujarati
  - count_tokens Claude
  - LLM cost estimation
  - context window limit
  - prompt is too long error
tags: [AI Architecture, LLM, Claude API, Python, Cost Optimization, GenAI]
series: "AI Architect in 60 Days"
day: 2
reading_time: "10 min"
---

# I Priced the Same Task on 3 Claude Models: a 40x Difference

*Day 2 of **AI Architect in 60 Days**, a hands-on series where an engineer with 15+ years of building production systems learns AI architecture in public, one measured experiment a day.*

> **TL;DR**
> - The same workload (10,000 requests a day, 1,500 tokens in, 300 out) costs **$90 a month on Claude Haiku 5.5 and $3,600 on Claude Opus 5.5**. That's a **40x** gap, decided by one line of config.
> - **Tokens, not words or characters, are what you pay for.** The same sentence used **16 tokens in English and 51 in Gujarati** on Claude: **3.2x** the cost for the same meaning.
> - **Tokenizers differ by provider.** OpenAI's tokenizer needed only 18 tokens for that Gujarati sentence. Price per million tokens isn't comparable until you count your own text.
> - **Output tokens are expensive.** On Sonnet 5.5, output was 17% of the tokens but **50% of the bill**.
> - **Too-long prompts fail hard:** `400 prompt is too long: 2000057 tokens > 1000000 maximum`. Count before you send; it's free.

---

## Table of contents

1. [A feature that costs less than a cent](#a-feature-that-costs-less-than-a-cent)
2. [What is a token? English vs Gujarati](#what-is-a-token-english-vs-gujarati)
3. [Token counts measured: languages, JSON and code](#token-counts-measured-languages-json-and-code)
4. [The cost table: 10,000 requests a day on 3 models](#the-cost-table-10000-requests-a-day-on-3-models)
5. [Hitting the context window on purpose](#hitting-the-context-window-on-purpose)
6. [The architect's view: estimate before you build](#the-architects-view-estimate-before-you-build)
7. [Production checklist](#production-checklist)
8. [FAQ](#faq)

---

## A feature that costs less than a cent

Picture a typical first AI feature: summarize an incoming referral note for the care team. The prompt is instructions plus the note, about 1,500 tokens. The summary is about 300 tokens. You prototype it on a capable model, and the per-call cost is **$0.006**. Six-tenths of a cent. Nobody in the design review blinks.

Then it ships. The clinic network sends **10,000 notes a day**:

```
$0.006 × 10,000 requests × 30 days = $1,800 a month
```

Run it on the most capable model and it's **$3,600 a month**. Run it on the smallest and it's **$90**. Same feature, same traffic, same code, except one string: the model name.

After fifteen years of building production systems, I've learned to distrust any cost that's quoted per unit without a volume next to it. Cloud egress, per-API-call pricing and log ingestion all look free per unit and become line items at scale. LLMs are the same story, with a twist: the unit is a **token**, and how many tokens your text becomes depends on the language, the format and the provider.

Every number below comes from code I ran on 2026-12-10. The scripts are linked at the end.

---

## What is a token? English vs Gujarati

A **token** is the unit an LLM reads, writes and bills. It isn't a word and it isn't a character. It's a chunk of text from the model's fixed vocabulary, produced by a **tokenizer**.

Tokenizers learn their vocabulary from training text, which is mostly English. Common English words become single tokens: `patient`, `referred` and `care` are cheap. Text in other scripts gets broken into smaller pieces, sometimes a fraction of a character each.

I took one sentence and wrote it three ways:

| Language | Sentence |
|---|---|
| English | The patient was referred for wound care on 3 December. |
| Hindi | मरीज़ को 3 दिसंबर को घाव की देखभाल के लिए भेजा गया था। |
| Gujarati | દર્દીને 3 ડિસેમ્બરે ઘાની સારવાર માટે મોકલવામાં આવ્યો હતો. |

All three are about 55 characters and mean the same thing. On Claude, the English version is **16 tokens**; the Gujarati version is **51**. A Gujarati-speaking user pays **3.2x** more for the same request and waits longer for each reply, because the model generates output one token at a time.

If you build for India, or any market whose language isn't English, this isn't trivia. It's a budget line.

---

## Token counts measured: languages, JSON and code

I counted five texts with two tokenizers:

- **Claude:** `client.messages.count_tokens(...)`, the API's own counter. It's free and doesn't generate anything.
- **OpenAI:** `tiktoken` with the `o200k_base` encoding, which runs locally.

```python
import tiktoken
from shared.llm_client import client, MODEL

enc = tiktoken.get_encoding("o200k_base")

for name, t in texts.items():
    claude = client.messages.count_tokens(
        model=MODEL, messages=[{"role": "user", "content": t}]).input_tokens
    print(f"{name:9} chars={len(t):3}  claude={claude:3}  openai={len(enc.encode(t)):3}")
```

### The first table looked wrong

| Text | Chars | Claude (raw) | OpenAI |
|---|---:|---:|---:|
| English | 54 | 24 | 12 |
| Hindi | 54 | 46 | 21 |
| Gujarati | 57 | 59 | 18 |
| JSON | 67 | 36 | 24 |
| Code | 60 | 30 | 16 |

Claude at exactly 2x OpenAI for plain English? That smelled like a measurement problem, not a tokenizer difference.

It was. `count_tokens` counts the **whole message**, including the wrapper that marks it as a user turn. `tiktoken` counts only the raw text. To measure the wrapper, I counted a message containing a single character:

```text
'x' alone = 9 tokens  ->  message overhead ~ 8
```

**Every Claude message carries about 8 tokens of overhead.** On a 16-token sentence that's a third of the count. On a real 1,500-token prompt it's 0.5% and doesn't matter. If you reproduce this experiment with short texts, subtract it, or your comparison will be off by 2x the way mine was at first.

### The fair comparison

| Text | Claude (text only) | OpenAI | Claude ÷ OpenAI |
|---|---:|---:|---:|
| English | 16 | 12 | 1.3x |
| Hindi | 38 | 21 | 1.8x |
| Gujarati | **51** | **18** | **2.8x** |
| JSON | 28 | 24 | 1.2x |
| Code | 22 | 16 | 1.4x |

What the numbers say:

1. **English, JSON and code are close across tokenizers** (1.2–1.4x). For an English-only product, tokenizer differences are a minor factor.
2. **Indic scripts are where tokenizers diverge.** Gujarati is 3.2x English on Claude and 1.5x on OpenAI's tokenizer. For a Gujarati-first product, the tokenizer can matter more than the listed price.
3. **JSON is denser in tokens than it looks.** Quotes, braces and `snake_case` keys split into small pieces. Verbose field names in prompts and structured outputs are paid for on every call.

**The lesson:** "$X per million tokens" is only half a price. The other half is how many tokens *your* text becomes on *that* provider. Count your real traffic before comparing.

---

## The cost table: 10,000 requests a day on 3 models

The math is one function:

```python
PRICES = {  # USD per 1M tokens, checked 2026-12-10 at claude.com/pricing
    "claude-haiku-5-5":  {"input": 0.10, "output": 0.50},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00},
    "claude-opus-5-5":   {"input": 4.00, "output": 20.00},
}

def cost_per_request(model, in_tokens, out_tokens):
    p = PRICES[model]
    return (in_tokens * p["input"] + out_tokens * p["output"]) / 1_000_000

def monthly_cost(model, requests_per_day, in_tokens, out_tokens, days=30):
    return cost_per_request(model, in_tokens, out_tokens) * requests_per_day * days
```

**Scenario:** 10,000 requests a day, 1,500 input tokens, 300 output tokens, 30 days (300,000 requests).

| Model | Input $/1M | Output $/1M | Per request | Per month |
|---|---:|---:|---:|---:|
| Claude Haiku 5.5 | $0.10 | $0.50 | $0.00030 | **$90** |
| Claude Sonnet 5.5 | $2.00 | $10.00 | $0.00600 | **$1,800** |
| Claude Opus 5.5 | $4.00 | $20.00 | $0.01200 | **$3,600** |

**Gap: 40x, or $3,510 a month**, for identical traffic. That's $42,000 a year riding on one config value.

*Prices are standard API rates as listed on 2026-12-10; the Haiku 5.5 rate applies to prompts up to 100K tokens. Prices change, so check the pricing page before you reuse these numbers.*

### Output tokens punch above their weight

Look at Sonnet 5.5's per-request cost:

- Input: 1,500 × $2 / 1M = **$0.003**
- Output: 300 × $10 / 1M = **$0.003**

Output is **17% of the tokens and 50% of the bill**, because output costs 5x more per token than input. Generating a token is far more work than reading one.

One caveat for reasoning models: on models that think before answering, thinking tokens are billed as output. Treat "300 output tokens" as an assumption to verify against `usage.output_tokens` in real traffic, not a constant.

### What if the users write in Gujarati?

Here's an illustration, extrapolated from a single sentence, so treat it as an order of magnitude rather than a forecast. If the same feature served Gujarati text at the 3.2x ratio I measured, 1,500 in and 300 out would become about 4,800 in and 960 out:

| Model | English | Gujarati (est.) |
|---|---:|---:|
| Haiku 5.5 | $90 | ~$288 |
| Sonnet 5.5 | $1,800 | ~$5,760 |
| Opus 5.5 | $3,600 | ~$11,520 |

Same feature, same model and same request count, at 3.2x the bill. Language is a cost dimension most estimates leave out.

---

## Hitting the context window on purpose

Every model has a **context window**: the most tokens it can read in one request, counting system prompt, conversation and tools together. Claude Sonnet 5.5's is 1,000,000 tokens. I didn't hard-code that; I asked the API:

```python
info = client.models.retrieve(MODEL)
limit = info.max_input_tokens   # 1,000,000
```

Then I built a prompt that was too long on purpose, by repeating the English sentence, and sent it with three guards: count first (free), stop if somehow under the limit, and set `max_tokens=10` so a mistake couldn't get expensive.

```text
claude-sonnet-5-5 context window: 1,000,000 tokens
Prompt size: 6,875,000 characters
count_tokens says: 2,000,008 tokens (2.0x the limit)

400 BadRequestError:
400 prompt is too long: 2000057 tokens > 1000000 maximum (type: invalid_request_error)
```

Three things I didn't expect:

1. **I missed my own target.** I aimed for 1.5x the limit using ~12 tokens per sentence, which was the *OpenAI* count. Claude uses 16 per sentence, so I landed at 2.0x. That's my Step 1 data proving its own point: **never estimate one provider's tokens with another provider's tokenizer.**
2. **The count and the request differed slightly:** 2,000,008 from `count_tokens` vs 2,000,057 in the error. The count is documented as an estimate. Irrelevant at 2M tokens, important if you plan to fill a window to 999,990. Leave headroom, including room for the output.
3. **The failure is clean and cheap.** The request was rejected before processing, so nothing was generated or billed. That's good news, but it's a **hard failure**, not a degraded answer. Your app needs a plan for it.

In production, catch errors by type, most specific first, and never parse the message string:

```python
try:
    client.messages.create(model=MODEL, max_tokens=1024, messages=messages)
except anthropic.BadRequestError:     # 400: e.g. prompt too long -> trim, summarize, chunk
    ...
except anthropic.RateLimitError:      # 429: too many tokens per minute -> back off, retry
    ...
except anthropic.APIStatusError:      # anything else, e.g. 413 request too large
    ...
```

Long before 1M tokens you'll hit the softer limits: every token adds cost and time to first token. Remember Day 1: chat apps resend the whole history every turn, so a long conversation walks toward this wall one message at a time.

---

## The architect's view: estimate before you build

Four habits I'm adopting from today:

### 1. Estimate cost before you build
The formula fits on a sticky note: **tokens in × input price + tokens out × output price, × requests per day × 30.** Put it in the design doc next to the latency budget. Use `count_tokens` on *real* sample inputs in the *real* languages your users write. A 3.2x language multiplier is easy to miss in an English-only prototype.

### 2. Keep prompts short
Input is paid on every call. A 200-token block of boilerplate instructions at 10,000 requests a day is 60 million tokens a month. Trim instructions, shorten JSON keys, drop examples that don't change behavior, and use prompt caching for the stable prefix (coming in a later day).

### 3. Cap output length
Output costs 5x input per token and was half my Sonnet bill. Set `max_tokens` deliberately, ask for the format you need ("3 bullet points", "JSON with these fields"), and don't ask for explanations you'll throw away.

### 4. Pick the model per task, not per company
A 40x price range means "which model do we use?" is the wrong question. Ask it **per task**. Classification, extraction and routing often work fine on a small model; hard reasoning may justify the large one. Measure quality on your own examples, and judge **cost per completed task**, not per request. A cheap model that needs retries isn't cheap.

---

## Production checklist

- [ ] **Cost estimate in the design doc:** tokens in/out, requests per day, monthly cost per candidate model.
- [ ] **Count tokens on real samples,** in every language you serve, with the provider you'll use.
- [ ] **Log `usage` on every call** and compare it to the estimate after launch.
- [ ] **Set `max_tokens`** on every request, sized to the output you actually need.
- [ ] **Guard the context window:** count before sending large inputs, leave headroom, and handle `400 prompt is too long` with trimming or chunking.
- [ ] **Handle errors by type:** 400, 429 and 413 each need a different fix.
- [ ] **Record the pricing date** next to any cost number. Prices change.
- [ ] **Re-evaluate model choice per task** whenever a new model or price lands.

---

## FAQ

### What is a token in an LLM?
A token is the unit of text a language model reads and generates, a chunk from the model's vocabulary. Common English words are often one token; rare words and non-Latin scripts split into several. You're billed per token for both input and output.

### Why does the same text have different token counts on different models?
Each provider trains its own tokenizer with its own vocabulary. In my test, the same Gujarati sentence was 51 tokens on Claude and 18 on OpenAI's `o200k_base`. Always count with the tokenizer of the model you'll actually use.

### Why do Hindi and Gujarati use more tokens than English?
Tokenizer vocabularies are learned mostly from English-heavy data, so English gets large, efficient tokens and other scripts get split into smaller pieces. I measured Gujarati at 3.2x English on Claude for the same meaning.

### How do I count tokens for the Claude API?
Use `client.messages.count_tokens(model=..., messages=[...])`. It's free, returns `input_tokens`, and includes a few tokens of message overhead (about 8 in my test), so very short texts look slightly higher than their raw text.

### How do I estimate monthly LLM API cost?
Cost per request = (input tokens × input price + output tokens × output price) / 1,000,000. Multiply by requests per day and days per month. For 10,000 requests a day at 1,500 in and 300 out, I got $90 (Haiku 5.5), $1,800 (Sonnet 5.5) and $3,600 (Opus 5.5) a month.

### What happens when a prompt exceeds the context window?
The API rejects it with a 400 error, for example `prompt is too long: 2000057 tokens > 1000000 maximum`. It isn't processed or billed. Your app should catch it and trim, summarize or chunk the input.

---

## Key takeaways

1. **Price per call is meaningless without volume.** $0.006 becomes $1,800 a month at 10K requests a day.
2. **Model choice is the biggest lever:** 40x between the smallest and largest model for the same workload.
3. **Language is a cost dimension.** Gujarati used 3.2x the tokens of English on Claude.
4. **Output tokens are the expensive ones.** Cap them.
5. **Count before you send.** It's free, and context limits are a hard wall.

---

**Code for this article:** [`day-02-token-cost/`](.) in the [AI Architect in 60 Days](https://github.com/hitendra1851/ai-architect-60-days) repo.
**Cost of today's experiments:** about **$0.00**. `count_tokens` is free, the cost math runs locally, and the rejected 2M-token request wasn't billed.

*If you're an experienced engineer moving into AI architecture, follow along. Every day is one concept, one experiment and real numbers.*
