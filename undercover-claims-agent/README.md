# UnderCover claims agent

An AI agent that works a queue of travel insurance claims: it reads each claim and the policy wording, approves, declines or refers it, and pays small approvals. A payout over $1,000 waits for a person to sign it off.

![One claim going through the harness](images/agent-run.gif)

Read the write-up: [AI Agent Harness: How I Built a Claims Agent With a Hard Payment Limit](article.md)

## Where things are

- `backend/`: FastAPI and SQLite. The rules are in `backend/claims.py`, and the agent's instructions are in `backend/instructions.md`
- `agent/`: the agent, on LangChain's `create_agent`, with four tools
- `dashboard/`: the queue, each claim with the agent's steps, and sign-off, in React and TypeScript
- `docs/PLAN.md`: the plan it was built from, with its success criteria

## Run it

You need uv, Node 24.15 or later, and an OpenRouter key.

```
uv sync
npm install
cp .env.example .env       # then add your key
npm run dev                # http://localhost:5173
uv run -m agent CLM-1001   # in a second terminal: work one claim
uv run -m agent            # work the whole queue
npm run check              # run every check
```

## Known gaps

The agent's accuracy hasn't been measured yet, and there is no sign-in.

## Credit

UnderCover is the project in Ed Donner's course "AI FDE: The Forward Deployed Engineer & Agentic AI Architect". The brief, the starting skeleton and everything in `data/` come from [the course repo](https://github.com/ed-donner/undercover), and they are not covered by this repo's license. The plan refers to some documents that are only there. The company, customers and claims are fictional.
