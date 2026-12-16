"""Small, local service desk with a persistent ticket timeline."""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, StringConstraints

Status = Literal["open", "in_progress", "resolved", "closed"]
Priority = Literal["low", "normal", "high", "urgent"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
TRANSITIONS = {
    "open": {"in_progress"},
    "in_progress": {"open", "resolved"},
    "resolved": {"in_progress", "closed"},
    "closed": set(),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    priority TEXT NOT NULL CHECK(priority IN ('low','normal','high','urgent')),
    status TEXT NOT NULL CHECK(status IN ('open','in_progress','resolved','closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    old_status TEXT,
    new_status TEXT NOT NULL,
    note TEXT,
    occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ticket_status ON tickets(status, id);
CREATE INDEX IF NOT EXISTS idx_events_ticket ON events(ticket_id, id);
"""


class CreateTicket(BaseModel):
    title: Title
    description: Body
    priority: Priority = "normal"


class Transition(BaseModel):
    status: Status
    note: Body | None = None


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_app(db_path=None):
    path = db_path or os.getenv("SERVICE_DESK_DB", "service-desk.sqlite3")

    @contextmanager
    def db(write=False):
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript(SCHEMA)
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def ticket(conn, ticket_id):
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Ticket not found")
        return dict(row)

    api = FastAPI(title="Service Desk", description="Track issues and keep a ticket status history.")

    @api.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(Path(__file__).with_name("dashboard.html"))

    @api.get("/api/tickets")
    def list_tickets(status: Status | None = None, limit: int = Query(30, ge=1, le=100),
                     offset: int = Query(0, ge=0, le=100_000)):
        with db() as conn:
            rows = conn.execute(
                "SELECT * FROM tickets WHERE (? IS NULL OR status=?) ORDER BY id DESC LIMIT ? OFFSET ?",
                (status, status, limit, offset),
            )
            return [dict(row) for row in rows]

    @api.post("/api/tickets", status_code=201)
    def new_ticket(data: CreateTicket):
        with db(write=True) as conn:
            at = now()
            row = conn.execute(
                "INSERT INTO tickets VALUES(NULL, ?, ?, ?, 'open', ?)",
                (data.title, data.description, data.priority, at),
            )
            ticket_id = row.lastrowid
            conn.execute(
                "INSERT INTO events VALUES(NULL, ?, NULL, 'open', NULL, ?)", (ticket_id, at)
            )
            return ticket(conn, ticket_id)

    @api.get("/api/tickets/{ticket_id}")
    def details(ticket_id: int):
        with db() as conn:
            info = ticket(conn, ticket_id)
            info["events"] = [dict(row) for row in conn.execute(
                "SELECT old_status, new_status, note, occurred_at FROM events "
                "WHERE ticket_id=? ORDER BY id", (ticket_id,)
            )]
            return info

    @api.patch("/api/tickets/{ticket_id}/status")
    def change_status(ticket_id: int, data: Transition):
        with db(write=True) as conn:
            old = ticket(conn, ticket_id)["status"]
            if data.status not in TRANSITIONS[old]:
                raise HTTPException(409, f"Cannot move from {old} to {data.status}")
            if data.status == "resolved" and not data.note:
                raise HTTPException(422, "A resolution note is required")
            conn.execute("UPDATE tickets SET status=? WHERE id=?", (data.status, ticket_id))
            conn.execute("INSERT INTO events VALUES(NULL, ?, ?, ?, ?, ?)",
                         (ticket_id, old, data.status, data.note, now()))
            return ticket(conn, ticket_id)

    return api


app = create_app()
