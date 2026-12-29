# UnderCover claims agent

An AI agent that works a queue of travel insurance claims. One agent plans the run and keeps a to-do list. It hands each claim to a fresh helper, which looks up the rules it needs, approves, declines or refers the claim, and pays small approvals. A payout over $1,000 waits for a person to sign it off.

![One claim going through the harness](images/agent-run.gif)

The first version, shown above, had one agent and four tools: [AI Agent Harness: How I Built a Claims Agent With a Hard Payment Limit](article.md)

What broke on the way to this version: [Every Test Passed. One Lost Reply Still Stopped My AI Agent.](article-harness.md)

## Where things are

- `backend/`: FastAPI and SQLite. The rules are in `backend/claims.py`, and the agents' instructions are in `backend/instructions/`
- `agent/`: `agent/queue.py` plans a run and hands out claims, and `agent/claim.py` works one claim. Both are built on LangChain's `create_agent`
- `dashboard/`: the queue with the run's to-do list, each claim with the agent's steps, and sign-off, in React and TypeScript
- `docs/`: the plans for both versions, a review of the second one with its results, and the current status

## Run it

You need uv, Node 24.15 or later, and an OpenRouter key.

```
uv sync
npm install
cp .env.example .env            # then add your key
npm run dev                     # http://localhost:5173
uv run -m agent --max-claims 5  # in a second terminal: a trial of five claims
uv run -m agent                 # work the whole queue
uv run -m agent CLM-1001        # work one claim
npm run check                   # run every check
```

## Known gaps

The agent's accuracy hasn't been measured yet, the longest run on a real model is five claims, and there is no sign-in.

## Credit

UnderCover is the project in Ed Donner's course "AI FDE: The Forward Deployed Engineer & Agentic AI Architect". The brief, the starting skeleton and everything in `data/` come from [the course repo](https://github.com/ed-donner/undercover), and they are not covered by this repo's license. The plan refers to some documents that are only there. The company, customers and claims are fictional.
