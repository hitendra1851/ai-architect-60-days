"""The steps recorded on a claim, in words for the handlers who are watching."""

from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage

LONGEST_RESULT = 300


def spoken(name: object) -> str:
    """Turn a name such as claims_manual into plain words."""
    return f"{name}".replace("_", " ")


def dollars(amount: object) -> str:
    """Format an amount, which a model may have sent in the wrong form."""
    return f"${amount:,.2f}" if isinstance(amount, int | float) else f"{amount}"


def describe_call(name: str, args: dict[str, Any]) -> str:
    """Say what a tool call does, for the handlers who are watching."""
    match name:
        case "read_claim":
            return "Read the claim, the policy and the claim history"
        case "list_sections":
            return "Look through the contents of the claims manual and policy wording"
        case "read_section":
            document = spoken(args.get("document"))
            return f"Look up section {args.get('number')} of the {document}"
        case "decide_claim":
            payout = dollars(args.get("payout"))
            return f"Decide the claim: {args.get('decision')}, {payout}"
        case "pay_claim":
            return f"Pay {dollars(args.get('amount'))}"
        case _:
            return f"Call {name}"


def from_message(message: AnyMessage) -> list[dict[str, str]]:
    """Turn one message of the run into the steps to record."""
    if isinstance(message, HumanMessage):
        return []
    text = message.text
    if isinstance(message, ToolMessage):
        # A tool can say in its artifact what to show in place of a long result.
        if message.artifact:
            text = message.artifact
        elif len(text) > LONGEST_RESULT:
            text = f"Received {len(text):,} characters"
        return [{"kind": "tool_result", "text": text}]
    found = [{"kind": "message", "text": text}] if text else []
    if isinstance(message, AIMessage):
        found += [
            {"kind": "tool_call", "text": describe_call(call["name"], call["args"])}
            for call in message.tool_calls
        ]
    return found
