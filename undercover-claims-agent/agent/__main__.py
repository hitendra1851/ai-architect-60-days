"""Run the agent: uv run -m agent for the queue, or name a claim to work one."""

import argparse
import io
import os
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from uuid import uuid4

import httpx

from agent import claim as claim_agent
from agent import queue, shared


def work_one(claim_id: str) -> int:
    """Work one claim, trying again if it fails, and return 1 if it can't be worked."""
    with shared.backend() as client:
        found = client.get(f"/api/claims/{claim_id}")
        if found.is_client_error:
            print(found.json()["detail"])
            return 1
        claim = claim_agent.settle(client, claim_id, "The run was interrupted.")
    if claim["status"] != "waiting":
        print(f"{claim_agent.report(claim)}. There is nothing to work.")
        return 1
    while claim["status"] == "waiting":
        print(f"{claim_id}: working", flush=True)
        claim = claim_agent.run(claim_id, str(uuid4()))
        print(claim_agent.report(claim), flush=True)
    return 0


def work_queue(max_claims: int | None) -> int:
    """Work the queue and return 1 if the run did not finish properly."""
    result = queue.run(max_claims)
    print(f"\n{result.summary}")
    return 1 if result.stopped_early or result.missed or result.wrong_items else 0


def interruptible(work: Callable[[], int]) -> int:
    """Do the work so that Ctrl+C stops it at the next step, with its claim settled.

    Windows only delivers Ctrl+C to a main thread that isn't blocked, so this one polls.
    """
    shared.stopping.clear()
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(work)
        while not future.done():
            try:
                wait([future], timeout=0.2)
            except KeyboardInterrupt:
                shared.stopping.set()
                print("Stopping after this step.", flush=True)
        return future.result()


def positive(value: str) -> int:
    """Read a number of claims, which must be at least 1."""
    if int(value) < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return int(value)


def main(args: list[str]) -> int:
    """Read the command and run the agent."""
    parser = argparse.ArgumentParser(prog="agent")
    parser.add_argument("claim_id", nargs="?", help="work this claim only")
    parser.add_argument(
        "--max-claims", type=positive, help="the most claims to work, for a trial"
    )
    options = parser.parse_args(args)
    if options.claim_id and options.max_claims:
        parser.error("--max-claims is for a run of the queue, not for one claim")
    if not os.getenv("OPENROUTER_API_KEY"):
        print("OPENROUTER_API_KEY is missing. Add your OpenRouter key to .env.")
        return 1
    try:
        with shared.backend() as client:
            client.get("/api/health").raise_for_status()
        if options.claim_id:
            return interruptible(lambda: work_one(options.claim_id))
        return interruptible(lambda: work_queue(options.max_claims))
    except (httpx.HTTPError, shared.StoppedError) as error:
        print(shared.explain(error))
    except Exception as error:
        if not shared.account_problem(error):
            raise
        print(shared.explain(error))
    return 1


if __name__ == "__main__":
    # Windows writes redirected output in a code page that lacks some characters.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
