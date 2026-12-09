---
title: "What Actually Happens When You Call an LLM API"
seo_title: "How LLM APIs Work: Stateless Calls, Streaming & TTFT"
meta_description: "A senior engineer measures how LLM APIs really work: stateless calls, streaming, time to first token (TTFT), temperature, and the hidden cost of chat history."
slug: what-happens-when-you-call-an-llm-api
primary_keyword: LLM API
secondary_keywords:
  - how LLM APIs work
  - stateless LLM API
  - time to first token
  - TTFT latency
  - LLM streaming
  - LLM temperature
  - system prompt vs user message
  - LLM conversation history cost
  - Claude API Python
tags: [AI Architecture, LLM, Claude API, Python, Latency, GenAI]
series: "AI Architect in 60 Days"
day: 1
reading_time: "11 min"
---

# What Actually Happens When You Call an LLM API

*Day 1 of **AI Architect in 60 Days**, a hands-on series where an engineer with 15+ years of building production systems learns AI architecture in public, one measured experiment a day.*

> **TL;DR**
> - An **LLM API is a stateless HTTP request.** The model remembers nothing between calls. "Memory" is your app resending the conversation.
> - **Streaming** splits latency into **time to first token (TTFT)** and total time. In my tests, TTFT was **about half of the total wait** (median 0.87 s of 1.75 s).
> - **Users feel TTFT, not total time.** Optimize for when the first word appears.
> - **Temperature** controls randomness, but **current Claude models no longer accept it.** The API returns a 400, so I ran the demo on a local model instead.
> - **Conversation history is a cost multiplier.** A 50-turn chat bills ~25× the tokens actually in the conversation. Trim, summarize or cache.

---

## Table of contents

1. [The day an LLM forgot my name](#the-day-an-llm-forgot-my-name)
2. [What happens when you call an LLM API, step by step](#what-happens-when-you-call-an-llm-api-step-by-step)
3. [Anatomy of an LLM API request: system vs user messages](#anatomy-of-an-llm-api-request-system-vs-user-messages)
4. [Why LLM APIs are stateless (and why chat apps resend everything)](#why-llm-apis-are-stateless-and-why-chat-apps-resend-everything)
5. [Streaming and time to first token (TTFT): measured](#streaming-and-time-to-first-token-ttft-measured)
6. [LLM temperature: 0 vs 1, side by side](#llm-temperature-0-vs-1-side-by-side)
7. [The architect's view: conversation history is a cost multiplier](#the-architects-view-conversation-history-is-a-cost-multiplier)
8. [Production checklist](#production-checklist)
9. [FAQ](#faq)

---

## The day an LLM forgot my name

I've spent more than fifteen years building backend systems: APIs, integrations, data pipelines, the plumbing nobody notices until it breaks. So when I sat down to make my first raw LLM API call, I assumed I already understood the shape of it. Request in, response out. How different could it be?

Then this happened:

> **Me:** My name is Hiten.
> **Claude:** Nice to meet you, Hiten! How can I help you today?
>
> **Me:** What is my name?
> **Claude:** I don't know your name. You haven't told me in this conversation…

Two seconds earlier I'd told it my name. Now it had no idea who I was.

Nothing was broken. That reply is the most important lesson about building on large language models, and engineers with a web background should recognize it immediately. **The LLM API is stateless, exactly like HTTP.** Every chatbot that "remembers" you is doing the same thing we've done with web sessions for decades: storing state somewhere else and sending it back with every request.

This article covers what actually happens on the wire when you call an LLM API. Every number in it comes from code I ran today, and the code is linked at the end.

---

## What happens when you call an LLM API, step by step

Strip away the chat UI and an LLM call is a plain HTTPS POST with a JSON body. Here's the full lifecycle:

```mermaid
sequenceDiagram
    participant App as Your app
    participant API as LLM API
    participant M as Model
    App->>API: POST /v1/messages<br/>model, max_tokens, system, messages[]
    Note over API: auth, rate limits, queue for capacity
    API->>M: tokenize the entire prompt
    Note over M: prefill: process every input token<br/>(+ any reasoning on thinking models)
    M-->>API: token 1
    API-->>App: first stream event ← time to first token
    loop decode, one token at a time
        M-->>API: token 2 … N
        API-->>App: stream events
    end
    API-->>App: final message + usage (input/output tokens)
    Note over App,API: connection closes and nothing is retained
```

There are four phases, and each one matters for architecture:

1. **Request.** Your app sends the *entire* context: instructions, conversation and question. It then waits on network, authentication and queueing for GPU capacity, and that wait is variable.
2. **Prefill.** The model reads all input tokens before it can write the first output token. For my 27-token prompt this takes milliseconds; for a 100,000-token document it becomes the dominant cost in time to first token. On models with built-in reasoning (Claude Sonnet 5.5 thinks adaptively by default), any thinking also happens here, before the first visible word.
3. **Decode.** The model generates output **one token at a time**, each based on everything before it. With streaming you receive tokens as they're produced.
4. **Done.** You get a `usage` block with exact input and output token counts, which is what you're billed on. Then the server keeps nothing.

If you've tuned database queries, the split is familiar: query planning, then result streaming. Prefill is planning; decode is the cursor.

---

## Anatomy of an LLM API request: system vs user messages

Here's a real request using the Claude API in Python:

```python
from anthropic import Anthropic

client = Anthropic()  # reads ANTHROPIC_API_KEY from the environment

response = client.messages.create(
    model="claude-sonnet-5-5",
    max_tokens=300,
    system="You are a concise healthcare operations explainer.",
    messages=[
        {"role": "user", "content": "What is a prior authorization?"},
    ],
)

print(response.content[0].text)
print(response.usage.input_tokens, response.usage.output_tokens)
```

| Field | What it does | Mental model |
|-------|--------------|--------------|
| `model` | Which model runs the request | Choosing the server class |
| `max_tokens` | Hard cap on output length | A timeout, but measured in tokens |
| `system` | Persona, rules and constraints for the whole conversation | Config file |
| `messages` | The conversation: alternating `user` / `assistant` turns, oldest first | The request payload |
| `usage` (response) | Input and output token counts | Your invoice line item |

### System prompt vs user message

This is where teams get burned. The **system prompt** is the operator's voice: it sets behavior that should hold regardless of what users type. The **user message** is untrusted input.

Treat them the way you'd treat server config vs request parameters. Business rules, tone, safety constraints and output format belong in `system`. Don't interpolate raw user input into your system prompt; it's the LLM equivalent of concatenating user input into a SQL string.

One caveat a SQL veteran should hear clearly: this separation is **not** the security boundary a parameterized query is. Text in a user message can still try to override your instructions (prompt injection). Keeping roles separate makes the model far more likely to follow the operator, but sensitive actions still need checks in your own code: authorization, validation and human approval where it matters.

---

## Why LLM APIs are stateless (and why chat apps resend everything)

Here's the memory experiment from my code ([`memory_demo.py`](memory_demo.py)), with real token counts:

| Call | What I sent | Input tokens | Model's reply |
|------|-------------|-------------:|---------------|
| 1 | "My name is Hiten." | 16 | "Nice to meet you, Hiten!" |
| 2 | "What is my name?" (new call, no history) | 13 | "I don't know your name." |
| 3 | Call 1 + its reply + "What is my name?" | **45** | "Your name is Hiten." |
| 4 | Everything above + call 3's reply + "What did I ask you first?" | **79** | "Your first message was a statement rather than a question: you told me your name is Hiten." |

The code behind call 3 is the whole trick:

```python
history = [
    {"role": "user", "content": "My name is Hiten."},
    {"role": "assistant", "content": first_reply},
    {"role": "user", "content": "What is my name?"},
]
client.messages.create(model=MODEL, max_tokens=200, messages=history)
```

The model didn't *remember* anything in call 3. It **re-read the whole transcript from scratch**, just as it does on every call. ChatGPT, Claude.ai and every chatbot you've built or will build work the same way: the application stores the transcript and replays it on every turn.

### Why design it this way?

Largely the same reasons we made web services stateless 20 years ago:

- **Horizontal scaling.** Any GPU in any region can serve your next request. There's no session affinity and no sticky routing.
- **Fault tolerance.** A node dies mid-conversation and nothing is lost, because the client holds the state.
- **Isolation.** The model holds no per-user state between requests, so there's no shared conversation memory for one tenant's data to leak through.

Providers are starting to offer optional server-side help, such as prompt caching and short-lived conversation threads that spare you from re-uploading the history. Treat those as optimizations. The model still processes the full context on every turn, and your application should still own the source of truth for the conversation.

The trade-off is also the same: **state has to travel with every request.** In web apps that's a session cookie of a few bytes. With LLMs, the "session" is the whole conversation, and you pay for it per token on every turn. Look at the input tokens above: 13 → 45 → 79. Every call re-pays for all the calls before it. Remember that growth; it comes back in the cost section.

---

## Streaming and time to first token (TTFT): measured

Without streaming, you wait for the full reply and get it all at once. With streaming, the API pushes each token as it's generated, which splits latency into two numbers:

- **Time to first token (TTFT):** request sent → first word on screen.
- **Total time:** request sent → last word on screen.

Here's the measurement script ([`main.py`](main.py)):

```python
import time
from shared.llm_client import client, MODEL

prompt = "Explain what a prior authorization is in 3 sentences."
start, first = time.perf_counter(), None

with client.messages.stream(model=MODEL, max_tokens=300,
                            messages=[{"role": "user", "content": prompt}]) as stream:
    for text in stream.text_stream:
        if first is None:
            first = time.perf_counter()
        print(text, end="", flush=True)
    final = stream.get_final_message()

total = time.perf_counter()
print(f"\nTTFT {(first - start)*1000:.0f} ms | total {(total - start)*1000:.0f} ms")
```

### Results: 5 runs, identical request (Claude Sonnet 5.5)

| Run | TTFT (ms) | Total (ms) | Output tokens |
|----:|----------:|-----------:|--------------:|
| 1 | 930 | 1,936 | 134 |
| 2 | 963 | 1,951 | 135 |
| 3 | 823 | 1,754 | 130 |
| 4 | 805 | 1,535 | 107 |
| 5 | 868 | 1,741 | 131 |
| **Median** | **868** | **1,754** | **131** |
| **Mean** | **878** | **1,783** | **127** |

Three things stand out to me as a systems person:

1. **Half the wait is dead air.** About 50% of the total time passes *before the first token.* Until then the user is looking at a blank screen. After it, ~130 tokens arrive in about a second. With only 27 input tokens, that first ~0.9 s isn't the model "reading". It's network, queueing and, on a reasoning model, any thinking before it starts writing.
2. **Variance depends on when you measure.** These five runs were tight (805–963 ms TTFT). An earlier session a few hours before, with identical code and prompt, measured **1.1 s to 2.4 s**, nearly 2.5× slower at the worst point. If you set SLOs from a single happy-path test, production will surprise you. Measure p90/p95 under real load, at different times of day.
3. **Output length isn't fixed.** The same prompt produced 107 to 135 tokens, a 26% spread, and different wording every time. Your cost and latency per request are distributions, not constants.

### Why users feel TTFT, not total time

This is perceived performance, the same principle behind skeleton screens and progressive JPEGs. A reply that **starts at 1 second and finishes at 6** feels faster than one that **appears all at once at 3 seconds**, because the user is never staring at a blank screen.

For architects that means:

- **Stream by default** for anything user-facing.
- **Budget latency around TTFT.** Keep prompts lean, since prefill time grows with input length, and choose model and effort settings knowing that reasoning happens before the first word.
- **Don't block on the full response** when you can render progressively.

---

## LLM temperature: 0 vs 1, side by side

**Temperature** controls how the model picks each next token. At **0**, it (nearly) always takes the most likely token: focused, repeatable, good for extraction and classification. At **1**, it samples more broadly: more varied, more "creative," less predictable.

"Nearly" is deliberate. Even at temperature 0, hosted APIs aren't guaranteed to be bit-for-bit deterministic, because batching and floating-point arithmetic on GPUs can tip a close call between two tokens. Never build a test that depends on an exact LLM string.

### A surprise: current Claude models don't accept temperature

My plan was to run this demo on Claude. It failed:

```text
400 temperature: Extra inputs are not permitted
```

I tested `claude-sonnet-5-5`, `claude-sonnet-4-6` and `claude-haiku-4-5`. All three rejected it: the current API version rejects sampling parameters (`temperature`, `top_p`, `top_k`) on every model, and the `anthropic` Python SDK 2.x has removed the argument entirely. On Claude, randomness is no longer a knob you turn. You steer consistency vs. variety through the prompt. (The `effort` setting you'll see in the docs controls how much the model *reasons*, not how random it is.)

That's a useful lesson in itself: **LLM APIs change faster than tutorials.** A parameter every guide from last year teaches now returns a 400. Pin your SDK versions, read changelogs, and keep provider-specific options behind your own abstraction so a change like this touches one file instead of fifty.

Local models still expose temperature, so I ran the experiment on **Llama 3.2 3B via Ollama** ([`temperature_demo.py`](temperature_demo.py)). I used the same creative prompt with 3 runs at each setting:

**Prompt:** *"Write a one-sentence opening line for a short story about a lighthouse keeper."*

| Run | Temperature 0 | Temperature 1 |
|----:|---------------|---------------|
| 1 | As the last wisps of sunlight faded from the horizon, Emilia stood at the edge of the rocky shore, the beam of her lantern casting an eerie glow over the waves… | As the last rays of sunlight faded from the horizon, Emilia Blackwood lit the lantern in the tower, a flame that had guided countless ships to safety for generations… |
| 2 | *(identical to run 1)* | As the last wisps of sunlight vanished beneath the horizon, Larkin Stowell gazed out at the vast expanse of turbulent sea… |
| 3 | *(identical to run 1)* | As the storm outside raged like a living entity, Emilia McTavish stood steadfast at the base of the old lighthouse… |

**At temperature 0, all three runs were word-for-word identical.** The model always picks the most likely next token. **At temperature 1, every run diverged:** new names, new scenes, a storm.

Two details are worth a closer look:

- **Two of the three "creative" runs still opened almost exactly like the deterministic one.** When one next word is overwhelmingly likely, even sampling usually picks it. Once a single token differs, the rest of the sentence drifts further and further apart, because every token depends on everything before it.
- **"Emilia" appeared in 4 of 6 runs.** Temperature adds variety, but it doesn't erase the model's preferences.

**Rule of thumb:** low temperature for extraction, classification and anything you test against; higher for brainstorming and creative copy. On models without the knob, you get the same control through the prompt: give examples and constraints for consistency, or ask for several varied options for creativity.

---

## The architect's view: conversation history is a cost multiplier

This is the part that matters most once you go to production.

Because the API is stateless, **every turn resends the entire conversation.** If each exchange adds ~50 tokens, turn *n* sends ~50 × *n* tokens of input:

| Turn | Input tokens sent that turn | Cumulative input tokens billed |
|-----:|----------------------------:|-------------------------------:|
| 1 | 50 | 50 |
| 10 | 500 | 2,750 |
| 25 | 1,250 | 16,250 |
| 50 | 2,500 | **63,750** |

The conversation contains ~2,500 tokens of actual content, yet you're billed for **~64,000 input tokens**, about **25× the content**. Cost grows quadratically with conversation length.

At Claude Sonnet 5.5 pricing ($2 per million input tokens), that's about **$0.13 in input per 50-turn conversation**. Trivial once, but at **10,000 conversations a day it's ~$1,275/day** in input tokens alone. Latency follows the same curve, because longer prompts mean a longer prefill and a slower TTFT.

### The levers

| Strategy | How it works | 50-turn input billed | Trade-off |
|----------|--------------|---------------------:|-----------|
| **Resend everything** | Full transcript every turn | 63,750 | Simple; cost explodes |
| **Sliding window** | Keep only the last 10 turns | 22,750 (**−64%**) | Forgets early context |
| **Summarize** | Replace old turns with a running summary | Lower still | Extra calls; summary can lose detail |
| **Prompt caching** | Reuse the unchanged prefix at a steep discount | Same tokens, ~90% cheaper on cache hits | Needs a stable prefix above a minimum size; short chats may not qualify |

Production systems usually combine them: cache the stable system prompt, keep a window of recent turns, and summarize the rest. I'll build each of these on **Day 22** and measure the real savings.

---

## Production checklist

What I'd want in place before any LLM feature ships, after day one:

- [ ] **Own the conversation state.** Store transcripts in your database, not in the model, and decide your retention policy.
- [ ] **Log `usage` on every call.** Input/output tokens per request, per user, per feature. You can't optimize what you don't measure.
- [ ] **Stream user-facing responses** and track **TTFT p50/p95** as a first-class SLO.
- [ ] **Cap history** with windowing, summarization or both, before conversations get long.
- [ ] **Separate system rules from user input.** Treat user text as untrusted.
- [ ] **Wrap the provider SDK** behind your own client (mine is [`shared/llm_client.py`](../shared/llm_client.py)) so API changes, like removing `temperature`, stay contained.
- [ ] **Set `max_tokens` deliberately.** It's your cost ceiling and your latency ceiling.

---

## FAQ

### Do LLM APIs remember previous conversations?
No. LLM APIs like Claude's Messages API are **stateless**: each request is processed independently. Chat apps create the illusion of memory by storing the conversation and resending the full history with every new message.

### What is time to first token (TTFT)?
TTFT is the delay between sending a request and receiving the first generated token. It's the latency users perceive most. In my tests with Claude Sonnet 5.5, median TTFT was **0.87 seconds**, about half of the total response time.

### What is the difference between a system prompt and a user message?
The **system prompt** sets persistent instructions, persona and rules for the whole conversation, controlled by the developer. **User messages** carry the end user's input turn by turn and should be treated as untrusted.

### Why does LLM API cost grow during a conversation?
Because the full history is resent on every turn, input tokens grow with each message. Cumulative cost grows roughly **quadratically** with conversation length, unless you trim, summarize or cache the history.

### What does temperature do in an LLM?
Temperature controls randomness in token selection. **0** gives focused, near-deterministic output; **1** gives more varied, creative output. Note that the current Claude API no longer accepts temperature on any model; consistency vs. variety is steered through the prompt instead. Local and open models (for example Llama via Ollama) still expose it.

### Should I always use streaming?
For user-facing features, almost always: it improves perceived speed dramatically. For background jobs, batch processing or when you need the complete response before acting (like parsing JSON), a non-streaming call is simpler.

---

## Key takeaways

1. An LLM API call is a **stateless HTTPS request**. Design it like any stateless service.
2. **You** own memory. The model only knows what you send it.
3. **TTFT is the latency that matters** to users. It was half my wait time, and it shifts from hour to hour.
4. **APIs evolve fast.** Today's standard parameter is tomorrow's 400 error.
5. **History is the hidden cost driver.** Plan your trimming strategy on day one, not after the first invoice.

Next up is Day 2, with the same format: one concept, one experiment, real numbers.

---

**Code for this article:** [`day-01-first-llm-call/`](.) in the [AI Architect in 60 Days](https://github.com/hitendra1851/ai-architect-60-days) repo.
**Cost of today's experiments:** about **$0.01** in Claude API usage. The temperature demo ran locally for free.

*If you're an experienced engineer moving into AI architecture, follow along. Every day is one concept, one experiment and real numbers.*
