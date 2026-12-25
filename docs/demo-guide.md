# Local demo guide

## Start the services

Backend terminal:

```powershell
Set-Location C:\Users\Sandhya\OneDrive\Desktop\Krikbuzz-Live\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8010
```

Frontend terminal:

```powershell
Set-Location C:\Users\Sandhya\OneDrive\Desktop\Krikbuzz-Live\frontend
npm run dev
```

Open `http://localhost:5173`. Check the API at `http://127.0.0.1:8010/`,
`http://127.0.0.1:8010/api/health`, or `http://127.0.0.1:8010/docs`.

The application database is `database/krikbuzz.db`. The 1,243 historical JSON
matches are in `database/dataset/raw`. The original `dataset/raw` copy was
retained as a safety copy. Do not remove either database backup under
`backups/` until you have confirmed the migrated data.

## Walkthrough

1. Use **Sign in → Create account** to create a fan; sign in and confirm that
   the profile and protected features use the returned bearer token.
2. To create a fresh live demo without clearing historical records, add your
   email to `ADMIN_EMAILS` in `backend/.env`, restart the backend, and create an
   account using that email. In `/docs`, authorize with its bearer token and
   call `POST /api/matches` with two team names and a venue. The API labels the
   match as simulated; the local simulator adds deliveries while its status is
   live.
3. Refresh the frontend to load the new live match. Follow the score and
   ball-by-ball feed; connect to `/ws?matchId=<id>&since=0` to inspect replay
   and live ball/chat events.
4. Sign in as a fan, submit a prediction for the upcoming over, and check
   **Ranks** after that over completes. Predictions lock as soon as the target
   over begins.
5. In **Fan Zone**, send an acceptable message. Try abusive wording to see
   moderation reject it; rapid accepted sends are limited to five per ten
   seconds.
6. Ask Match questions about the current score, wickets, overs, run rate, or
   previous completed over. Player-level questions are declined because live
   ball records do not contain batter/bowler identity.
7. Open **Matches** for the historical IPL archive and a recorded scorecard.
8. Enable browser notifications from the bell before a wicket if you want to
   demonstrate the optional wicket alert.

`GEMINI_API_KEY` is optional and must remain in `backend/.env`. Without it,
commentary and Ask Match use deterministic, database-grounded fallbacks. If a
key is configured, chat text and match data are sent to Gemini for the requested
AI features.

## Scalability boundary

This local SQLite/in-memory WebSocket implementation is not tested for 100,000
fans. A production design needs a durable shared event store, a shared broker,
horizontal WebSocket gateways, per-match fan-out, bounded slow-client queues,
and load tests. See [architecture.md](./architecture.md).
