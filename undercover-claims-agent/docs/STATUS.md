# Status

The claims pilot is built, from `docs/PLAN.md`, and so is the agent's harness, from `docs/PLAN_HARNESS.md`, with the fixes in `docs/HUMAN_REVIEW_HARNESS.md`.

- `backend/`: the records in SQLite, seeded from `data/`, and the API. It enforces the rules in `backend/claims.py`: a payout over $1,000 is only paid by a handler's sign-off, a claim is decided and paid once, and a claim that fails twice is left for a handler. It serves the claims manual and the policy wording by section, and stores each run with its to-do list. The agent's instructions are in `backend/instructions/`.
- `agent/`: the UnderCover Agent. `agent/queue.py` plans a run, keeps the to-do list and hands out claims. `agent/claim.py` works one claim from a clean start, and leaves it in a known state however the attempt ends. A backend timeout is tried again, an account problem doesn't count against a claim, and the to-do list is checked against the claims before a run finishes.
- `dashboard/`: the queue with the current run's to-do list and summary, each claim in full with the agent's steps as they happen, sign-off, and the agent's instructions.
- `e2e/`: Playwright tests, on ports and a database of their own.

## Commands

- `npm run dev`: start the backend and the dashboard, at http://localhost:5173
- `uv run -m agent`: work every waiting claim in one run, with the backend running
- `uv run -m agent --max-claims 5`: a trial run on at most five claims
- `uv run -m agent CLM-1001`: work one waiting or interrupted claim
- `uv run -m backend.seed`: reset the queue and clear the runs
- `npm run check`: run every check

Ctrl+C stops the agent at its next step. The claim in hand counts as one failed attempt.

Run the agent once at a time. A new run treats any claim still in progress as interrupted.

The agent needs `OPENROUTER_API_KEY` in `.env`. `MODEL_NAME` changes the model. `BACKEND_URL` and `UNDERCOVER_DB` change the backend's address and database file.

## Known gaps

- The agent's accuracy hasn't been measured against the handlers' decisions.
- With no sign-in, anyone who can reach the API can sign off a claim.
- A claim left for a handler can't be reopened or decided in the dashboard. Only a reseed clears it.
- If a run is killed outright, such as by closing the terminal, its claim stays in progress until the agent is next run.
- The agent reads about 8 to 13 of the 26 sections for a claim. Shorter instructions did not reduce it.
- The largest live run so far is five claims.
- The claims manual asks for its version number on each decision, and counts a customer's other claims in the queue toward repeat claims. Neither is built.
