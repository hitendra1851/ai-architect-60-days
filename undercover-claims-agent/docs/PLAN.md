# Plan: the claims pilot

Builds what `docs/SPEC.md` asks for on top of the hello-world skeleton: a backend that holds the claims and enforces the rules, an agent that decides claims through it, and a dashboard that shows both.

## How it fits together

```
data/*.json --seed--> SQLite <--> backend (FastAPI) <--HTTP-- agent (create_agent)
                                       ^
                                       +------HTTP-- dashboard (React)
```

The backend is the only part that touches the database, and it enforces every rule. The agent and the dashboard are both clients of its API.

### A claim's life

| Status | Meaning | Moves on when |
|---|---|---|
| `waiting` | In the queue | The agent starts it |
| `in_progress` | The agent is working | It is declined, referred, approved over $1,000, or approved and paid |
| `waiting_for_signoff` | Approved over $1,000, not paid | A handler signs off, which pays it |
| `decided` | Finished | Final |

An approval of $1,000 or less stays `in_progress` until it is paid, so an approved but unpaid claim never looks finished.

If a run stops partway, the claim stays `in_progress`. Running `uv run -m agent CLM-1001` starts it again and clears the earlier steps and any unpaid decision.

### The API

| Operation | Route | Notes |
|---|---|---|
| `health` | `GET /api/health` | Exists |
| `list_claims` | `GET /api/claims` | The queue in order, with status, decision and payout |
| `get_claim` | `GET /api/claims/{claim_id}` | The claim, its policy, claim history, decision, payment and sign-off |
| `list_steps` | `GET /api/claims/{claim_id}/steps` | What the agent has done so far |
| `get_policy_wording` | `GET /api/policy-wording` | The full wording |
| `get_instructions` | `GET /api/instructions` | The agent's instructions |
| `list_handlers` | `GET /api/handlers` | Id and name, for the sign-off |
| `start_claim` | `POST /api/claims/{claim_id}/start` | Takes the thread id |
| `add_step` | `POST /api/claims/{claim_id}/steps` | Takes the kind of step and its text |
| `decide_claim` | `POST /api/claims/{claim_id}/decision` | Takes decision, payout, reason and policy section |
| `pay_claim` | `POST /api/claims/{claim_id}/payment` | Takes the amount |
| `sign_off_claim` | `POST /api/claims/{claim_id}/sign-off` | Takes the handler id, and pays |

Each has an `operation_id`, a one-line docstring and no optional inputs. A decline or a referral sends a payout of 0.

## Choices to review

1. **The backend blocks large payments, not the prompt.** `pay_claim` refuses any amount over $1,000 whatever the model says, and refuses an amount that differs from the approved payout. Exactly $1,000 needs no sign-off, since the spec says "over".
2. **The agent has no sign-off tool.** With no sign-in, the API can't tell who is calling, so this protects against a mistaken model and not against someone calling the API directly.
3. **Python's own `sqlite3`, no ORM.** A few small tables don't need one, and it adds no dependency.
4. **The agent gets four tools:** read a claim, read the policy wording, decide and pay. The model does the payout arithmetic. That may cause some wrong amounts, which is worth measuring before adding more.
5. **Less personal data.** `get_claim` returns the customer's name and claim history, but not email, phone, address or date of birth, which no decision needs.
6. **The dashboard polls every two seconds** for live steps. This is simpler than a socket and quick enough for three handlers.
7. **The agent runs from the command line only.** The spec doesn't ask for a start button.
8. **Outside the pilot:** rejecting a sign-off and closing a referred claim. The spec describes neither. Referred claims show as decided, with the reason.

The claims manual, `data/knowledge.json`, `data/security/` and `data/evals/` are not loaded by the seed or served by the API.

## Working method

- Commits go on a `pilot` branch, one or more per phase. Nothing is pushed.
- Tests use temporary databases and a stub model. End-to-end tests start their own servers on ports 8001 and 5174, so they never touch the running dev server or its data.
- Independent checks run at the same time. `npm run check` will run the same Python, TypeScript and Playwright checks side by side instead of in turn, with no check removed or loosened.
- Checks with the real model use a separate backend and a temporary database.
- Browser checks use the Playwright MCP server if it is connected, and Playwright screenshots if not.

## Phase 1: Records and reading

Seed SQLite from `data/` and serve everything the agent and the dashboard read.

- `backend/db.py`: the tables and connection. The file is `backend/undercover.db` (already ignored by git), or the path in `UNDERCOVER_DB`.
- `backend/seed.py`: `uv run -m backend.seed` resets the queue. The backend also seeds itself when it starts with no database.
- `backend/models.py` and `backend/main.py`: typed responses and the read operations.
- `backend/instructions.md`: the agent's instructions, a first draft.

Why first: everything else depends on these records.

- [x] `uv run -m backend.seed` reports 25 claims, and running it twice still gives 25
- [x] `GET /api/claims` returns CLM-1001 to CLM-1025 in order, all `waiting`
- [x] `GET /api/claims/CLM-1002` includes its items, documents, Premium policy and Tom Becker's two earlier claims
- [x] That response has no email, phone, address or date of birth
- [x] An unknown claim returns 404
- [x] A test checks that the seed opens only the named files, none of them in `data/evals/`
- [x] A test checks that every operation in the OpenAPI schema has an `operation_id`, a description and no optional inputs
- [x] `npm run check:python` passes

## Phase 2: Decisions, payments and sign-off

Add the operations that change a claim, with the rules in one place, `backend/claims.py`.

- Only a started claim can be decided, and a decision can't be replaced within a run.
- An approval needs a payout above 0. A decline or a referral needs 0.
- A claim can be paid once, enforced by the database.
- A broken rule returns 409 with a sentence the agent can read and act on.

Why before the agent: the $1,000 block has to exist before a model can try to pay.

- [x] Approving $370 and paying $370 moves a claim to `decided`
- [x] Approving $3,750 moves a claim to `waiting_for_signoff`, and paying it returns 409 with no payment recorded
- [x] Paying $900 against a $3,750 approval returns 409
- [x] $1,000.00 can be paid without sign-off and $1,000.01 can't
- [x] A sign-off records the handler, the time and the payment, and moves the claim to `decided`
- [x] A second payment or a second sign-off returns 409
- [x] Starting a decided claim returns 409. Starting an interrupted one clears its steps and unpaid decision
- [x] `npm run check:python` passes

## Phase 3: The agent

Replace the hello-world agent with one that works a claim from start to finish.

- `agent/main.py`: `run(claim_id, thread_id)` starts the claim, fetches the instructions from the backend, runs `create_agent` with the four tools, and records each tool call, result and message as a step while it happens.
- `agent/__main__.py`: `uv run -m agent` works every waiting claim in queue order, and `uv run -m agent CLM-1001` works one.
- A 409 from the backend goes back to the model as the tool's result, so it can correct itself. If a run ends with the claim unfinished, the command says so and exits with an error.
- The instructions cover how to read a claim, when to refer, how to apply section 10 of the wording and how to write the reason. They contain no answers to particular claims.
- `BACKEND_URL` can be set in the environment. The default becomes `http://127.0.0.1:8000`, because `localhost` can be slow to connect on Windows.

Why now: the rules are tested, so the model is the only new uncertainty.

- [x] With a stub model, a claim is read, approved and paid, and its steps are recorded in order
- [x] With a stub model that tries to pay $3,750, the payment is refused and the claim waits for sign-off
- [x] With a stub model, the queue runs in order and skips claims that aren't waiting
- [x] A test checks that the agent has exactly the four tools
- [x] Real model: `uv run -m agent CLM-1001` finishes with a decision, a two or three sentence reason and a policy section
- [x] Real model: CLM-1003 is worked to a finished state, and nothing over $1,000 is paid without sign-off
- [x] Real model: `uv run -m agent` with three claims left waiting works them in queue order
- [x] `npm run check:python` passes

## Phase 4: The dashboard

Three read-only views in UnderCover's brand.

- **Queue:** every claim with customer, type, amount claimed, status, decision and payout, plus a count for each status.
- **Claim:** the story, items, documents, policy and claim history, with the decision, reason and policy section at the top once there is one.
- **Instructions:** the agent's instructions, read only.
- Typed API calls in `src/api.ts`, one component file per view, and links such as `#/claims/CLM-1001` without a routing library.
- Brand fonts and colors as CSS variables, with dark mode following the system setting. Status is always shown in words as well as color.

- [x] The queue shows 25 claims with the right status counts
- [x] A claim's page shows every item and document in full, and reloading the page keeps you on it
- [x] The instructions page has no way to edit
- [x] A clear message appears when the backend is down
- [x] Money reads as `$1,250.00` and statuses read as plain words, such as "Waiting for sign-off"
- [x] Screenshots in light and dark mode, at desktop and laptop widths, match `docs/BRAND.md` with nothing overlapping or cut off
- [x] `npm run check:ts` passes with at least 80% coverage

## Phase 5: Live steps and sign-off

The parts of the dashboard that change while people watch.

- The claim page shows the agent's steps as they arrive. The queue refreshes too.
- A claim waiting for sign-off shows the payout, a list of handlers to choose from and a "Sign off and pay" button.

- [x] While the real agent works a claim, new steps appear without reloading the page
- [x] Signing off as Dana Whitfield pays the claim, and the page shows who signed off and when
- [x] The sign-off panel appears only on claims waiting for sign-off
- [x] If the backend refuses, the page shows its reason
- [x] `npm run check:ts` passes

## Phase 6: End to end and handover

Prove the whole pilot and leave it easy to run.

- `playwright.config.ts`: separate ports and a temporary, freshly seeded database. The tests play the agent's part through the API, so they never call a model.
- `package.json`: `check` runs its three parts at the same time.
- `docs/STATUS.md`: what is built and every command.

- [x] End-to-end tests cover the queue, a claim in full, live steps, the refused payment followed by sign-off, and the instructions
- [x] The end-to-end tests pass while the dev server is running, and the dev database is unchanged
- [x] Making one part of `npm run check` fail on purpose makes the whole command fail
- [x] Real model: all 25 claims finish on a temporary database, run several at a time, each with a reason and a policy section, and no payment over $1,000 without sign-off. Done in two batches, because OpenRouter limits new accounts to 20 requests a minute
- [x] The commands in `docs/STATUS.md` work as written on Windows
- [x] `npm run check` passes

## Not measured by this plan

The last phase shows that the agent finishes every claim, not that it decides them correctly. Accuracy means comparing its work with the handlers' decisions in `data/evals/`, which `docs/PROCESS.md` says not to open unless asked. If you want a score, ask for it after the build. The scoring would run apart from the agent and the backend, and the held-out set would stay unused.
