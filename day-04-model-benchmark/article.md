---
title: "Cloud LLM vs Laptop LLM: An Honest Benchmark"
seo_title: "Cloud LLM vs Local LLM Benchmark: Claude vs Llama 3.2 3B on 20 Real Tasks"
meta_description: "A senior engineer benchmarks a frontier cloud LLM against a 3B local model on a laptop: 20 healthcare-style prompts, blind scoring, latency and cost per 1,000 calls. Where local held up, where it failed, and when to use each."
slug: cloud-llm-vs-local-llm-honest-benchmark
primary_keyword: cloud llm vs local llm
secondary_keywords:
  - local llm benchmark
  - ollama vs claude
  - llama 3.2 3b benchmark
  - small language model vs frontier model
  - quantization explained
  - cost of running llm locally
  - model routing
  - open-weight vs closed models
tags: [AI Architecture, LLM, Ollama, Benchmark, Local LLM, GenAI]
series: "AI Architect in 60 Days"
day: 4
reading_time: "11 min"
---

# Cloud LLM vs Laptop LLM: An Honest Benchmark

*Day 4 of **AI Architect in 60 Days**, a hands-on series where an engineer with 15+ years of building production systems learns AI architecture in public, one measured experiment a day.*

> **TL;DR**
> - I ran the **same 20 healthcare-style prompts** (summarise, extract, classify, reason) through a frontier cloud model (**Claude Sonnet 5.5**) and a **3B local model** (**Llama 3.2 3B** via Ollama) on an ordinary office laptop with no GPU.
> - I scored every answer **blind** (shown as A and B in random order) against a reference answer.
> - **Usable answers (4 or 5 out of 5): cloud 19/20, local 7/20.** Average quality: **4.7 vs 3.0**.
> - The local model **held up on clean extraction and easy classification**, and was even faster than the cloud on one-word answers. It **fell over on reasoning (1.6/5)**: it got a child's medicine dose, a patient bill and a filing deadline wrong, with confident step-by-step working.
> - Its worst miss: it classified **stroke symptoms as "urgent" instead of "emergency"**.
> - "Free" local inference cost about **$0.01 of electricity per 1,000 calls** but was **6x slower** (12.3 s vs 1.9 s per answer). The cloud cost **$2.03 per 1,000 calls**.
> - The architect's answer isn't "cloud or local". It's **routing**: cheap models for easy, high-volume work, frontier models for anything that needs reasoning or carries risk.

---

## Table of contents

1. ["Just run it locally, it's free"](#just-run-it-locally-its-free)
2. [Four ideas you need first](#four-ideas-you-need-first)
3. [The setup: 20 prompts, 2 models, blind scoring](#the-setup-20-prompts-2-models-blind-scoring)
4. [The results](#the-results)
5. [Where the small model held up](#where-the-small-model-held-up)
6. [Where it fell over](#where-it-fell-over)
7. [Two surprises from the cloud side](#two-surprises-from-the-cloud-side)
8. [The hidden costs of "free"](#the-hidden-costs-of-free)
9. [The architect's view: route, don't choose](#the-architects-view-route-dont-choose)
10. [Limits of this benchmark](#limits-of-this-benchmark)
11. [Checklist](#checklist-before-you-pick-local-or-cloud)
12. [FAQ](#faq)
13. [Key takeaways](#key-takeaways)

---

## "Just run it locally, it's free"

Every team that starts with LLMs eventually has this meeting. Someone looks at the API bill and says: *"Why are we paying per token? Download an open model, run it on our own box, it's free."*

It's a fair question. For some work the answer really is "yes, run it locally." For other work it's a quiet disaster: the answers *look* right, they're formatted nicely, and they're wrong.

I didn't want to answer this from opinions. So I measured it on my own laptop with my own prompts.

---

## Four ideas you need first

**Model size vs quality.** A model's "size" is its number of parameters, the learned numbers inside it. Llama 3.2 3B has about 3.2 billion. Frontier models are far larger. Their makers don't publish exact sizes, but they're widely understood to be orders of magnitude bigger. More parameters usually means more knowledge and better multi-step reasoning, and also more memory and compute per token.

**Open-weight vs closed.** An *open-weight* model (Llama, Mistral, Qwen, Gemma and others) lets you download the trained weights and run them anywhere, subject to its license. A *closed* model (Claude, GPT and similar) runs only on the provider's servers, and you reach it through an API. "Open-weight" isn't the same as open source: you get the weights, not necessarily the training data or code, and licenses vary.

**Local inference with Ollama.** [Ollama](https://ollama.com) is a small runtime that downloads a model and serves it on your machine through a simple API. `ollama pull llama3.2:3b`, then call it from Python with `ollama.chat(...)`. No data leaves the machine.

**Quantisation in one paragraph.** Model weights are normally stored as 16-bit numbers. *Quantisation* stores them with fewer bits (8, 5 or 4) so the model needs less memory and runs faster, at the cost of some accuracy. The model I used is tagged **Q4_K_M**, roughly 4-bit weights. 3.2 billion parameters × ~4.5 bits ≈ **2 GB on disk**, which matches what Ollama reports. At 16-bit, the same model would be about 6.4 GB. Quantisation is why a 3B model fits comfortably on a laptop, and one reason small local models lose some precision.

---

## The setup: 20 prompts, 2 models, blind scoring

**The models**

| | Cloud | Local |
|---|---|---|
| Model | Claude Sonnet 5.5 (`claude-sonnet-5-5`) | Llama 3.2 3B (`llama3.2:3b`, Q4_K_M) |
| Where it runs | Anthropic's API | My laptop through Ollama |
| Hardware | Not my problem | Intel Core i5-1135G7 (4 cores), 16 GB RAM, **no GPU** (integrated graphics) |
| Output cap | 400 tokens | 400 tokens (same cap for fairness) |

**The prompts.** 20 prompts with fake healthcare-style data, 5 each of 4 task types:

| Task | Example |
|---|---|
| **Summarise** | Clinic note → 2 sentences for a referring doctor; IT incident → one sentence for a non-technical manager |
| **Extract** | Intake form → JSON with name, DOB, insurer, member ID; nursing note → vitals as numbers (Fahrenheit → Celsius) |
| **Classify** | Patient message → billing / clinical / scheduling / IT support; urgency → emergency / urgent / routine |
| **Reason** | Child's dose in mL; deductible + coinsurance bill; "10 business days after"; a logic puzzle; a 90-day filing deadline |

I gave every prompt a **reference answer** before running anything, and planted a trap in several. For example, the portal message *mentions* a bill but is an IT problem. The discharge note lists a drug that was *stopped*. The temperature is in Fahrenheit but the JSON field asks for Celsius. The dates include a holiday that doesn't matter.

**Blind scoring.** `score.py` shows both answers as **A** and **B** in random order, with the reference answer above them, and asks for a 1–5 score each:

- **5:** correct, follows every instruction
- **4:** correct, with a small format slip
- **3:** partly correct, or missing something important
- **2:** mostly wrong
- **1:** wrong or harmful

The mapping back to "cloud" and "local" happens only after you've scored. (On Day 32, an LLM judge takes over this job.)

---

## The results

| Task | Cloud quality | Local quality | Cloud latency | Local latency | Cloud $ / 1k calls | Local $ / 1k calls (electricity) |
|---|---|---|---|---|---|---|
| Summarise | **5.0** | 3.0 | 1.7 s | 10.0 s | $1.80 | $0.012 |
| Extract | **4.2** | 3.8 | 1.7 s | 9.9 s | $1.90 | $0.012 |
| Classify | **5.0** | 3.4 | 1.5 s | **1.1 s** | $0.75 | $0.001 |
| Reason | **4.6** | 1.6 | 3.0 s | 28.2 s | $3.68 | $0.033 |
| **All** | **4.7** | **3.0** | **1.9 s** | **12.3 s** | **$2.03** | **$0.014** |

- **Usable answers (score 4 or 5):** cloud **19/20**, local **7/20**.
- **Local cold start:** 12.8 s to load the model into memory before the first answer. This isn't included in the table.
- **Local generation speed:** about 6.6 tokens per second on this CPU.
- **Cost of the whole experiment:** about $0.04 of API calls.

Cloud cost uses Day 2's Sonnet 5.5 prices ($2 input / $10 output per million tokens). Local cost assumes the laptop draws ~28 W extra while generating, at $0.15/kWh. It's **electricity only**, with no hardware or people. More on that below.

---

## Where the small model held up

**Clean extraction.** On the intake form (#6), both models returned identical, perfect JSON, down to converting `03/14/1979` into `1979-03-14`. On the IT ticket (#10), the local model's answer was actually *better*: plain JSON as asked. The cloud wrapped its JSON in a Markdown code fence, which a strict parser would reject.

**Easy classification.** "Charged twice for the same visit" → `billing`. "Dr. Lee was wonderful, but I waited 75 minutes" → `mixed`. "Move my Friday appointment" → `scheduling`. All correct.

**Speed on short answers.** For one-word labels the local model answered in about **1.1 s**, *faster* than the cloud's 1.5 s round trip. When the output is tiny, a network hop costs more than local compute.

So the folklore is partly right: a 3B model can do simple, well-specified, structured work.

---

## Where it fell over

**Reasoning: 1.6 out of 5.** Four of the five reasoning answers were wrong. They were wrong *convincingly*, with numbered steps and a confident final line.

| # | Task | Correct | Local model said | What went wrong |
|---|---|---|---|---|
| 16 | Child's amoxicillin dose (22 kg, 45 mg/kg/day, 400 mg/5 mL) | **6.2 mL** | **1.2 mL** | Divided 495 by 400 and forgot the "per 5 mL". That's a **5x under-dose** with perfect-looking steps. |
| 17 | Bill: $300 deductible left, 20% coinsurance, $2,000 allowed | **$640** | **$1,960** | Mixed up "deductible met" with "paid so far" and then *added* the out-of-pocket room to the bill. |
| 18 | 10 business days after Fri 4 Dec | **Fri 18 Dec** | (never finished) | Counted the surgery day as day 1, invented "Monday 13 December", then started over because of the Christmas distractor and ran out of tokens. |
| 20 | Filed 10 Jan for 15 Oct service, 90-day limit | **On time** (87 days; deadline 13 Jan) | **Late** (said 82 days and deadline 14 Dec) | Both the day count and the deadline were wrong, and the two contradicted each other. |

The one it got right (#19, the room puzzle) it solved with a wrong justification ("from point 3, Y is in room 3"). It was right by luck, not by logic.

**Classification with a trap: 2 of 5 wrong, and the wrong ones were the ones that matter.**

- *"The portal keeps saying my session expired every time I try to view my bill"* → local said `billing`. It latched onto the word "bill". The real problem is IT. (Remember Day 3: this is exactly the keyword-matching trap embeddings were supposed to beat.)
- *"Suddenly can't lift his right arm and his speech is slurred, started 20 minutes ago"* → local said **`Urgent`**. These are textbook stroke signs. The correct label is **emergency**. In a real triage queue, this is the error that hurts someone.

**Summaries lost the point.** The local billing summary (#2) merged the 90- and 120-day rules into one wrong sentence ("receive a reminder letter after 120 days"). It also moved the payment plan to 180 days. The patient-message summary (#4) dropped the fever and never said "possible infection". That is the one thing a triage nurse needs.

**Extraction missed the conversion.** In the vitals note, the local model put `99.5` into `temperature_c`. That's Fahrenheit in a Celsius field. Valid JSON, wrong data. Any downstream system would read it as a temperature of 99.5 °C.

The pattern is clear. **The small model copies well and thinks poorly.** When the answer is sitting in the text, it finds it. When the answer needs a calculation, a unit change, a rule applied in the right order or a judgment about severity, it guesses, and the guess is formatted exactly like a right answer.

---

## Two surprises from the cloud side

**1. Invisible tokens.** The cloud model's one-word answer `scheduling` (#13) was billed **276 output tokens** and took 3.1 s. The claim extraction (#8) used 285. The visible text was a fraction of that. The rest was most likely the model's internal reasoning, which Day 2 established is billed as output. It's also probably *why* the cloud got the tricky ones right. But it means **you can't estimate cost from the length of the answer you see**. Measure `usage.output_tokens`.

**2. The output cap bit the smart model too.** Three cloud reasoning answers (#17, #18, #20) hit the **400-token cap** and were cut off mid-sentence. Fortunately the model put the final answer first, so they still scored 4–5. Lesson: if a model reasons before it answers, **its token budget has to cover both**. Set `max_tokens` for reasoning tasks with headroom, or ask for the answer first.

The cloud model wasn't perfect either. On the medication list (#7), both models kept *ibuprofen*, a drug the note said to **stop**, as if it were current. Same score, 3/5 each. "Frontier" doesn't mean "no review needed".

---

## The hidden costs of "free"

The electricity column says local inference costs **$0.014 per 1,000 calls**, about 140x cheaper than the cloud. That number is real, and it's the wrong number to decide on. Here's what it leaves out.

**Hardware.** A 3B model runs on a laptop, but as we just saw, a 3B model isn't good enough for half the work. The models that close the gap are 10–100x bigger, and they need GPUs with a lot of memory. That's real capital spend, plus power, cooling and a refresh every few years. The hardware is paid for whether you send 10 requests a day or 10 million.

**Speed, and speed under load.** My laptop served **one request at a time at ~6.6 tokens/second**. The reasoning answers took **26–39 seconds each**. Ten users at once would queue behind each other. Ollama can run requests in parallel, but on a CPU they compete for the same cores and memory bandwidth, so each gets slower. A cloud API absorbs your peak traffic. A box under your desk does not. There's also a **12.8-second cold start** every time the model is loaded.

**Keeping models updated.** A new open model ships every few weeks. Someone has to evaluate it, download it, re-run the benchmark, roll it out, and keep the old one around for rollback. With a closed API, that work is done for you, though you still re-test on version changes.

**Operations.** Monitoring, scaling, security patching, access control and on-call for an inference server: that's a team's time, and it doesn't appear in a per-token comparison.

**The cost of wrong answers.** This is the biggest one, and it never appears in the cost column. A wrong dose, a wrong bill or a stroke filed as "urgent" each costs more than a million API calls.

The honest comparison isn't "$2.03 vs $0.014". It's **$2.03 per 1,000 calls vs (hardware + ops + people + error rate)**, at your volume.

Where local *does* win clearly:

- **Data that must not leave the building**, where a compliant cloud deployment isn't available.
- **Offline or edge use.**
- **Very high volumes of very simple tasks**, where a small model has been proven good enough.

---

## The architect's view: route, don't choose

The benchmark doesn't say "always cloud". It says **different tasks need different models**, and the task is something you can detect before calling one.

```
                  ┌──────────────────────────────┐
 request ───────► │ router (rules or small model) │
                  └──────────────┬───────────────┘
           simple, structured,   │    reasoning, calculation,
           high-volume, low-risk │    safety-relevant, ambiguous
                  ┌──────────────┴───────────────┐
                  ▼                              ▼
       small / local / cheap model       frontier model
       (extract, easy classify)          (reason, triage, money, doses)
                  │                              │
                  └────► validate output ◄───────┘
                         (schema, ranges, units)
```

How I'd use today's numbers in a real design:

1. **Route by task type and risk, not by cost alone.** Extraction from clean forms and simple labelling are candidates for a small model. Anything with arithmetic, dates, dosing, money or clinical severity goes to a frontier model, every time.
2. **Validate everything that comes back.** A JSON schema would have caught the cloud's code fence. A range check (body temperature must be 34–43 °C) would have caught the local model's 99.5 °C. Validators are cheap, and they work on any model.
3. **Escalate on doubt.** If the small model's output fails validation, or the label is in a high-risk class ("urgent", "emergency"), send it to the bigger model or a human.
4. **Make the decision with your own benchmark.** My 20 prompts aren't your workload. Keep a test set like `prompts.json` for your domain and re-run it whenever you consider a new model. It took one evening to build.

This is the idea behind **model routing**, which we'll build properly on **Day 38**.

---

## Limits of this benchmark

- **20 prompts is a smoke test**, not a statistically solid evaluation. It shows patterns, not precise percentages.
- **One small model on one CPU laptop.** A 7B–8B model or a laptop with a GPU would do better and run faster. A larger open model on a server would close much of the quality gap, at much higher hardware cost.
- **Scoring.** The first-pass scores in `scores.csv` were assigned blind (A/B order shuffled) against written reference answers, by an AI assistant rather than a human. A strong model can sometimes recognise its own writing style, so treat the scores as a careful first pass. Re-run `score.py --fresh` to score it yourself.
- **Default settings.** No system prompts, no few-shot examples, no prompt tuning for either model. Better prompts would help the small model most.

---

## Checklist: before you pick local or cloud

- [ ] Do I have a **test set of real-looking prompts** with reference answers for my domain?
- [ ] Have I scored the candidate models **blind**?
- [ ] Which of my tasks need **reasoning, arithmetic, dates or safety judgment**? Those go to the strongest model.
- [ ] What's my **peak concurrency**, and can local hardware serve it at acceptable latency?
- [ ] Have I priced **hardware, ops and model updates**, not just electricity?
- [ ] Is there a **data-residency** reason that forces local?
- [ ] Do I **validate outputs** (schema, units, ranges) whichever model I use?
- [ ] Is `max_tokens` large enough for **reasoning plus the answer**?

---

## FAQ

**Is a local LLM really free?**
The marginal cost per call is close to zero: about $0.014 per 1,000 calls of electricity in this test. The total cost isn't. You pay for hardware, power, people, model updates, and the errors a smaller model makes.

**Is Llama 3.2 3B good enough for production?**
For narrow, simple tasks with output validation (extracting fields from clean text, easy labels), it can be. In this benchmark it was not reliable for reasoning, calculations, unit conversions or triage.

**Why was the local model faster on classification?**
For a one-word answer there's almost nothing to generate, so a local model avoids the network round trip and wins. For long answers, generation speed dominates: 6.6 tokens/s on this CPU vs far faster in the cloud.

**What is Q4_K_M?**
A 4-bit quantisation format used by llama.cpp and Ollama. It shrinks the model to about a quarter of its 16-bit size with a modest accuracy loss.

**Should I use local models for healthcare data?**
Local inference keeps data on your hardware, which can simplify privacy. But the model still has to be accurate enough. Weigh privacy against error rate, and consider compliant cloud options before assuming local is the only safe choice.

**How do I choose between models in production?**
Don't choose once. Route each request by task type and risk, validate outputs, and escalate when in doubt (Day 38).

---

## Key takeaways

1. **Usable answers: cloud 19/20, local 7/20.** Average quality: 4.7 vs 3.0.
2. **The small model copies well and thinks poorly.** Fine for clean extraction and easy labels; 1.6/5 on reasoning.
3. **Wrong answers look exactly like right ones.** A 5x under-dose came with neat step-by-step working.
4. **"Free" means $0.014 per 1,000 calls of electricity**, plus hardware, ops, updates, 6x slower answers and the cost of mistakes.
5. **Hidden reasoning tokens** make cloud answers cost more than their visible length, and need room in `max_tokens`.
6. **Route, don't choose.** Use small models for simple high-volume work, frontier models for reasoning and risk, and validators on everything.

---

*Code, prompts, raw results and scores: [`day-04-model-benchmark/`](./). Next: Day 5.*
