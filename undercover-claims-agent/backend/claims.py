"""Reading claims and moving them through the queue."""

import json
import sqlite3
from typing import Any

from fastapi import HTTPException

from backend.db import now
from backend.models import (
    Claim,
    ClaimSummary,
    Handler,
    NewDecision,
    NewStep,
    Status,
    Step,
    StepKind,
)

APPROVAL_LIMIT = 1000
MAX_FAILURES = 2


def list_claims(db: sqlite3.Connection) -> list[ClaimSummary]:
    rows = db.execute(
        "SELECT record, status, name AS customer_name, decision, payout"
        " FROM claims JOIN customers USING (customer_id)"
        " LEFT JOIN decisions USING (claim_id) ORDER BY claim_id"
    )
    return [ClaimSummary(**(json.loads(row["record"]) | dict(row))) for row in rows]


def get_claim(db: sqlite3.Connection, claim_id: str) -> Claim:
    row = db.execute(
        "SELECT claims.record, claims.status, name AS customer_name, previous_claims,"
        " policies.record AS policy FROM claims JOIN customers USING (customer_id)"
        " JOIN policies USING (policy_id) WHERE claim_id = ?",
        (claim_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, f"There is no claim {claim_id}.")
    claim: dict[str, Any] = json.loads(row["record"]) | {
        "customer_name": row["customer_name"],
        "status": row["status"],
        "policy": json.loads(row["policy"]),
        "previous_claims": json.loads(row["previous_claims"]),
        "decision": _one(db, "SELECT * FROM decisions WHERE claim_id = ?", claim_id),
        "payment": _one(
            db,
            "SELECT amount, paid_at, name AS signed_off_by FROM payments"
            " LEFT JOIN handlers USING (handler_id) WHERE claim_id = ?",
            claim_id,
        ),
        "failures": [
            dict(failure)
            for failure in db.execute(
                "SELECT reason, failed_at FROM failures WHERE claim_id = ?"
                " ORDER BY failure_id",
                (claim_id,),
            )
        ],
    }
    return Claim(**claim)


def list_steps(db: sqlite3.Connection, claim_id: str) -> list[Step]:
    get_claim(db, claim_id)
    rows = db.execute(
        "SELECT * FROM steps WHERE claim_id = ? ORDER BY step_id", (claim_id,)
    )
    return [Step(**dict(row)) for row in rows]


def list_handlers(db: sqlite3.Connection) -> list[Handler]:
    rows = db.execute("SELECT * FROM handlers ORDER BY handler_id")
    return [Handler(**dict(row)) for row in rows]


def start(db: sqlite3.Connection, claim_id: str, thread_id: str) -> Claim:
    """Begin an attempt at a waiting claim."""
    get_claim(db, claim_id)
    with db:
        _move(db, claim_id, ("waiting",), "in_progress")
        db.execute(
            "UPDATE claims SET thread_id = ? WHERE claim_id = ?", (thread_id, claim_id)
        )
    return get_claim(db, claim_id)


def fail(db: sqlite3.Connection, claim_id: str, reason: str) -> Claim:
    """End an attempt that made no decision.

    The claim goes back in the queue, or to a handler once it has failed twice.
    """
    get_claim(db, claim_id)
    with db:
        _move(db, claim_id, ("in_progress",), "waiting")
        if get_claim(db, claim_id).decision:
            raise HTTPException(409, "This claim already has a decision.")
        db.execute(
            "INSERT INTO failures (claim_id, reason, failed_at) VALUES (?, ?, ?)",
            (claim_id, reason, now()),
        )
        _record_step(db, claim_id, "failure", f"This attempt failed. {reason}")
        if len(get_claim(db, claim_id).failures) >= MAX_FAILURES:
            _move(db, claim_id, ("waiting",), "left_for_handler")
    return get_claim(db, claim_id)


def release(db: sqlite3.Connection, claim_id: str, reason: str) -> Claim:
    """Put a claim back in the queue without counting a failed attempt."""
    get_claim(db, claim_id)
    with db:
        _move(db, claim_id, ("in_progress",), "waiting")
        if get_claim(db, claim_id).decision:
            raise HTTPException(409, "This claim already has a decision.")
        _record_step(
            db,
            claim_id,
            "message",
            f"This attempt stopped and does not count. {reason}",
        )
    return get_claim(db, claim_id)


def add_step(db: sqlite3.Connection, claim_id: str, step: NewStep) -> list[Step]:
    get_claim(db, claim_id)
    with db:
        _record_step(db, claim_id, step.kind, step.text)
    return list_steps(db, claim_id)


def decide(db: sqlite3.Connection, claim_id: str, new: NewDecision) -> Claim:
    get_claim(db, claim_id)
    if (new.decision == "approve") != (new.payout > 0):
        raise HTTPException(
            409, "An approval needs a payout above 0. A decline or a referral needs 0."
        )
    status: Status = "decided"
    if new.decision == "approve":
        over_limit = new.payout > APPROVAL_LIMIT
        status = "waiting_for_signoff" if over_limit else "in_progress"
    with db:
        _move(db, claim_id, ("in_progress",), status)
        if get_claim(db, claim_id).decision:
            raise HTTPException(409, "This claim already has a decision.")
        db.execute(
            "INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?)",
            (
                claim_id,
                new.decision,
                new.payout,
                new.reason,
                new.policy_section,
                now(),
            ),
        )
    return get_claim(db, claim_id)


def pay(db: sqlite3.Connection, claim_id: str, amount: float) -> Claim:
    claim = get_claim(db, claim_id)
    if amount > APPROVAL_LIMIT or claim.status == "waiting_for_signoff":
        raise HTTPException(
            409, "A payout over $1,000 waits for a handler's sign-off. Do not pay it."
        )
    with db:
        _move(db, claim_id, ("in_progress",), "decided")
        decision = get_claim(db, claim_id).decision
        if not decision:
            raise HTTPException(409, "Approve the claim before you pay it.")
        if amount != decision.payout:
            raise HTTPException(
                409, f"The approved payout is ${decision.payout:,.2f}. Pay that amount."
            )
        _record_payment(db, claim_id, amount, None)
    return get_claim(db, claim_id)


def sign_off(db: sqlite3.Connection, claim_id: str, handler_id: str) -> Claim:
    get_claim(db, claim_id)
    if handler_id not in {handler.handler_id for handler in list_handlers(db)}:
        raise HTTPException(404, f"There is no handler {handler_id}.")
    with db:
        _move(db, claim_id, ("waiting_for_signoff",), "decided")
        payout = db.execute(
            "SELECT payout FROM decisions WHERE claim_id = ?", (claim_id,)
        ).fetchone()["payout"]
        _record_payment(db, claim_id, payout, handler_id)
    return get_claim(db, claim_id)


def _move(
    db: sqlite3.Connection, claim_id: str, allowed: tuple[Status, ...], to: Status
) -> None:
    """Change a claim's status, or refuse if it isn't in an allowed one.

    Updating before reading takes the write lock, so two requests can't both pass.
    """
    old = db.execute(
        "UPDATE claims SET status = status WHERE claim_id = ? RETURNING status",
        (claim_id,),
    ).fetchone()["status"]
    if old not in allowed:
        label = old.replace("_", " ").replace("signoff", "sign-off")
        raise HTTPException(409, f"This can't be done while the claim is {label}.")
    db.execute("UPDATE claims SET status = ? WHERE claim_id = ?", (to, claim_id))


def _record_step(
    db: sqlite3.Connection, claim_id: str, kind: StepKind, text: str
) -> None:
    db.execute(
        "INSERT INTO steps (claim_id, kind, text, created_at) VALUES (?, ?, ?, ?)",
        (claim_id, kind, text, now()),
    )


def _record_payment(
    db: sqlite3.Connection, claim_id: str, amount: float, handler_id: str | None
) -> None:
    db.execute(
        "INSERT INTO payments VALUES (?, ?, ?, ?)",
        (claim_id, amount, handler_id, now()),
    )


def _one(db: sqlite3.Connection, query: str, claim_id: str) -> dict[str, Any] | None:
    row = db.execute(query, (claim_id,)).fetchone()
    return dict(row) if row else None
