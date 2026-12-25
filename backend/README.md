# Krikbuzz Live backend

## Run

Use Python 3.10+ from this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8010
```

The API listens on port 8010. SQLite tables and the `demo` match are initialized
automatically; the database defaults to `database/krikbuzz.db` in the project
root. Historical IPL JSON files are stored under `database/dataset/raw` and
served through `/api/historical`.

## Configuration

Copy `.env.example` to `.env`. The backend loads `backend/.env`; environment
variables already set in the process take precedence:

- `JWT_SECRET`: signing secret for 12-hour bearer tokens. Set a long random
  value outside local development.
- `DATABASE_PATH`: SQLite file path; `:memory:` is useful for tests.
- `ADMIN_EMAILS`: comma-separated email addresses granted admin role at signup.
  Roles are selected by server configuration, never by client input.
- `SIMULATOR_ENABLED`: defaults to `true`; set to `false` for tests or when
  embedding the app in another process.
- `SIMULATOR_INTERVAL_SECONDS`: defaults to 2.2 seconds.
- `GEMINI_API_KEY`: optional server-side key for generated commentary and
  match answers. Without a key, deterministic commentary and grounded local
  answers remain available.

The simulator stores a ball before broadcasting it. Each delivery has an
increasing sequence number; wides and no-balls add runs but do not advance
legal-ball overs or run rate. WebSocket connections replay `/ws?matchId=demo&since=`
history before joining the live feed. Commentary is deterministic and derived
from delivery data, so it never blocks scoring or event delivery. Match Q&A
only answers questions covered by stored match fields and declines unsupported
questions.

## Tests

```powershell
python -m pytest -q
```
