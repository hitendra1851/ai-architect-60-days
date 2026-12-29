"""The agent's runs of the queue, each with its to-do list."""

import sqlite3

from fastapi import HTTPException

from backend.db import now
from backend.models import Run, Todo


def start(db: sqlite3.Connection, max_claims: int) -> Run:
    with db:
        run_id = db.execute(
            "INSERT INTO runs (max_claims, started_at) VALUES (?, ?) RETURNING run_id",
            (max_claims, now()),
        ).fetchone()["run_id"]
    return get(db, run_id)


def get(db: sqlite3.Connection, run_id: int) -> Run:
    run = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if not run:
        raise HTTPException(404, f"There is no run {run_id}.")
    todos = db.execute(
        "SELECT text, status FROM todos WHERE run_id = ? ORDER BY position", (run_id,)
    )
    return Run(**dict(run), todos=[Todo(**dict(todo)) for todo in todos])


def current(db: sqlite3.Connection) -> Run | None:
    run_id = db.execute("SELECT max(run_id) FROM runs").fetchone()[0]
    return get(db, run_id) if run_id else None


def write_todos(db: sqlite3.Connection, run_id: int, todos: list[Todo]) -> Run:
    get(db, run_id)
    with db:
        db.execute("DELETE FROM todos WHERE run_id = ?", (run_id,))
        db.executemany(
            "INSERT INTO todos VALUES (?, ?, ?, ?)",
            [(run_id, n, todo.text, todo.status) for n, todo in enumerate(todos)],
        )
    return get(db, run_id)


def finish(db: sqlite3.Connection, run_id: int, summary: str) -> Run:
    get(db, run_id)
    with db:
        db.execute(
            "UPDATE runs SET finished_at = ?, summary = ? WHERE run_id = ?",
            (now(), summary, run_id),
        )
    return get(db, run_id)
