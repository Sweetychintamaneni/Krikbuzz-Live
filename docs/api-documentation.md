# API reference

The API is rooted at `/api`. Protected routes require
`Authorization: Bearer <token>`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Health check |
| POST | `/api/auth/signup` | Create fan account (`email`, `password`, `name`) |
| POST | `/api/auth/login` | Login (`email`, `password`) |
| GET | `/api/matches` | List matches, including the live `demo` match |
| GET | `/api/matches/{id}/balls?since={seq}` | Read deliveries after `seq` |
| POST | `/api/matches/{id}/predictions` | Submit an over prediction (`innings`, `over`, `bucket`) |
| GET | `/api/matches/{id}/leaderboard` | Read prediction leaderboard |
| POST | `/api/matches/{id}/chat` | Send a chat message (`text`) |
| POST | `/api/matches/{id}/ask` | Ask a match question (`question`) |
| POST | `/api/matches/{id}/simulate` | Admin-only simulation control |

Prediction buckets are `0-5`, `6-10`, and `11+`. A successful prediction is
locked for its over and scored after that over completes.

Connect to `/ws?matchId=demo&since={seq}` for live events. Ball events have
`type: "ball"` and an increasing integer `seq`; reconnect with the last
received sequence to replay missed deliveries before live events resume.