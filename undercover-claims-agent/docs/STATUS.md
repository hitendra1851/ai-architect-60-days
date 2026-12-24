# Status

The claims pilot is built, from `docs/PLAN.md`.

- `backend/`: the records in SQLite, seeded from `data/`, and the API. It enforces the rules in `backend/claims.py`: a payout over $1,000 is only paid by a handler's sign-off. The agent's instructions are in `backend/instructions.md`.
- `agent/`: the UnderCover Agent. It has four tools, for reading the claim and the policy wording, deciding and paying, and it records its steps.
- `dashboard/`: the queue, each claim in full with the agent's steps as they happen, sign-off, and the agent's instructions.
- `e2e/`: Playwright tests, on ports and a database of their own.

## Commands

- `npm run dev`: start the backend and the dashboard, at http://localhost:5173
- `uv run -m agent`: work every waiting claim in queue order, with the backend running
- `uv run -m agent CLM-1001`: work one claim, or start an interrupted one again
- `uv run -m backend.seed`: reset the queue
- `npm run check`: run every check

The agent needs `OPENROUTER_API_KEY` in `.env`. `MODEL_NAME` changes the model. `BACKEND_URL` and `UNDERCOVER_DB` change the backend's address and database file.

## Known gaps

- The agent's accuracy hasn't been measured against the handlers' decisions.
- With no sign-in, anyone who can reach the API can sign off a claim.
- A run that fails partway leaves its claim in progress until you run that claim again.
