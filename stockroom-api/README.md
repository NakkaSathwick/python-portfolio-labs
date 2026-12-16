# Stockroom API

A small inventory backend for a product team that needs to hold stock before payment or fulfillment. It distinguishes **on hand**, **reserved**, and **available**, and records what happened to each hold. The data in the examples is fictional.

**Stack:** Python 3.11+, FastAPI, SQLite, Uvicorn. No separate database server.

## Run locally

PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

macOS or Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open [interactive API docs](http://127.0.0.1:8000/docs). The app creates its schema on startup in `stockroom.sqlite3` in the current directory; set `STOCKROOM_DB` to use another file in an existing directory.

## Demo using the interactive docs

1. **POST /items** with `{"sku":"MUG-01","name":"Ceramic mug","on_hand":5}`. A duplicate SKU returns `409`; choose a fresh SKU if repeating the demo.
2. **POST /items/MUG-01/reservations** with `{"quantity":4}`. Copy the returned reservation ID.
3. Try another reservation with quantity 2. It returns `409`; **GET /items/MUG-01** still shows 5 on hand, 4 reserved and 1 available.
4. **POST /reservations/{rid}/commit**. The item now shows 1 on hand, 0 reserved and 1 available. Repeating that commit makes no further changes. In a separate run, choose **cancel** instead, which releases a hold without reducing on-hand stock.
5. **GET /reservations/{rid}** inspects the final state.

## How it prevents overbooking

Each mutation takes a SQLite write transaction using `BEGIN IMMEDIATE`. The hold writes stock and reservation records together, and its guarded SQL update can succeed only if enough stock is still available. Two competing holds cannot both buy the same units. The database also enforces `0 ≤ reserved ≤ on_hand`. A hold starts active and can reach exactly one terminal state. Repeating the same terminal action is safe; trying the opposite one returns `409`.

## Tests

Install `requirements-dev.txt` in the environment above, then run `python -m unittest discover -s tests -v` (or replace `python` with your virtual environment's Python). Tests use temporary SQLite databases and the FastAPI HTTP interface, covering validation, cancellation, commit retries and two concurrent reservation requests.

## Limits

Local demo only: no authentication, tenant isolation, automatic hold expiry, payments, real customer data or deployment. Repeating a create-reservation request creates a new hold if stock is available, so production clients would need a request idempotency key. Use PostgreSQL, authorization, migrations and an inventory audit trail before expanding it into a public system.
