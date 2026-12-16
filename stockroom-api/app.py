"""Local-first inventory API with atomic stock reservations."""
import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Path as ApiPath
from pydantic import BaseModel, ConfigDict, Field

SKU_PATTERN = r"^[A-Z0-9][A-Z0-9-]{0,39}$"
SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    sku TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    on_hand INTEGER NOT NULL CHECK (on_hand >= 0),
    reserved INTEGER NOT NULL DEFAULT 0 CHECK (reserved >= 0 AND reserved <= on_hand)
);
CREATE TABLE IF NOT EXISTS reservations (
    id TEXT PRIMARY KEY,
    sku TEXT NOT NULL REFERENCES items(sku),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    status TEXT NOT NULL CHECK (status IN ('active', 'committed', 'cancelled'))
);
"""
Sku = Annotated[str, ApiPath(pattern=SKU_PATTERN)]
ReservationID = Annotated[str, ApiPath(pattern=r"^[0-9a-f]{32}$")]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class NewItem(Input):
    sku: str = Field(pattern=SKU_PATTERN)
    name: str = Field(min_length=1, max_length=120)
    on_hand: int = Field(ge=0, le=1_000_000_000, strict=True)


class Hold(Input):
    quantity: int = Field(gt=0, le=1_000_000_000, strict=True)


class Item(BaseModel):
    sku: str
    name: str
    on_hand: int
    reserved: int
    available: int


class Reservation(BaseModel):
    id: str
    sku: str
    quantity: int
    status: Literal["active", "committed", "cancelled"]


def create_app(db_path: str | Path | None = None) -> FastAPI:
    path = Path(db_path or os.getenv("STOCKROOM_DB", "stockroom.sqlite3")).resolve()

    @contextmanager
    def db(*, write: bool = False):
        conn = sqlite3.connect(path, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            with conn:
                if write:
                    conn.execute("BEGIN IMMEDIATE")
                yield conn
        finally:
            conn.close()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        with db() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
        yield

    api = FastAPI(title="Stockroom API", version="1.0.0", lifespan=lifespan)

    def item(conn, sku):
        row = conn.execute(
            "SELECT *, on_hand - reserved AS available FROM items WHERE sku = ?", (sku,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "SKU not found")
        return dict(row)

    def reservation(conn, rid):
        row = conn.execute("SELECT * FROM reservations WHERE id = ?", (rid,)).fetchone()
        if row is None:
            raise HTTPException(404, "Reservation not found")
        return dict(row)

    @api.get("/health")
    def health():
        with db() as conn:
            conn.execute("SELECT 1 FROM items LIMIT 1").fetchone()
        return {"status": "ok"}

    @api.post("/items", response_model=Item, status_code=201)
    def create_item(data: NewItem):
        with db(write=True) as conn:
            changed = conn.execute(
                "INSERT INTO items (sku, name, on_hand) VALUES (?, ?, ?) ON CONFLICT (sku) DO NOTHING",
                (data.sku, data.name, data.on_hand),
            )
            if changed.rowcount == 0:
                raise HTTPException(409, "SKU already exists")
            return item(conn, data.sku)

    @api.get("/items/{sku}", response_model=Item)
    def read_item(sku: Sku):
        with db() as conn:
            return item(conn, sku)

    @api.post("/items/{sku}/reservations", response_model=Reservation, status_code=201)
    def new_reservation(sku: Sku, data: Hold):
        rid = uuid4().hex
        with db(write=True) as conn:
            item(conn, sku)
            updated = conn.execute(
                "UPDATE items SET reserved = reserved + ? WHERE sku = ? AND on_hand - reserved >= ?",
                (data.quantity, sku, data.quantity),
            )
            if updated.rowcount != 1:
                raise HTTPException(409, "Insufficient available stock")
            conn.execute(
                "INSERT INTO reservations (id, sku, quantity, status) VALUES (?, ?, ?, 'active')",
                (rid, sku, data.quantity),
            )
            return reservation(conn, rid)

    @api.get("/reservations/{rid}", response_model=Reservation)
    def read_reservation(rid: ReservationID):
        with db() as conn:
            return reservation(conn, rid)

    def close_reservation(rid: str, target: Literal["committed", "cancelled"]):
        with db(write=True) as conn:
            hold = reservation(conn, rid)
            if hold["status"] == target:
                return hold  # A repeated terminal action must not move inventory twice.
            if hold["status"] != "active":
                raise HTTPException(409, "Reservation already closed by a different action")
            amount = hold["quantity"]
            conn.execute(
                "UPDATE items SET on_hand = on_hand - ?, reserved = reserved - ? WHERE sku = ?",
                (amount if target == "committed" else 0, amount, hold["sku"]),
            )
            conn.execute("UPDATE reservations SET status = ? WHERE id = ?", (target, rid))
            return reservation(conn, rid)

    @api.post("/reservations/{rid}/commit", response_model=Reservation)
    def commit(rid: ReservationID):
        return close_reservation(rid, "committed")

    @api.post("/reservations/{rid}/cancel", response_model=Reservation)
    def cancel(rid: ReservationID):
        return close_reservation(rid, "cancelled")

    return api


app = create_app()
