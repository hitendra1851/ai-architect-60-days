"""The queue agent, which plans a run and hands each claim to a claim agent."""

from contextlib import suppress
from dataclasses import dataclass, field
from threading import Lock
from typing import Any, Literal, TypedDict
from uuid import uuid4

import httpx
from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool, tool

from agent import claim as claim_agent
from agent import shared, steps

STEPS_TO_PLAN = 60
STEPS_PER_CLAIM = 20
FINISHED = {
    "decided": "done",
    "waiting_for_signoff": "done",
    "left_for_handler": "left_for_handler",
}


class Todo(TypedDict):
    """One item on the to-do list."""

    text: str
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


@dataclass
class QueueRun:
    """One run of the queue: its cap, and what it has worked and planned so far."""

    client: httpx.Client
    run_id: int
    max_claims: int
    worked: set[str] = field(default_factory=set)
    todos: list[Todo] = field(default_factory=list)
    stopped: bool = False
    lock: Lock = field(default_factory=Lock)

    def room(self) -> int:
        """Return how many more claims this run may start."""
        return self.max_claims - len(self.worked)

    def missed(self) -> list[str]:
        """Return the claims within the cap that are not finished."""
        ids = [c["claim_id"] for c in claims(self.client, "waiting", "in_progress")]
        new = [claim_id for claim_id in ids if claim_id not in self.worked]
        return [i for i in ids if i in self.worked] + new[: self.room()]

    def item(self, claim_id: str) -> Todo | None:
        """Return the to-do item that names a claim."""
        return next((todo for todo in self.todos if claim_id in todo["text"]), None)

    def wrong_items(self) -> list[str]:
        """Say which to-do items are open or don't match where their claim stands."""
        wrong = [
            f"'{todo['text']}' is still {steps.spoken(todo['status'])}"
            for todo in self.todos
            if todo["status"] in ("to_do", "in_progress")
        ]
        for claim in claims(self.client, *FINISHED):
            item = self.item(claim["claim_id"])
            status = FINISHED[claim["status"]]
            if claim["claim_id"] not in self.worked:
                continue
            if not item:
                wrong.append(f"{claim['claim_id']} has no item")
            elif item["status"] != status:
                wrong.append(f"'{item['text']}' should be {steps.spoken(status)}")
        return wrong


@dataclass
class Result:
    """How a run ended."""

    summary: str
    missed: list[str] = field(default_factory=list)
    wrong_items: list[str] = field(default_factory=list)
    stopped_early: bool = False


def claims(client: httpx.Client, *statuses: str) -> list[dict[str, Any]]:
    """Return the claims with any of these statuses, in queue order."""
    queue = shared.persist(lambda: client.get("/api/claims").raise_for_status())
    return [claim for claim in queue.json() if claim["status"] in statuses]


def queue_tools(run: QueueRun) -> list[BaseTool]:
    """Return the queue agent's tools."""

    @tool
    def list_waiting_claims() -> str:
        """List the claims waiting in the queue, and how many this run may work."""
        lines = [
            f"{c['claim_id']}, filed {c['submitted_on']},"
            f" {steps.spoken(c['claim_type'])}, ${c['amount_claimed']:,.2f}:"
            f" {c['summary']}"
            + (" (failed once in this run)" if c["claim_id"] in run.worked else "")
            for c in claims(run.client, "waiting")
        ]
        room = f"This run may start {run.room()} more of the claims waiting."
        return "\n".join([room, *lines])

    @tool
    def write_todos(todos: list[Todo]) -> str:
        """Replace the to-do list that the claims team watches."""
        url = f"/api/runs/{run.run_id}/todos"
        shared.persist(
            lambda: run.client.put(url, json={"todos": todos}).raise_for_status()
        )
        run.todos = todos
        return "Saved."

    @tool
    def work_claim(claim_id: str) -> str:
        """Hand one waiting claim to a helper, who works it and reports back."""
        with run.lock:
            if run.stopped:
                return "Refused: this run has stopped."
            if claim_id not in run.worked and run.room() < 1:
                return f"Refused: this run is capped at {run.max_claims} claims."
            if claim_id not in {c["claim_id"] for c in claims(run.client, "waiting")}:
                return f"Refused: {claim_id} is not waiting in the queue."
            if not run.item(claim_id):
                return f"Refused: add {claim_id} to your to-do list first."
            run.worked.add(claim_id)
            print(f"{claim_id}: working", flush=True)
            try:
                report = claim_agent.report(claim_agent.run(claim_id, str(uuid4())))
            except httpx.HTTPError:
                report = f"{claim_id}: the backend failed, so its result is unknown"
            except Exception:
                run.stopped = True
                raise
            print(report, flush=True)
            return report

    return [list_waiting_claims, write_todos, work_claim]


def unfinished(run: QueueRun, summary: str) -> str:
    """Say what is left to do before the run can finish, if anything."""
    recover(run.client)
    problems = []
    if missed := run.missed():
        problems.append(f"These claims are not finished: {', '.join(missed)}.")
    if wrong := run.wrong_items():
        problems.append(f"Your to-do list needs correcting: {'; '.join(wrong)}.")
    if problems or not summary.strip():
        problems.append("Finish, then write the summary.")
    return " ".join(problems)


def work_queue(run: QueueRun) -> str:
    """Give the run to the queue agent and return its summary."""
    instructions = shared.persist(
        lambda: run.client.get("/api/instructions").raise_for_status()
    ).json()
    agent = create_agent(
        shared.model(),
        tools=queue_tools(run),
        system_prompt=instructions["queue"],
        middleware=[
            shared.model_retries(),
            shared.finishing_check(lambda summary: unfinished(run, summary)),
        ],
    )
    limit = STEPS_TO_PLAN + STEPS_PER_CLAIM * run.max_claims
    messages = agent.invoke(
        {"messages": [{"role": "user", "content": "Please work the queue."}]},
        config={"recursion_limit": limit},
    )["messages"]
    last = next(m.text for m in reversed(messages) if isinstance(m, AIMessage))
    return last.strip() or "The agent gave no summary."


def recover(client: httpx.Client) -> None:
    """Settle the claims left in progress by a killed run or a failing backend."""
    for each in claims(client, "in_progress"):
        with suppress(httpx.HTTPError):
            claim_agent.settle(client, each["claim_id"], "The run was interrupted.")


def run(max_claims: int | None) -> Result:
    """Work the waiting claims, up to a cap if there is one."""
    with shared.backend() as client:
        recover(client)
        count = len(claims(client, "waiting"))
        if not count:
            return Result("No claims are waiting.")
        cap = min(max_claims or count, count)
        started = client.post("/api/runs", json={"max_claims": cap}).raise_for_status()
        this_run = QueueRun(client, started.json()["run_id"], cap)
        stopped_early = False
        try:
            summary = work_queue(this_run)
        except Exception as error:
            summary = f"The run stopped early. {shared.explain(error)}"
            stopped_early = True
        recover(client)
        missed = this_run.missed()
        if missed:
            summary += f" Not finished: {', '.join(missed)}."
        wrong = [] if stopped_early else this_run.wrong_items()
        if wrong:
            summary += f" The to-do list is wrong: {'; '.join(wrong)}."
        url = f"/api/runs/{this_run.run_id}/finish"
        shared.persist(
            lambda: client.post(url, json={"summary": summary}).raise_for_status()
        )
        return Result(summary, missed, wrong, stopped_early)
