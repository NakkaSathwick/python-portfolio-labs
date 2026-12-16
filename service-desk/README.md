# Service Desk

A small IT support desk for a service business. The browser dashboard and REST API share the same ticket queue. A service agent can filter tickets by status, update a ticket, and see its timeline. SQLite persists the history after restart.

## Run it

Use Python 3.11 or newer. On Windows PowerShell, from this folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

On macOS or Linux, use `python3 -m venv .venv`, then replace the Python path in the second and third commands with `.venv/bin/python`.

Open [the dashboard](http://127.0.0.1:8000) or [interactive API docs](http://127.0.0.1:8000/docs). Create a ticket titled **Printer unavailable**, move it to **In progress**, then choose **Resolved** and add what fixed it. Expand **View history** to check the timeline. See `examples.http` for equivalent API requests.

## How it works

- **Open → In progress → Resolved → Closed.** In-progress tickets can be returned to Open; resolved tickets can be reopened to In progress. Closing is final. Resolving requires a nonblank note.
- **Consistent history.** Each status change and its timeline entry are written in the same SQLite transaction. The transaction acquires the writer lock before reading the current status to prevent a pair of competing updates from bypassing the transition rules.
- **Predictable errors.** The API returns 404 for unknown tickets, 409 for denied transitions and 422 for malformed inputs or missing resolution notes.
- **Persistence.** The default database is `service-desk.sqlite3`. Set `SERVICE_DESK_DB` before startup to use another file. Tests use separate temporary databases.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

This is a single-operator demo, not a production support system. It lacks authentication, customer separation, SLA timers, immutable audit controls and notifications. Keep it bound to localhost; use synthetic issue details.
