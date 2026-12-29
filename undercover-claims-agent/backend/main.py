"""The UnderCover backend."""

import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI

from backend import claims, documents, runs
from backend.db import get_db
from backend.models import (
    Claim,
    ClaimSummary,
    Handler,
    Instructions,
    NewAttempt,
    NewDecision,
    NewFailure,
    NewPayment,
    NewRelease,
    NewRun,
    NewStep,
    NewTodos,
    Run,
    RunSummary,
    Section,
    SectionSummary,
    SignOff,
    Step,
)
from backend.seed import seed_if_empty

INSTRUCTIONS = Path(__file__).parent / "instructions"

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


@app.get("/api/documents", operation_id="list_sections")
def list_sections() -> list[SectionSummary]:
    """List the sections of the claims manual and the policy wording."""
    return documents.list_sections()


@app.get("/api/documents/{document}/sections/{number}", operation_id="get_section")
def get_section(document: str, number: int) -> Section:
    """Get one section of the claims manual or the policy wording."""
    return documents.get_section(document, number)


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Get the agent's instructions for running the queue and for working a claim."""
    return Instructions(
        queue=(INSTRUCTIONS / "queue.md").read_text(encoding="utf-8"),
        claim=(INSTRUCTIONS / "claim.md").read_text(encoding="utf-8"),
    )


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(db: Database) -> list[Handler]:
    """List the claims handlers."""
    return claims.list_handlers(db)


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, attempt: NewAttempt, db: Database) -> Claim:
    """Start the agent's work on a waiting claim."""
    return claims.start(db, claim_id, attempt.thread_id)


@app.post("/api/claims/{claim_id}/failure", operation_id="fail_claim")
def fail_claim(claim_id: str, failure: NewFailure, db: Database) -> Claim:
    """End an attempt that made no decision, to be tried again or left for a handler."""
    return claims.fail(db, claim_id, failure.reason)


@app.post("/api/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str, release: NewRelease, db: Database) -> Claim:
    """Put a claim back in the queue when the attempt stopped through no fault of it."""
    return claims.release(db, claim_id, release.reason)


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


@app.post("/api/runs", operation_id="start_run")
def start_run(run: NewRun, db: Database) -> Run:
    """Start a run of the queue, with the most claims it may work."""
    return runs.start(db, run.max_claims)


@app.get("/api/runs/current", operation_id="get_current_run")
def get_current_run(db: Database) -> Run | None:
    """Get the latest run with its to-do list, or null before the first."""
    return runs.current(db)


@app.put("/api/runs/{run_id}/todos", operation_id="write_todos")
def write_todos(run_id: int, new: NewTodos, db: Database) -> Run:
    """Replace a run's to-do list."""
    return runs.write_todos(db, run_id, new.todos)


@app.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, result: RunSummary, db: Database) -> Run:
    """Finish a run with a summary for the handlers."""
    return runs.finish(db, run_id, result.summary)
