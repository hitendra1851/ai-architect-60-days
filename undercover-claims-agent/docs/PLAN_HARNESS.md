# Plan: the agent's harness

Builds what `docs/HARNESS.md` asks for on top of the pilot. Today a Python loop feeds the agent one claim at a time. After this build, one agent runs the queue: it plans a to-do list, hands each claim to a fresh subagent, and carries on when something fails.

## How it fits together

```
uv run -m agent --max-claims 5
        |
   queue agent --------- list_waiting_claims, write_todos, work_claim
        |  work_claim("CLM-1004")              ^
        v                                      | one line: decision and payout, or what went wrong
   claim agent (new for each claim) --- read_claim, list_sections, read_section, decide_claim, pay_claim
        |
     backend (FastAPI + SQLite) <--- dashboard: to-do list, steps, instructions
```

Both agents are LangChain's `create_agent`. The subagent is an ordinary tool, `work_claim`, that builds a second agent with its own messages, so nothing from one claim reaches the next. No new dependency is needed.

**The model organizes and the code guarantees.** The model chooses the order, writes the list and decides claims. Code enforces the cap, the two-failure limit, single payment and the check for missed claims, so none of them depend on the model following its instructions.

### A claim's life

One new status, `left_for_handler`, shown as "Left for a handler". It differs from a referral, which is a decision. This means the agent could not reach one.

| What happens in an attempt | The claim becomes |
|---|---|
| Declined, referred, or approved and paid | `decided` |
| Approved over $1,000 | `waiting_for_signoff` |
| Fails before a decision, first time | `waiting`, to be tried again |
| Fails before a decision, second time | `left_for_handler` |
| Fails after an approval of $1,000 or less, before payment | `decided`: the code pays the approved amount |

### API changes

| Operation | Route | Notes |
|---|---|---|
| `list_sections` | `GET /api/documents` | Contents of the manual and the wording |
| `get_section` | `GET /api/documents/{document}/sections/{number}` | One section |
| `get_policy_wording` | removed | Only the agent used it |
| `get_instructions` | `GET /api/instructions` | Now returns two texts, `queue` and `claim` |
| `start_run` | `POST /api/runs` | Takes the cap |
| `write_todos` | `PUT /api/runs/{run_id}/todos` | Replaces the whole list |
| `finish_run` | `POST /api/runs/{run_id}/finish` | Takes the summary |
| `get_current_run` | `GET /api/runs/current` | The latest run with its list, or null |
| `fail_claim` | `POST /api/claims/{claim_id}/failure` | Takes the reason, and applies the two-failure limit |

`start_claim` changes: it accepts only a waiting claim, and it no longer deletes steps or decisions. A claim's page then shows every attempt.

New tables: `runs`, `todos` and `failures`. A claim's failures are counted from the rows in `failures`, so no existing table changes and existing databases keep working.

## Choices to review

1. **Our own `write_todos` tool, not LangChain's `TodoListMiddleware`.** The ready-made one has three statuses and the brief needs four. It also keeps the list inside the agent, while ours goes straight to the backend, where the dashboard reads it.
2. **LangChain's `ModelRetryMiddleware` for provider errors,** on both agents: up to four retries with growing waits. It replaces the client's own ten retries, so the two don't multiply. Lookups that time out are retried too. Decisions and payments are not repeated blindly: after an error the code reads the claim from the backend and acts on what really happened.
3. **An account problem should not burn through the queue.** A missing key or no credit is not retried. The queue agent uses the same model, so it stops at its next call. At most one claim loses one attempt, and the rest stay waiting.
4. **Claims are worked one at a time.** The brief doesn't ask for speed, and it keeps the to-do list easy to follow.
5. **The manual's contents list names the topics inside each section,** such as "7. Interpretation notes: Unattended belongings, Vehicles, Wild animals". Without them the agent could not tell that section 7 covers a monkey. This avoids building a search.
6. **The instructions teach the method and don't copy the rules.** They say to check the claim history, the required documents and the interpretation notes, and to look the rules up. A change to the manual then needs no change to the instructions.
7. **The finishing check is middleware.** When the queue agent tries to finish, code checks for waiting claims within the cap and for open to-do items. If there are any, it tells the agent and sends it back, up to three times. After that the run ends with an error that names the claims.
8. **A retry of a failed claim does not count toward the cap.** The cap is on different claims.
9. **Recovering from a killed run.** If the process is stopped, its claim stays in progress until the next run starts, which first pays it if it was approved, or records a failure if not. This assumes only one run at a time, which `docs/STATUS.md` will say.
10. **One named claim skips the queue agent.** `uv run -m agent CLM-1001` runs the claim agent directly, with a second attempt if the first fails. It has no to-do list.

### Not in this build

- Reopening a claim left for a handler, or recording a handler's own decision on it. The brief doesn't describe either, and today only a reseed clears it.
- The manual's version number on each decision (manual, section 14).
- Counting a customer's other claims in the queue as part of their history (manual, section 9). One customer has two claims in the queue and no earlier ones, so it changes no result today.
- An accuracy score. As before, `data/evals/` stays closed unless you ask.

## Working method

- A `harness` branch from `pilot`, with one commit or more per phase. Nothing is pushed.
- Tests use temporary databases and a stub model, with retry waits set to zero.
- Python, TypeScript and Playwright checks run at the same time, as `npm run check` already does. No check is dropped or loosened.
- Live runs use a freshly seeded temporary database on spare ports, capped at five claims.

## Phase 1: Sections of the manual and the wording

- `backend/documents.py`: splits both documents at their numbered headings, and lists the topics in bold inside each section.
- `list_sections` and `get_section`, replacing `get_policy_wording` once the agent has moved over in Phase 3.

Why first: it is self-contained, and the claim agent needs it.

- [x] The contents list has the manual's 14 sections and the wording's 12, and section 7 of the manual names "Wild animals"
- [x] Joining the sections back together loses no text from either document
- [x] Manual section 10 returns the $35 meals rule and nothing from section 11
- [x] An unknown document or section returns 404 with a sentence the agent can act on
- [x] A test checks that only these two documents can be read, so `data/evals/` can't be reached
- [x] `npm run check:python` passes

## Phase 2: Runs, to-do lists and failures

- `backend/runs.py`: starting and finishing a run, and its to-do list. Each item has a text and a status: to do, in progress, done or left for a handler.
- `backend/claims.py`: `fail`, the new status and the stricter `start`. A failure is also added to the claim's steps.

Why before the agent: as in the pilot, the rules exist before a model can break them.

- [x] A to-do list is stored, replaced in full by the next write, and returned in order by `get_current_run`
- [x] `get_current_run` returns null before the first run, and the latest run after two
- [x] A first failure returns the claim to `waiting` and a second moves it to `left_for_handler`
- [x] Steps from both attempts remain on the claim, with each failure and its reason
- [x] A claim with a decision can't be failed or started again, and a claim left for a handler can't be started
- [x] Two failures sent at once for one attempt count once
- [x] The pilot's tests for payments and sign-off pass unchanged
- [x] A database created by the pilot opens and works, and a reseed clears the new tables
- [x] `npm run check:python` passes

## Phase 3: The claim agent

- `agent/claim.py`: `run(claim_id, thread_id)` with five tools: read the claim, list the sections, read a section, decide and pay.
- `backend/instructions/claim.md`: rewritten from the wording and the manual.
- `settle`: runs after every attempt, whatever happened. It reads the claim, then pays an unpaid approval or records a failure.
- The model defaults to `deepseek/deepseek-v4.1-flash` with low reasoning effort and a two-minute timeout. `MODEL_NAME` still overrides it.
- Steps name each section read, such as "Read the claims manual: 9. Repeat claims".

Why before the queue agent: a claim has to end in a known state every time before a longer run can rely on it.

- [x] Stub: a claim is worked using sections, approved and paid, and its steps name each section
- [x] Stub: a model error that clears is retried and the claim is decided
- [x] Stub: a lasting model error, a run that ends with no decision and a run that hits its step limit each count as one failure, and none leaves the claim in progress
- [x] Stub: a crash between approval and payment ends with exactly one payment of the approved amount
- [x] Stub: a payment that succeeds but whose reply is lost is not made twice
- [x] Stub: tool arguments in the wrong form go back to the model to correct
- [x] A test checks that the agent has exactly the five tools
- [x] Tests check the default model, its reasoning effort and `MODEL_NAME`
- [x] The whole wording is no longer served or given to the agent
- [x] Real model: one claim finishes on a temporary database, and its steps show sections read from both documents
- [x] `npm run check:python` passes

## Phase 4: The queue agent

- `agent/queue.py`: the queue agent with its three tools, the cap and the finishing check.
- `backend/instructions/queue.md`: how to plan, keep the list, retry and summarize.
- `agent/__main__.py`: `uv run -m agent` for the whole queue, `--max-claims 5` for a trial, and a claim id for one claim. It prints progress and the summary, and returns an error if the run stopped early or missed a claim. A claim left for a handler is not an error.

- [x] Stub: one run works several claims in an order the model chose, not queue order
- [x] Stub: with a cap of two, a request for a third claim is refused and that claim stays waiting
- [x] Stub: a failed claim does not stop the run. It goes back in the queue, is tried again and is decided
- [x] Stub: a claim that fails twice is left for a handler and the run finishes
- [x] Stub: an agent that tries to finish with a claim missed is sent back and works it. One that keeps trying ends with an error naming the claim
- [x] Stub: an agent that tries to finish with an open to-do item is sent back
- [x] Stub: each subagent starts with only its own claim in its messages, and the queue agent receives one line per claim
- [x] Stub: if the queue agent's own model fails for good, the run is marked finished, no claim is in progress and the command returns an error
- [x] Stub: a claim left in progress by a killed run is recovered when the next run starts
- [x] `npm run check:python` passes

## Phase 5: The dashboard

- **Queue page:** a panel for the current run, with its to-do list, how many items are done and the summary once it finishes. It refreshes every two seconds, like the rest of the page. "Left for a handler" joins the status counts, in Raspberry.
- **Claim page:** the sections read appear in the steps. "Policy section" becomes "Section relied on", since it may now be the manual's.
- **Instructions page:** two parts, "Running the queue" and "Working a claim", still read only.

- [x] Each of the four to-do statuses shows in words as well as color
- [x] Before the first run the queue page has no empty panel
- [x] The count for each status is right, including claims left for a handler
- [x] A claim that failed once shows both attempts and the reason
- [x] Playwright: the to-do list fills in and is ticked off without a reload, and both sets of instructions show
- [x] Screenshots in light and dark mode, at desktop and laptop widths, match `docs/BRAND.md` with nothing overlapping or cut off
- [x] `npm run check:ts` and `npm run e2e` pass

## Phase 6: Live trial and handover

- A run of five claims with the default model, watched in the dashboard.
- `docs/SPEC.md`: the manual moves out of "Not for now" and into the rules, with the new status and the run.
- `docs/TECH_STACK.md`: the two agents and the new default model. The stray "add f" at the end of the `agent/` line goes too.
- `docs/STATUS.md`: what is built, the commands and the known gaps.

- [x] Real model: `uv run -m agent --max-claims 5` works five claims with no help and ends with a summary. The other 20 stay waiting
- [x] During that run, screenshots show the to-do list filling in and being ticked off, and sections appearing on a claim
- [x] Afterwards no claim is in progress, no claim has two payments and nothing over $1,000 is paid without sign-off
- [x] The number of model calls, the time and the cost of the run are reported: 54 calls, 142 seconds and $0.013
- [x] The commands in `docs/STATUS.md` work as written on Windows
- [x] `npm run check` passes
