"""Fill the database from data/: uv run -m backend.seed resets the queue."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from backend.db import connect

DATA = Path(__file__).parent.parent / "data"
CLEAR = (
    "DELETE FROM todos",
    "DELETE FROM runs",
    "DELETE FROM failures",
    "DELETE FROM payments",
    "DELETE FROM decisions",
    "DELETE FROM steps",
    "DELETE FROM claims",
    "DELETE FROM handlers",
    "DELETE FROM policies",
    "DELETE FROM customers",
)


def load(name: str) -> list[dict[str, Any]]:
    """Read one of the insurer's JSON files."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def seed(db: sqlite3.Connection) -> int:
    """Replace everything in the database and return the number of claims."""
    claims = load("claims.json")
    with db:
        for statement in CLEAR:
            db.execute(statement)
        db.executemany(
            "INSERT INTO customers VALUES (?, ?, ?)",
            [
                (c["customer_id"], c["name"], json.dumps(c["previous_claims"]))
                for c in load("customers.json")
            ],
        )
        db.executemany(
            "INSERT INTO policies VALUES (?, ?)",
            [(p["policy_id"], json.dumps(p)) for p in load("policies.json")],
        )
        db.executemany(
            "INSERT INTO handlers VALUES (?, ?)",
            [(h["handler_id"], h["name"]) for h in load("handlers.json")],
        )
        db.executemany(
            "INSERT INTO claims (claim_id, customer_id, policy_id, record)"
            " VALUES (?, ?, ?, ?)",
            [
                (c["claim_id"], c["customer_id"], c["policy_id"], json.dumps(c))
                for c in claims
            ],
        )
    return len(claims)


def seed_if_empty() -> None:
    """Seed a new database and leave an existing one alone."""
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM claims").fetchone():
            seed(db)


if __name__ == "__main__":
    with closing(connect()) as database:
        print(f"Seeded {seed(database)} claims")
