# ai-architect-60-days

A 60-day hands-on path to becoming an AI architect: one topic per day, with code in its own folder and a short write-up.

## Setup

```powershell
uv sync
# create .env with ANTHROPIC_API_KEY=... and MODEL=claude-sonnet-5-5
uv run python -c "from shared.llm_client import ask; print(ask('Say hi'))"
```

## Weekly builds

| Week | Build | Folder | Stack |
|----:|-------|--------|-------|
| 1 | Discharge note → patient checklist three ways (prompt chain, router, orchestrator), scored for accuracy and cost on 10 synthetic notes | [`week-01-build-discharge-checklist/`](week-01-build-discharge-checklist/) | .NET 10, Microsoft Agent Framework |
| 2 | FHIR R4 MCP server (3 read-only tools) + agent, scored step by step on a 30-case golden set, traced to Langfuse via OpenTelemetry | [`week-02-fhir-mcp-evals/`](week-02-fhir-mcp-evals/) | .NET 10, Microsoft Agent Framework, MCP |
| 3 | Prior authorization reviewer as a fixed 8-step workflow with one model step (never denies), two MCP servers (clinical and payer), compared against a single free agent on 30 synthetic cases | [`week-03-prior-auth-agent/`](week-03-prior-auth-agent/) | .NET 10, Microsoft Agent Framework, MCP |
| 5 | Provider and lab screening against the OIG exclusion and NPPES deactivation lists: the model searches over MCP, code decides, a person reviews, with a monthly re-screen, scored on 24 synthetic reports | [`week-05-provider-screening/`](week-05-provider-screening/) | Python, MCP, Claude API |
| 6 | Pre-visit chart prep agent with its context built four ways (full chart, filtered by code, just-in-time tools, sub-agents) and two kinds of memory, scored on 12 synthetic FHIR charts with a stand-in model and with Claude | [`week-06-context-engineering/`](week-06-context-engineering/) | Python, Claude API, FHIR R4 |

## Course projects

| Project | Folder | Article | Stack |
|---------|--------|---------|-------|
| Travel insurance claims agent: a queue agent that plans the run and hands each claim to a fresh helper, recovery from failures, a $1,000 payment limit enforced by the backend, and human sign-off, on 25 fictional claims | [`undercover-claims-agent/`](undercover-claims-agent/) | [AI Agent Harness: How I Built a Claims Agent With a Hard Payment Limit](undercover-claims-agent/article.md) | Python, LangChain, FastAPI, React |

## Progress

| Day | Topic | Folder | Article | API cost |
|----:|-------|--------|---------|---------:|
| 1 | What really happens when you call an LLM: stateless calls, streaming, TTFT, temperature | [`day-01-first-llm-call/`](day-01-first-llm-call/) | [What Actually Happens When You Call an LLM API](day-01-first-llm-call/article.md) | ~$0.01 |
| 2 | Tokens and cost: languages, tokenizers, monthly cost per model, context limits | [`day-02-token-cost/`](day-02-token-cost/) | [I Priced the Same Task on 3 Claude Models: a 40x Difference](day-02-token-cost/article.md) | ~$0.00 |
| 3 | Embeddings and similarity: vectors, cosine, clusters, keyword vs semantic search | [`day-03-embeddings/`](day-03-embeddings/) | [Embeddings Explained With 200 Sentences and One Chart](day-03-embeddings/article.md) | ~$0.05 |
| 4 | Cloud vs local LLM: 20 prompts, blind scoring, quality, latency and cost per task type | [`day-04-model-benchmark/`](day-04-model-benchmark/) | [Cloud LLM vs Laptop LLM: An Honest Benchmark](day-04-model-benchmark/article.md) | ~$0.04 |
| 5 | TBD | — | — | — |
| 6 | TBD | — | — | — |
| 7 | TBD | — | — | — |
| 8 | TBD | — | — | — |
| 9 | TBD | — | — | — |
| 10 | TBD | — | — | — |
| 11 | TBD | — | — | — |
| 12 | TBD | — | — | — |
| 13 | TBD | — | — | — |
| 14 | TBD | — | — | — |
| 15 | TBD | — | — | — |
| 16 | TBD | — | — | — |
| 17 | TBD | — | — | — |
| 18 | TBD | — | — | — |
| 19 | TBD | — | — | — |
| 20 | TBD | — | — | — |
| 21 | TBD | — | — | — |
| 22 | TBD | — | — | — |
| 23 | TBD | — | — | — |
| 24 | TBD | — | — | — |
| 25 | TBD | — | — | — |
| 26 | TBD | — | — | — |
| 27 | TBD | — | — | — |
| 28 | TBD | — | — | — |
| 29 | TBD | — | — | — |
| 30 | TBD | — | — | — |
| 31 | TBD | — | — | — |
| 32 | TBD | — | — | — |
| 33 | TBD | — | — | — |
| 34 | TBD | — | — | — |
| 35 | TBD | — | — | — |
| 36 | TBD | — | — | — |
| 37 | TBD | — | — | — |
| 38 | TBD | — | — | — |
| 39 | TBD | — | — | — |
| 40 | TBD | — | — | — |
| 41 | TBD | — | — | — |
| 42 | TBD | — | — | — |
| 43 | TBD | — | — | — |
| 44 | TBD | — | — | — |
| 45 | TBD | — | — | — |
| 46 | TBD | — | — | — |
| 47 | TBD | — | — | — |
| 48 | TBD | — | — | — |
| 49 | TBD | — | — | — |
| 50 | TBD | — | — | — |
| 51 | TBD | — | — | — |
| 52 | TBD | — | — | — |
| 53 | TBD | — | — | — |
| 54 | TBD | — | — | — |
| 55 | TBD | — | — | — |
| 56 | TBD | — | — | — |
| 57 | TBD | — | — | — |
| 58 | TBD | — | — | — |
| 59 | TBD | — | — | — |
| 60 | TBD | — | — | — |
