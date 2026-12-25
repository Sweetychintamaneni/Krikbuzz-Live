# Krikbuzz Live setup guide

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer and npm

## Backend (PowerShell terminal 1)

From the project root:

```powershell
cd backend
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env -ErrorAction SilentlyContinue
uvicorn app.main:app --reload --host 127.0.0.1 --port 8010
```

The API is available at `http://127.0.0.1:8010`; Swagger is at `/docs`.
The local demo simulator is enabled by default and clearly labelled as simulated.
It is not a real broadcaster data feed. A real live-score provider key and a
provider integration are required for verified professional match scores.

## Frontend (PowerShell terminal 2)

From the project root:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` and `/ws` to backend port 8010.
Keep both terminals open while using the app.

## Local verification

- Open `http://127.0.0.1:8010/api/health`; expect `{"status":"ok"}`.
- Create an account and sign in.
- Open the demo match and confirm the score advances in demo mode.
- Send a chat message from two browser sessions to verify real-time fan-out.
- Disconnect and reconnect; missed ball sequence numbers should replay.
- Try a prediction while authenticated.

## Real video and real match data

Only add a broadcaster-authorized embed URL to a match's `stream_url`. Do not
embed or redistribute a stream without permission. The current source archive
does not contain a Sportmonks API key or a live-score provider integration;
without those, the simulator is only a local demo feed.
