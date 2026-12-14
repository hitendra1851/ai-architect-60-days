# Week 1 build: one task, three shapes

Turn a hospital discharge note into a patient checklist three ways with Microsoft Agent Framework, then compare
accuracy and cost on 10 notes.

| Pattern | Shape | LLM calls per note |
| --- | --- | --- |
| `chain` | extract to JSON → code gate (retry once if bad) → write checklist | 2 (3 on a retry) |
| `router` | small model classifies cardiac / surgical / general → switch → one specialist prompt | 2 |
| `orchestrator` | lead writes a brief per worker → medication worker + follow-up worker in parallel → code merge | 3 |

All 10 notes in `data/notes` are **synthetic**. The patients are invented and there is no real PHI.

## What you need

- .NET 10 SDK (`dotnet --list-sdks` should show 10.x)
- NuGet access. Packages, all version 1.29.0 (stable, December 2026):
  `Microsoft.Agents.AI`, `Microsoft.Agents.AI.Workflows`, `Microsoft.Agents.AI.OpenAI`, `Microsoft.Agents.AI.Anthropic`
- For real runs, one API key: OpenAI, Azure OpenAI or Anthropic

## Run it

Offline first. The mock needs no key and proves the wiring. Its numbers mean nothing.

```powershell
cd DischargeChecklist
dotnet run -- --provider mock
```

Then with a real model (PowerShell):

```powershell
# Azure OpenAI (model = your deployment name)
$env:AZURE_OPENAI_ENDPOINT = "https://your-resource.openai.azure.com"
$env:AZURE_OPENAI_API_KEY  = "..."
dotnet run -- --provider azure --model your-deployment --price-in 0 --price-out 0

# Anthropic, with a cheaper model for the simple steps
$env:ANTHROPIC_API_KEY = "..."
dotnet run -- --provider anthropic --model claude-sonnet-5-5 --small-model claude-haiku-5-5 `
  --price-in 0 --price-out 0 --small-price-in 0 --small-price-out 0

# OpenAI
$env:OPENAI_API_KEY = "..."
dotnet run -- --provider openai --model your-model
```

Replace the `0` prices with your provider's current price per 1 million input and output tokens. The project does
not look prices up; with zeros you still get token counts, just no dollar figure.

Useful options: `--patterns chain,router`, `--notes note-01,note-10`, `--limit 3`, `--out results-run2`.
`dotnet run -- --help` lists everything.

## What you get

In `results/` (or your `--out` folder):

- `summary.md`: one row per pattern (recall, critical misses, calls, tokens, cost, time) plus every missed item
- `results.csv`: one row per pattern per note, for Excel
- `checklists/<pattern>/<note>.md`: the actual checklist each pattern wrote. **Read these.** The score only checks
  that expected items appear; it can't see a wrong dose or an invented instruction.

## How accuracy is scored

`data/expected.json` lists 8 to 12 expected items per note. An item counts as found when one checklist line
matches every keyword group (regex, case-insensitive). Items marked `critical` are the ones that hurt someone if
missed: a stopped or held drug, a blood thinner, a return-to-ER warning. Recall = found ÷ expected.

It is deliberately crude. If a pattern says the right thing in different words and gets marked as a miss, fix the
keyword, not the prompt. Tuning a scorer is part of the lesson: evals are code too.

## What to compare (fill this in after a real run)

| Question | chain | router | orchestrator |
| --- | --- | --- | --- |
| Recall over 10 notes | | | |
| Critical misses | | | |
| Cost per note (USD) | | | |
| Time per note (s) | | | |
| Worst note, and why | | | |

Things worth noticing:

1. **note-10 is free text.** The others have headings. Which pattern copes best when structure disappears?
2. **note-09 has a HOLD and a STOP.** Does each pattern keep them as separate, unmissable lines?
3. **note-10 has a warfarin and doxycycline interaction.** Does the orchestrator's brief catch it? Does that show
   up in the checklist?
4. **The chain's gate.** `gate_retries` in the CSV counts how often the code check saved a bad extraction.
5. **Router misroutes.** The summary prints how many notes went to the expected specialist. Does a misroute
   actually cost recall, or is the general prompt good enough?
6. **Small model.** Run once with `--small-model` and once without. The router's classifier and the
   orchestrator's workers use it. Where does the cheap model hurt?

Run each real configuration at least twice. With 10 notes, one or two items of difference is noise.

## Where things are

```
Program.cs                    CLI, runs every pattern on every note, writes results
Domain/Prompts.cs             every system prompt, side by side
Domain/Models.cs              messages passed between workflow steps
Patterns/PromptChainPattern.cs   WorkflowBuilder + AddEdge, code gate with one retry
Patterns/RouterPattern.cs        AddSwitch with AddCase / WithDefault
Patterns/OrchestratorPattern.cs  AddFanOutEdge + AddFanInBarrierEdge, code merge
Patterns/WorkflowParts.cs     small Executor helpers and the in-process runner
Llm/ClientFactory.cs          OpenAI / Azure OpenAI / Anthropic / mock IChatClient
Llm/UsageMeter.cs             DelegatingChatClient that counts calls, tokens, time and cost
Llm/MockChatClient.cs         offline fake model (rule-based, fake token counts)
Eval/Scorer.cs, Report.cs     keyword recall scoring and the summary
data/notes, data/expected.json   the 10 synthetic notes and their expected items
```

Every agent is a `ChatClientAgent` made with `IChatClient.AsAIAgent(instructions, name)`. Each workflow step
wraps one agent call (or plain C#) as an `Executor`, and `InProcessExecution.RunAsync` runs the graph. The usage
meter sits under the agents as chat-client middleware, so token counts are the same however a pattern is wired.

## Known limits

- Built and run here against the mock provider only. The real-provider code compiles, but this sandbox could not
  reach OpenAI, Azure or Anthropic, so the first real run is yours. If a provider call fails, the error is printed
  per note and the other notes still run.
- The Azure path uses the Azure OpenAI v1 endpoint (`/openai/v1/`) with an API key. If your resource only has the
  older versioned API, switch to the `Azure.AI.OpenAI` package or Microsoft Foundry's `AIProjectClient`.
- Recall only. Precision (wrong or invented lines) needs you, or next week's LLM-as-judge.
