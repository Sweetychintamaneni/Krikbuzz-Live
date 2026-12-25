# Architecture

## Components

- **React/Vite client** renders the scoreboard, ball feed, predictions,
  leaderboard, chat, Ask Match, and historical archive.
- **FastAPI API** owns authentication, authorization, match reads, scoring,
  chat moderation, and grounded answers.
- **SQLite persistence** stores users and match activity in
  `database/krikbuzz.db`; the historic JSON archive is under
  `database/dataset/raw`.
- **Demo simulator** creates clearly labeled synthetic deliveries for live
  matches. Administrators can create a simulated match through
  `POST /api/matches`.
- **WebSocket hub** replays deliveries after a client's last sequence number,
  then sends new events for the subscribed match.

## Live delivery and reconnect

Each persisted delivery receives an increasing sequence number. On connection,
the server replays stored balls after `since` and subscribes while holding the
same event lock used by live delivery writes. The client reconnects from its
last seen sequence. The single-process hub sends to clients concurrently and
drops timed-out connections. Chat messages share the match WebSocket; Gemini
commentary is stored and broadcast asynchronously after the deterministic ball
event has already been sent.

## AI boundaries

Ball commentary receives delivery data only and has a deterministic fallback.
Match questions are answered from persisted match data; questions that cannot
be supported by that data should be declined rather than answered with
invented statistics. External AI credentials, if configured, belong on the
server and must never be embedded in the web client.

## Scaling considerations

The checked-in implementation is a local-development/single-process design.
It has not been load-tested at 100,000 concurrent fans and does not include
Redis. For that scale, use PostgreSQL as the authoritative event store, publish
events through a shared broker (Redis Streams or Kafka when replay/durability
is needed), and run horizontally scaled WebSocket gateways subscribed by match.
Partition fan-out by match, use bounded per-client queues and disconnect slow
consumers, cache read-only match summaries at the edge, and load-test connection
handshakes, fan-out latency, broker lag, and reconnect bursts before claiming a
capacity target. Redis Pub/Sub alone is not durable; missed events must still be
replayed from the event store.
