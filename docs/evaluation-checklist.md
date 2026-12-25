# Krikbuzz Live evaluation checklist

Status reflects code and tests run in this workspace. “Partial” identifies
limits that remain; it is not a pass claim.

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| M1 Authentication | Verified | Signup/login, PBKDF2 hashes, bearer JWTs, server-configured admin role, protected routes, `/api/auth/me`, `token` plus legacy `access_token`. Duplicate signup returns 409. |
| M2 Live data and scoreboard | Partial | SQLite stores sequenced balls; legal-ball overs/run rate, extras, simulated innings, historical archive and match summaries are available. Live feeds are explicitly simulated; no real-score provider integration or player-level live scorecard exists. |
| M3 WebSockets | Partial | Ordered single-process replay/live subscription, reconnect cursor and broadcast to multiple clients are covered by tests. A 50-client load test and multi-instance fan-out are not done. |
| M4 Predictions | Verified | One prediction per user/over, next-over lock, transactional insert, 10/3/0 scoring and leaderboard exact-prediction counts are covered by tests. |
| M5 Chat and moderation | Partial | Persisted chat, history endpoint, live broadcast and 5-per-10-second limiting are tested. Legacy locally flagged messages are masked in history without changing stored records. Local abuse rules always run; Gemini moderation is optional and requires a configured key, which was not tested against the external service. |
| M6 AI | Partial | Gemini commentary runs asynchronously with deterministic fallback; Ask Match uses stored match facts and refuses unsupported/player-level questions. External Gemini behavior was not tested without credentials. AI innings summary is not implemented. |
| M7 Frontend | Partial | Dark responsive match centre, navigation, predictions, ranks, Fan Zone, Ask Match, historical archive, notification permission and loading/error states are present; production build passed. A dedicated live-match selector and full batting/bowling scorecard are not implemented. |
| G1 Redis pub/sub | Not implemented | Current hub is in-memory and single-process. |
| G2 AI innings summary | Not implemented | Requires player/innings-level summary work. |
| Bonus notifications | Implemented, not browser-tested | Wicket notification permission flow and duplicate suppression are present. |
| Bonus PWA / offline scorecard | Not implemented | No service worker or offline data cache. |
| Bonus voice Ask Match | Not implemented | Text Ask Match remains available. |
| Source-module completeness | Partial | Core functionality works, but 37 frontend source modules and 32 backend implementation files are empty scaffolding (plus 9 empty Python package initializers); implementation is concentrated in `App.tsx` and `main.py`. The build and tests pass, but these placeholders are not separate working modules. |

## Validation run

- Backend: `python -m pytest -q` — 14 passed, with 2 third-party deprecation warnings.
- Python: `python -m compileall -q app tests` — succeeded.
- Frontend: `npm run build` — succeeded.
- Local smoke checks: signup returned both token fields; the historical endpoint
  returned 1,243 matches from the relocated dataset.

The Gemini-backed paths and 50+ concurrent WebSocket load have not been
validated; do not present either as tested.
