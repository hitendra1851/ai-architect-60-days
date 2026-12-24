"""The UnderCover backend."""

import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI

from backend import claims
from backend.db import get_db
from backend.models import (
    Claim,
    ClaimSummary,
    Handler,
    NewDecision,
    NewPayment,
    NewRun,
    NewStep,
    SignOff,
    Step,
    Text,
)
from backend.seed import DATA, seed_if_empty

INSTRUCTIONS = Path(__file__).parent / "instructions.md"
POLICY_WORDING = DATA / "policy_wording.md"

Database = Annotated[sqlite3.Connection, Depends(get_db)]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Fill a new database before the first request."""
    seed_if_empty()
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims(db: Database) -> list[ClaimSummary]:
    """List the claims in queue order, with where each one stands."""
    return claims.list_claims(db)


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: Database) -> Claim:
    """Get a claim in full, with its policy, claim history, decision and payment."""
    return claims.get_claim(db, claim_id)


@app.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: Database) -> list[Step]:
    """List what the agent has done on a claim, oldest first."""
    return claims.list_steps(db, claim_id)


@app.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording() -> Text:
    """Get the full policy wording."""
    return Text(text=POLICY_WORDING.read_text(encoding="utf-8"))


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Text:
    """Get the agent's instructions."""
    return Text(text=INSTRUCTIONS.read_text(encoding="utf-8"))


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(db: Database) -> list[Handler]:
    """List the claims handlers."""
    return claims.list_handlers(db)


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, run: NewRun, db: Database) -> Claim:
    """Start the agent's work on a waiting or interrupted claim."""
    return claims.start(db, claim_id, run.thread_id)


@app.post("/api/claims/{claim_id}/steps", operation_id="add_step")
def add_step(claim_id: str, step: NewStep, db: Database) -> list[Step]:
    """Record one thing the agent did on a claim."""
    return claims.add_step(db, claim_id, step)


@app.post("/api/claims/{claim_id}/decision", operation_id="decide_claim")
def decide_claim(claim_id: str, decision: NewDecision, db: Database) -> Claim:
    """Approve, decline or refer a claim that is in progress."""
    return claims.decide(db, claim_id, decision)


@app.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: NewPayment, db: Database) -> Claim:
    """Pay an approved claim of $1,000 or less."""
    return claims.pay(db, claim_id, payment.amount)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, sign_off: SignOff, db: Database) -> Claim:
    """Sign off an approval over $1,000 as a handler, and pay it."""
    return claims.sign_off(db, claim_id, sign_off.handler_id)
