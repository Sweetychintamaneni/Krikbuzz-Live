
# Krikbuzz Live

A mobile-first live cricket match centre with a FastAPI backend, a React/Vite
web client, persistent match data, WebSocket updates, predictions, fan chat,
and match-grounded Q&A.

## Run locally

1. Start the API:

   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8010
   ```

2. In a second terminal, start the web client:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

The API serves `/api/health`; the web client connects to the API and the
`/ws` live-match WebSocket. The included local feed is a clearly labelled demo
simulator; verified real-world scores require a configured cricket data provider. See [the setup guide](docs/setup-guide.md) for
configuration and [the API reference](docs/api-documentation.md) for routes.

## Demo account

Sign up from the app to create a fan account. Admin-only operations, including
manual simulation controls, require an account configured with the server's
admin setting; never grant admin privileges from a client request.