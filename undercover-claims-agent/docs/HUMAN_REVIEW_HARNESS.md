# Review: the agent's harness

A review of `agent/`, and the parts of `backend/` it relies on, against `docs/HARNESS.md` and `docs/CODE_STANDARDS.md`. Drafted by the coding agent for a person to edit and approve. Items are ticked off as they are built.

To go ahead, change what you disagree with, then ask: "Please implement docs/HUMAN_REVIEW_HARNESS.md".

## Verdict

The design is sound and the money rules hold. No probe led to a claim being decided twice, paid twice, or paid over $1,000 without sign-off. The weak spot is the brief's fifth point, "Problems are put right automatically". Model errors are handled well, but one slow reply from our own backend stops the whole run, and an account problem can use up a claim's two attempts.

Each problem in items 1 to 5 was reproduced with a stub model and a temporary database, unless it says "from reading the code". The existing 80 Python tests pass, so none of them catches these.

## Fix first

### 1. One backend timeout stops the run

Where: `agent/claim.py:204`, `agent/claim.py:182`, `agent/queue.py:73-107`

| One timeout on | Result today |
|---|---|
| Starting a claim, when only the reply is lost | Run stops, claim stuck in progress |
| Recording a failed attempt | Run stops, claim stuck in progress |
| Saving the to-do list | Run stops |
| Listing the waiting claims | Run stops |

A stuck claim stays that way until the agent is next run. The brief says neither should happen.

Change:

- Retry `list_waiting_claims` and `write_todos` with `ToolRetryMiddleware`, as the claim agent's lookups already are. Both are safe to repeat.
- Retry `settle` as a whole. It reads the claim first, so repeating it cannot pay or fail a claim twice.
- Settle the claim when starting it times out too. `report` must then cope with a waiting claim that has no failures.
- If a claim still can't be settled, report that in one line and carry on. Before a run finishes, settle anything it left in progress.

Done when:

- [x] Tests lose one request, and separately one reply, at each of the four points. The run finishes, both claims are decided and none is in progress
- [x] A lost reply when recording a failure counts one failure, not two
- [x] A claim whose settling keeps failing does not stop the next claim from being worked

### 2. An account problem uses up a claim's attempts

Where: `agent/claim.py:211-216`, `agent/__main__.py:12`, `agent/queue.py:95-107`

- With no `OPENROUTER_API_KEY`, `uv run -m agent CLM-1001` fails the claim twice in a row, leaves it for a handler and exits with 0. Only a reseed brings it back.
- With no credit, running that command twice does the same.
- If the queue agent asks for several claims in one message, each of them loses an attempt. The plan promised at most one claim would.

Nothing was wrong with these claims, so they should not count as failures.

Change:

- Check for the key before any claim is started.
- On a 401, 402 or 404, put the claim back without counting a failure. This needs one new backend operation, `release_claim`, which accepts only a claim in progress with no decision.
- After an account problem, `work_claim` refuses any more claims in that run.

Done when:

- [x] With no key, both commands say so in one sentence and exit with 1, and no claim changes
- [x] After a 401, 402 or 404, the claim is waiting with no failures, however many times it is run
- [x] Three claims requested in one message with no credit lead to one model call by a claim agent, and no failures
- [x] `release_claim` refuses a claim that is not in progress or has a decision

### 3. The to-do list can be missing or wrong

Where: `agent/queue.py:112-121`, `agent/queue.py:131`

The finishing check looks only for open items. All of these end as a successful run:

- The agent never writes a list, so the dashboard panel stays empty.
- An item says done when its claim was left for a handler.
- An item is still in progress after three reminders.

Change:

- `work_claim` refuses a claim that no to-do item names, so the plan comes first.
- The finishing check compares each worked claim's item with the claim's real status, and tells the agent which are wrong.
- After the last reminder, a list that is still wrong ends the run with an error, as a missed claim does.

Done when:

- [x] A claim is refused until a to-do item names it
- [x] An agent whose list disagrees with a claim's status is sent back, and told which item
- [x] A list still wrong after three reminders gives exit code 1 and a summary that names the items

## Fix next

### 4. A slip by the model costs a whole attempt

Where: `agent/claim.py:148-174`, `agent/queue.py:160`

If the model sends a tool call as broken JSON, or replies before deciding, the attempt ends and counts as a failure. Two slips leave a good claim for a handler. The queue agent can also finish with a blank summary.

Change: give the claim agent the finishing check the queue agent already has, "You have not decided this claim", with the same limit on reminders. Treat a blank summary as unfinished.

Done when:

- [x] After one broken tool call, or one early reply, the claim is decided with no failure recorded
- [x] An agent that never decides still ends as one failure
- [x] A blank summary sends the queue agent back

### 5. Stopping a run, and errors people can read

Where: `agent/queue.py:181-193`, `agent/__main__.py`

- Ctrl+C leaves the claim in progress and the dashboard saying the run is still going.
- With the backend off, both commands end in a long `ConnectError` traceback. So does a claim worked by name when there is no credit.
- A stopped run's summary names a Python class, such as "Error: APIStatusError", which means nothing to a handler.
- `uv run -m agent CLM-1001 --max-claims 5` silently ignores the cap.

Change: on Ctrl+C, settle the claim, finish the run and exit with 1. Turn the common errors into one plain sentence: backend not running, key refused, no credit, unknown model, provider unavailable. Refuse a claim id together with a cap.

Done when:

- [x] After Ctrl+C no claim is in progress and the run is marked finished
- [x] Each of those five errors prints one sentence and no traceback
- [x] A claim id with `--max-claims` is refused

### 6. The instructions spell out steps instead of the goal

Where: `backend/instructions/claim.md`, `backend/instructions/queue.md`

This is a judgment from reading them, not a reproduced failure.

`claim.md` has a ten-step procedure that largely repeats section 4 of the manual. Several steps tell the agent to open a particular section, which probably adds to it reading 10 to 12 of 26 sections a claim. It also repeats the $1,000 limit, which is in the manual and enforced by the backend, so a change to the limit would have to be made in three places.

Change: state the goal, what each document is for, what a good decision and reason look like, and when to refer. Let the agent choose what to look up. In `queue.md`, drop whatever items 1 to 4 now make the code guarantee. Write both from the wording and the manual only.

Done when:

- [ ] Not met for `claim.md`, which keeps its old text: both files are shorter, and neither copies a rule or an amount from the manual
- [x] On the default model, five claims from a fresh temporary database are worked with the old and the new instructions. The decisions, payouts and sections read are reported side by side, and any changed decision is explained
- [x] Sections read per claim go down. If they don't, or a decision gets worse, keep the old text and say so

**Result.** The decisions and payouts were the same, but the new `claim.md` did not cut the reading, so the old one stays. `queue.md` is the new, shorter text.

| Claim | Both decisions | Sections read, old | Sections read, new |
|---|---|---|---|
| CLM-1001 | Approve $420.00 | 8 | 8 |
| CLM-1008 | Approve $2,240.00 | 10 | 8 |
| CLM-1010 | Decline | 13 | 13 |
| CLM-1011 | Approve $1,150.00 | 10 | 12 |
| CLM-1018 | Refer | 10 | 13 |
| Total | | 51 | 54 |

The review's guess was wrong: about eight sections, such as plan limits, exclusions, required documents and the payout order, bear on almost every claim. The new text also led to the repeat claims section being read for two claims rather than three. This is one run of each, so small differences mean little.

The last trial of five claims cost $0.013, so both together should cost about three cents.

## Tidy up

### 7. Code and tests

From reading the code, except the first, which the coverage report shows.

- `agent/shared.py:54` decides whether to retry a real provider error, and no test runs it, because the stub's errors are a different type. A check against a local fake provider showed it is right today for 400 to 503. Keep that as a test.
- `agent/claim.py` does four jobs in 233 lines. Move the wording of steps (`steps`, `describe_call`, `spoken`, `dollars`) to `agent/steps.py`.
- `steps` recognizes a section by its text starting with "From the ". Use the tool's name, which the message already carries.
- `settle` records "Paid the approved…" before checking that the payment was accepted. Swap the two.
- Low reasoning effort is dropped whenever `MODEL_NAME` is set, even to the default model. Decide it from the model's name.

Done when:

- [x] A test covers the real client's errors for 401, 402, 404, 429 and 503 without calling a model
- [x] The existing tests pass, with only their imports changed for the move
- [x] `npm run check` passes and `docs/STATUS.md` is up to date

## Not tested yet

- **A full queue.** The largest live run is five claims. The agent resends its whole to-do list with each update and keeps every copy, so a run of 25 costs more per claim than a run of five. After items 1 to 5, try 10 claims before all 25.
- **Accuracy.** No decision has been compared with the handlers' answers. `data/evals/` stays closed unless you ask.

## Your decisions

Each has a recommendation, which is what gets built if you change nothing.

1. **Should an account problem count as a failed attempt?** Recommended: no, as in item 2. The brief says only that a claim that fails twice is left for a handler.
2. **Should an interrupted claim count as one?** Recommended: yes, as today. It stops a claim that crashes the agent from being tried forever.
3. **Should code tick off the to-do list itself?** Recommended: no. The brief asks for the agent to keep it, so item 3 has code check it instead.

## Order of work

Items 1 to 5 in order, then 7, then 6, so the new instructions are tried on finished code. One commit each, on the `harness` branch, following `docs/PROCESS.md`.
