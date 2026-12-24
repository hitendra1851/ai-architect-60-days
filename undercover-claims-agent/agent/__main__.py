"""Run the agent: uv run -m agent for the queue, or name a claim to work one."""

import argparse
import io
import sys
from typing import Any
from uuid import uuid4

from agent import main as agent


def waiting() -> list[str]:
    """Return the claims waiting in the queue, in order."""
    with agent.backend() as client:
        queue = client.get("/api/claims").raise_for_status().json()
    return [claim["claim_id"] for claim in queue if claim["status"] == "waiting"]


def report(claim: dict[str, Any]) -> str:
    """Sum up a run in one line."""
    if claim["status"] == "in_progress":
        return f"{claim['claim_id']}: stopped before it was finished"
    decision = claim["decision"]
    line = f"{claim['claim_id']}: {decision['decision']}"
    if decision["decision"] == "approve":
        paid = "paid" if claim["payment"] else "waiting for sign-off"
        line += f" ${decision['payout']:,.2f}, {paid}"
    return f"{line}\n  {decision['reason']} ({decision['policy_section']})"


def main(args: list[str]) -> int:
    """Work the claims and return 1 if any was left unfinished."""
    parser = argparse.ArgumentParser(prog="agent")
    parser.add_argument("claim_id", nargs="?")
    claim_id = parser.parse_args(args).claim_id
    unfinished = 0
    for each in [claim_id] if claim_id else waiting():
        print(f"{each}: working", flush=True)
        claim = agent.run(each, str(uuid4()))
        unfinished += claim["status"] == "in_progress"
        print(report(claim), flush=True)
    return 1 if unfinished else 0


if __name__ == "__main__":
    # Windows writes redirected output in a code page that lacks some characters.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
