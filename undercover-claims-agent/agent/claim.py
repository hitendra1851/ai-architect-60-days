"""The claim agent, which works one claim from a clean start."""

from typing import Any, Literal

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import ToolRetryMiddleware
from langchain_core.tools import BaseTool, tool
from langgraph.errors import GraphRecursionError

from agent import shared, steps

MAX_GRAPH_STEPS = 90
LOOKUPS = ["read_claim", "list_sections", "read_section"]


def claim_tools(client: httpx.Client, claim_id: str) -> list[BaseTool]:
    """Return the agent's tools, which work on this one claim."""
    url = f"/api/claims/{claim_id}"

    @tool
    def read_claim() -> str:
        """Read the claim, the customer's policy and their claim history."""
        return client.get(url).raise_for_status().text

    @tool
    def list_sections() -> str:
        """List the sections of the claims manual and the policy wording."""
        sections = client.get("/api/documents").raise_for_status().json()
        return "\n".join(
            f"{s['document']} {s['number']}. {s['title']}"
            + (f" ({', '.join(s['topics'])})" if s["topics"] else "")
            for s in sections
        )

    @tool(response_format="content_and_artifact")
    def read_section(
        document: Literal["claims_manual", "policy_wording"], number: int
    ) -> tuple[str, str | None]:
        """Read one section of the claims manual or the policy wording."""
        section = shared.outcome(
            client.get(f"/api/documents/{document}/sections/{number}")
        )
        if isinstance(section, str):
            return section, None
        name = steps.spoken(document)
        title = f"{section['number']}. {section['title']}"
        return f"From the {name}: {section['text']}", f"Read the {name}: {title}"

    @tool
    def decide_claim(
        decision: Literal["approve", "decline", "refer"],
        payout: float,
        reason: str,
        policy_section: str,
    ) -> str:
        """Record the decision on the claim.

        Args:
            decision: Approve, decline or refer.
            payout: The payout in US dollars, or 0 for a decline or a referral.
            reason: The explanation, in two or three sentences.
            policy_section: The section of the wording or manual it relies on.
        """
        return progress(
            client.post(
                f"{url}/decision",
                json={
                    "decision": decision,
                    "payout": payout,
                    "reason": reason,
                    "policy_section": policy_section,
                },
            )
        )

    @tool
    def pay_claim(amount: float) -> str:
        """Pay the approved payout, in US dollars."""
        return progress(client.post(f"{url}/payment", json={"amount": amount}))

    return [read_claim, list_sections, read_section, decide_claim, pay_claim]


def progress(response: httpx.Response) -> str:
    """Tell the model where the claim stands, or why the backend refused."""
    claim = shared.outcome(response)
    if isinstance(claim, str):
        return claim
    return {
        "in_progress": "Approved. Now pay the claim.",
        "waiting_for_signoff": "Approved. The payment waits for a handler's sign-off.",
        "decided": "Done. The claim is decided.",
    }[claim["status"]]


def undecided(client: httpx.Client, claim_id: str) -> str:
    """Say that the claim has no decision yet, if it hasn't."""
    url = f"/api/claims/{claim_id}"
    claim = shared.persist(lambda: client.get(url).raise_for_status()).json()
    return "" if claim["decision"] else "You have not decided this claim."


def attempt(client: httpx.Client, claim_id: str, thread_id: str) -> None:
    """Give the claim to a new agent, recording each step as it happens."""
    instructions = client.get("/api/instructions").raise_for_status().json()
    agent = create_agent(
        shared.model(),
        tools=claim_tools(client, claim_id),
        system_prompt=instructions["claim"],
        middleware=[
            shared.model_retries(),
            ToolRetryMiddleware(
                tools=[*LOOKUPS], retry_on=(httpx.HTTPError,), on_failure="error"
            ),
            shared.finishing_check(lambda _: undecided(client, claim_id)),
        ],
    )
    updates = agent.stream(
        {"messages": [{"role": "user", "content": f"Work claim {claim_id}."}]},
        config={
            "configurable": {"thread_id": thread_id},
            "recursion_limit": MAX_GRAPH_STEPS,
        },
        stream_mode="updates",
    )
    for update in updates:
        for node in update.values():
            for message in (node or {}).get("messages", []):
                for step in steps.from_message(message):
                    record(client, claim_id, step)


def record(client: httpx.Client, claim_id: str, step: dict[str, str]) -> None:
    """Add a step to the claim."""
    client.post(f"/api/claims/{claim_id}/steps", json=step).raise_for_status()


def settle(
    client: httpx.Client, claim_id: str, reason: str, *, counts: bool = True
) -> dict[str, Any]:
    """Leave a claim in a known state once an attempt is over, however it ended.

    An approval that was never paid is paid. An attempt with no decision has failed,
    unless it doesn't count, which puts the claim back as it was.
    Each try reads the claim first, so none pays it or fails it twice.
    """
    ending = "failure" if counts else "release"
    return shared.persist(lambda: _settle(client, claim_id, reason, ending))


def _settle(
    client: httpx.Client, claim_id: str, reason: str, ending: str
) -> dict[str, Any]:
    url = f"/api/claims/{claim_id}"
    claim = client.get(url).raise_for_status().json()
    if claim["status"] != "in_progress":
        return claim
    if claim["decision"]:
        payout = claim["decision"]["payout"]
        paid = client.post(f"{url}/payment", json={"amount": payout})
        paid.raise_for_status()
        amount = steps.dollars(payout)
        text = f"Paid the approved {amount}, which this attempt had not done"
        record(client, claim_id, {"kind": "message", "text": text})
        return paid.json()
    ended = client.post(f"{url}/{ending}", json={"reason": reason})
    return ended.raise_for_status().json()


def run(claim_id: str, thread_id: str) -> dict[str, Any]:
    """Make one attempt at a waiting claim and return the claim as it then stands."""
    with shared.backend() as client:
        try:
            started = client.post(
                f"/api/claims/{claim_id}/start", json={"thread_id": thread_id}
            )
        except httpx.TransportError:
            # The claim may have started, with only the reply lost.
            return settle(client, claim_id, "The backend did not answer.")
        started.raise_for_status()
        try:
            attempt(client, claim_id, thread_id)
        except GraphRecursionError:
            return settle(client, claim_id, "The agent took too many steps.")
        except Exception as error:
            blameless = shared.account_problem(error)
            claim = settle(
                client, claim_id, shared.explain(error), counts=not blameless
            )
            if blameless or isinstance(error, shared.StoppedError):
                raise
            return claim
        return settle(client, claim_id, "The agent stopped without a decision.")


def report(claim: dict[str, Any]) -> str:
    """Sum up in one line where a claim stands after an attempt."""
    claim_id = claim["claim_id"]
    if claim["status"] == "waiting" and not claim["failures"]:
        return f"{claim_id}: did not start and is still waiting"
    if claim["status"] == "waiting":
        reason = claim["failures"][-1]["reason"]
        return f"{claim_id}: failed and is back in the queue. {reason}"
    if claim["status"] == "left_for_handler":
        reason = claim["failures"][-1]["reason"]
        return f"{claim_id}: failed twice and is left for a handler. {reason}"
    decision = claim["decision"]
    if decision["decision"] != "approve":
        return f"{claim_id}: {decision['decision']}"
    paid = "paid" if claim["payment"] else "waiting for sign-off"
    return f"{claim_id}: approve {steps.dollars(decision['payout'])}, {paid}"
