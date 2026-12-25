
import asyncio
import logging
import httpx
import sqlite3
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager, suppress
from typing import Any
from uuid import uuid4

from fastapi import (
    FastAPI, HTTPException, Depends, Header,
    Query, WebSocket, WebSocketDisconnect
)
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.database import Database
from app.services.sportmonks_service import (
    fetch_inplay_fixtures,
    fetch_fixtures_between,
    normalize_fixture,
    SportmonksError,
)
from app.ai.commentary import generate_ball_commentary
from app.ai.match_qa import answer_match_question
from app.ai.moderation import moderation_reason
from app.simulator.ball_generator import make_delivery, commentary_for_delivery
from app.services.scoring_service import (
    match_innings_summary,
    score_over_predictions,
    serialize_balls,
)
from app.utils.security import (
    hash_password, verify_password, create_token, decode_token
)
from app.utils.rate_limiter import SlidingWindowLimiter
from app.websocket.manager import LiveHub
from app.routers.historical import router as historical_router


logger = logging.getLogger(__name__)


class SignupRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=80)


class LoginRequest(BaseModel):
    email: str
    password: str


class MatchCreateRequest(BaseModel):
    team_a: str = Field(min_length=1, max_length=80)
    team_b: str = Field(min_length=1, max_length=80)
    venue: str = Field(min_length=1, max_length=120)
    stream_url: str | None = Field(default=None, max_length=500)


class PredictionRequest(BaseModel):
    innings: int = Field(ge=1, le=2)
    over: int = Field(ge=1, le=20)
    bucket: str


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class SimulateRequest(BaseModel):
    count: int = Field(default=1, ge=1, le=12)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    db = Database(settings.database_path)
    db.initialize()

    hub = LiveHub()
    event_lock = asyncio.Lock()
    chat_limiter = SlidingWindowLimiter(5, 10)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = None
        sportmonks_task = None
        scheduler_task = asyncio.create_task(scheduler_loop())

        if settings.simulator_enabled:
            task = asyncio.create_task(simulator_loop())

        if settings.sportmonks_api_token:
            sportmonks_task = asyncio.create_task(
                sportmonks_sync_loop()
            )
            logger.info("Sportmonks background sync enabled")
        else:
            logger.warning("Sportmonks API token is not configured")

        yield

        scheduler_task.cancel()
        with suppress(asyncio.CancelledError):
            await scheduler_task

        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

        if sportmonks_task:
            sportmonks_task.cancel()
            with suppress(asyncio.CancelledError):
                await sportmonks_task

        commentary_tasks = tuple(app.state.commentary_tasks)
        for commentary_task in commentary_tasks:
            commentary_task.cancel()
        if commentary_tasks:
            await asyncio.gather(*commentary_tasks, return_exceptions=True)

        db.close()

    app = FastAPI(
        title="Krikbuzz Live API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.state.db = db
    app.state.settings = settings
    app.state.hub = hub
    app.state.event_lock = event_lock
    app.state.chat_limiter = chat_limiter
    app.state.commentary_tasks = set()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(historical_router)

    @app.get("/")
    def api_root():
        return {
            "name": "Krikbuzz Live API",
            "docs": "/docs",
            "health": "/api/health",
        }

    def current_user(
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:

        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "Authentication required.")

        token = authorization.split(" ", 1)[1]

        try:
            claims = decode_token(token, settings.jwt_secret)
            user_id = int(claims["sub"])
        except (ValueError, KeyError, TypeError):
            raise HTTPException(401, "Invalid or expired token.")

        user = db.one("SELECT * FROM users WHERE id = ?", (user_id,))

        if user is None:
            raise HTTPException(401, "User not found.")

        return dict(user)

    def require_admin(user: dict[str, Any] = Depends(current_user)):
        if user["role"] != "admin":
            raise HTTPException(403, "Administrator access required.")
        return user

    def issue_token(user: dict[str, Any]) -> str:
        return create_token(
            {"sub": str(user["id"]), "role": user["role"]},
            settings.jwt_secret,
        )

    def complete_match(match_id: str) -> dict[str, Any]:
        match = db.get_match(match_id)
        if match is None:
            raise HTTPException(404, "Match not found.")

        if match["source"] != "simulator":
            raise HTTPException(
                409,
                "Provider matches must be completed using provider data."
            )

        first = match_innings_summary(db, match_id, 1)
        second = match_innings_summary(db, match_id, 2)
        if second["runs"] > first["runs"]:
            winner = match["team_b"]
        elif second["runs"] < first["runs"]:
            winner = match["team_a"]
        else:
            winner = "Match tied"

        starts_at = (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat()
        db.execute(
            "UPDATE matches SET status = 'completed', winner = ?, starts_at = ? WHERE id = ?",
            (winner, starts_at, match_id),
        )
        next_id = f"next-{uuid4().hex[:12]}"
        db.execute(
            """INSERT INTO matches(
                id, team_a, team_b, venue, status, winner, starts_at, stream_url, created_at
            ) VALUES (?, ?, ?, ?, 'upcoming', NULL, ?, NULL, datetime('now'))""",
            (
                next_id,
                match["team_b"],
                match["team_a"],
                match["venue"],
                starts_at,
            ),
        )
        return {
            "winner": winner,
            "next_match_id": next_id,
            "starts_at": starts_at,
        }

    def promote_scheduled_matches() -> list[str]:
        promoted: list[str] = []
        now = datetime.now(timezone.utc)
        for row in db.all(
            """SELECT id, starts_at FROM matches
            WHERE status = 'upcoming' AND source = 'simulator'"""
        ):
            if not row["starts_at"]:
                continue
            try:
                starts_at = datetime.fromisoformat(row["starts_at"].replace("Z", "+00:00"))
            except ValueError:
                continue
            if starts_at.tzinfo is None:
                starts_at = starts_at.replace(tzinfo=timezone.utc)
            if now >= starts_at:
                db.execute(
                    "UPDATE matches SET status = 'live', starts_at = NULL WHERE id = ?",
                    (row["id"],),
                )
                promoted.append(row["id"])
        return promoted

    async def record_delivery(match_id: str = "demo") -> dict[str, Any]:
        async with event_lock:
            match = db.get_match(match_id)

            if match is None:
                raise HTTPException(404, "Match not found.")

            if match["source"] != "simulator":
                raise HTTPException(
                    409,
                    "Synthetic deliveries are disabled for provider matches."
                )

            if match["status"] != "live":
                return {
                    "type": "match_stopped",
                    "match_id": match_id,
                    "status": match["status"],
                }

            latest = db.one(
                "SELECT MAX(innings) AS n FROM balls WHERE match_id = ?",
                (match_id,),
            )

            innings = int(latest["n"] or 1)

            legal_row = db.one(
                """SELECT COALESCE(SUM(legal_ball), 0) AS n
                FROM balls WHERE match_id = ? AND innings = ?""",
                (match_id, innings),
            )

            legal_count = int(legal_row["n"])

            wickets_row = db.one(
                "SELECT COALESCE(SUM(wicket), 0) AS n FROM balls WHERE match_id = ? AND innings = ?",
                (match_id, innings),
            )
            wickets_so_far = int(wickets_row["n"] or 0)
            if legal_count >= 120 or wickets_so_far >= 10:
                if innings >= 2:
                    completion = complete_match(match_id)
                    event = {
                        "type": "match_completed",
                        "match_id": match_id,
                        "innings": 2,
                        "winner": completion["winner"],
                        "next_match_id": completion["next_match_id"],
                        "starts_at": completion["starts_at"],
                    }
                    await hub.publish(match_id, event)
                    return event

                innings = 2
                legal_count = 0

            seq_row = db.one(
                "SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM balls"
            )

            delivery = make_delivery(int(seq_row["n"]))
            over_index = legal_count // 6

            ball = db.insert_ball(
                match_id,
                innings,
                over_index,
                int(delivery["legal_ball"]),
                int(delivery["batter_runs"]),
                int(delivery["extras"]),
                delivery["extra_type"],
                bool(delivery["wicket"]),
                "",
            )

            ball["commentary"] = commentary_for_delivery(ball)

            db.execute(
                "UPDATE balls SET commentary = ? WHERE seq = ?",
                (ball["commentary"], ball["seq"]),
            )

            if ball["legal_ball_in_over"] == 6:
                score_over_predictions(
                    db, match_id, innings, over_index
                )

            event = {"type": "ball", **ball}
            await hub.publish(match_id, event)

            # End a T20 chase as soon as the target is passed. Also end an
            # innings after 20 overs or 10 wickets instead of simulating on.
            if innings == 2:
                first_innings = match_innings_summary(db, match_id, 1)
                second_innings = match_innings_summary(db, match_id, 2)
                innings_finished = (
                    second_innings["runs"] > first_innings["runs"]
                    or second_innings["wickets"] >= 10
                    or second_innings["legal_balls"] >= 120
                )
                if innings_finished:
                    completion = complete_match(match_id)
                    await hub.publish(
                        match_id,
                        {
                            "type": "match_completed",
                            "match_id": match_id,
                            "innings": 2,
                            "winner": completion["winner"],
                            "next_match_id": completion["next_match_id"],
                            "starts_at": completion["starts_at"],
                        },
                    )

            if settings.gemini_api_key:
                commentary_task = asyncio.create_task(
                    _update_delivery_commentary(app, ball)
                )
                app.state.commentary_tasks.add(commentary_task)
                commentary_task.add_done_callback(
                    app.state.commentary_tasks.discard
                )

            return event

    async def sync_provider_fixture(
        raw_fixture: dict[str, Any],
        allow_upcoming: bool = False,
    ) -> bool:
        # Delivery data is deliberately excluded until real provider
        # ball fields and over numbering are independently validated.
        fixture_data = dict(raw_fixture)
        fixture_data["balls"] = []

        normalized = normalize_fixture(fixture_data)
        status = normalized["status"]
        external_id = normalized["external_id"]

        existing = db.one(
            """
            SELECT * FROM matches
            WHERE source = 'sportmonks' AND external_id = ?
            """,
            (external_id,),
        )

        if status == "upcoming":
            if not allow_upcoming:
                return False

            # Never downgrade a match that has already started or finished.
            if existing and existing["status"] != "upcoming":
                return False

        elif status not in ("live", "completed"):
            return False

        now = datetime.now(timezone.utc).isoformat()

        if existing:
            match_id = existing["id"]

            new_winner = (
                normalized["winner"]
                if status == "completed"
                else existing["winner"]
            )

            values = (
                normalized["team_a"],
                normalized["team_b"],
                normalized["venue"],
                status,
                normalized["provider_status"],
                normalized["starts_at"],
                new_winner,
            )

            old_values = (
                existing["team_a"],
                existing["team_b"],
                existing["venue"],
                existing["status"],
                existing["provider_status"],
                existing["starts_at"],
                existing["winner"],
            )

            if values == old_values:
                return False

            db.execute(
                """
                UPDATE matches
                SET team_a = ?,
                    team_b = ?,
                    venue = ?,
                    status = ?,
                    provider_status = ?,
                    starts_at = ?,
                    winner = ?
                WHERE id = ? AND source = 'sportmonks'
                """,
                (*values, match_id),
            )

        else:
            match_id = f"sportmonks-{external_id}"

            db.execute(
                """
                INSERT INTO matches (
                    id, team_a, team_b, venue, status,
                    created_at, winner, starts_at, stream_url,
                    source, external_id, provider_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 'sportmonks', ?, ?)
                """,
                (
                    match_id,
                    normalized["team_a"],
                    normalized["team_b"],
                    normalized["venue"],
                    status,
                    now,
                    normalized["winner"],
                    normalized["starts_at"],
                    external_id,
                    normalized["provider_status"],
                ),
            )

        updated = db.get_match(match_id)

        if updated:
            await hub.publish(
                match_id,
                {
                    "type": "match",
                    "match": dict(updated),
                },
            )

        logger.info(
            "Sportmonks fixture synced: %s (%s)",
            external_id,
            status,
        )
        return True

    async def sportmonks_sync_loop():
        token = settings.sportmonks_api_token
        poll_interval = settings.sportmonks_poll_interval

        upcoming_refresh_seconds = 6 * 60 * 60
        next_upcoming_refresh = 0.0

        async with httpx.AsyncClient(timeout=30.0) as client:
            while True:
                try:
                    current_loop_time = asyncio.get_running_loop().time()

                    if current_loop_time >= next_upcoming_refresh:
                        today = datetime.now(timezone.utc).date()
                        end_date = today + timedelta(days=30)

                        upcoming = await fetch_fixtures_between(
                            client,
                            token,
                            today.isoformat(),
                            end_date.isoformat(),
                        )

                        inserted_or_updated = 0

                        for raw_fixture in upcoming:
                            try:
                                changed = await sync_provider_fixture(
                                    raw_fixture,
                                    allow_upcoming=True,
                                )
                                inserted_or_updated += int(changed)
                            except SportmonksError:
                                logger.exception(
                                    "Could not normalize upcoming fixture"
                                )

                        logger.info(
                            "Sportmonks upcoming refresh: fetched=%s changed=%s",
                            len(upcoming),
                            inserted_or_updated,
                        )

                        next_upcoming_refresh = (
                            current_loop_time + upcoming_refresh_seconds
                        )

                    live_fixtures = await fetch_inplay_fixtures(
                        client,
                        token,
                    )

                    changed_count = 0

                    for raw_fixture in live_fixtures:
                        try:
                            changed = await sync_provider_fixture(
                                raw_fixture,
                                allow_upcoming=False,
                            )
                            changed_count += int(changed)
                        except SportmonksError:
                            logger.exception(
                                "Could not normalize live fixture"
                            )

                    if changed_count:
                        logger.info(
                            "Sportmonks live sync: changed=%s",
                            changed_count,
                        )

                except asyncio.CancelledError:
                    raise
                except (SportmonksError, httpx.HTTPError):
                    logger.exception("Sportmonks API sync failed")
                except Exception:
                    logger.exception("Unexpected Sportmonks sync error")

                await asyncio.sleep(poll_interval)

    async def scheduler_loop():
        while True:
            await asyncio.sleep(1)
            for match_id in promote_scheduled_matches():
                await hub.publish(
                    match_id,
                    {
                        "type": "match",
                        "match": {
                            "id": match_id,
                            "status": "live",
                        },
                    },
                )

    async def simulator_loop():
        while True:
            await asyncio.sleep(settings.simulator_interval)
            for match in db.all(
                "SELECT id FROM matches WHERE status = 'live' AND source = 'simulator'"
            ):
                try:
                    await record_delivery(match["id"])
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Simulator delivery failed for match %s", match["id"])

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/auth/signup", status_code=201)
    def signup(payload: SignupRequest):
        email = payload.email.strip().lower()

        if db.one("SELECT id FROM users WHERE email = ?", (email,)):
            raise HTTPException(409, "Email is already registered.")

        role = "admin" if email in settings.admin_emails else "fan"

        name = payload.name.strip()
        if not name:
            raise HTTPException(422, "Name cannot be empty.")

        try:
            cursor = db.execute(
                """INSERT INTO users(email, name, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, datetime('now'))""",
                (email, name, hash_password(payload.password), role),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Email is already registered.") from exc

        user = db.one("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,))
        result = dict(user)
        token = issue_token(result)

        return {
            "token": token,
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": result["id"],
                "email": result["email"],
                "name": result["name"],
                "role": result["role"],
            },
        }

    @app.post("/api/auth/login")
    def login(payload: LoginRequest):
        email = payload.email.strip().lower()
        user = db.one("SELECT * FROM users WHERE email = ?", (email,))

        if user is None or not verify_password(
            payload.password, user["password_hash"]
        ):
            raise HTTPException(401, "Invalid email or password.")

        result = dict(user)
        token = issue_token(result)

        return {
            "token": token,
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": result["id"],
                "email": result["email"],
                "name": result["name"],
                "role": result["role"],
            },
        }

    @app.get("/api/auth/me")
    def authenticated_user(user: dict[str, Any] = Depends(current_user)):
        return {
            "user": {
                "id": user["id"],
                "email": user["email"],
                "name": user["name"],
                "role": user["role"],
            }
        }

    @app.get("/api/matches")
    def list_matches():
        rows = db.all("SELECT * FROM matches ORDER BY created_at DESC")
        matches = []
        for row in rows:
            latest = db.one(
                "SELECT MAX(innings) AS n FROM balls WHERE match_id = ?",
                (row["id"],),
            )
            innings = int(latest["n"] or 1)
            summary = match_innings_summary(db, row["id"], innings)
            target = None
            required_run_rate = None
            if innings >= 2:
                first = match_innings_summary(db, row["id"], 1)
                target = first["runs"] + 1
                remaining_balls = max(0, 120 - summary["legal_balls"])
                required_run_rate = (
                    round(max(0, target - summary["runs"]) * 6 / remaining_balls, 2)
                    if remaining_balls
                    else None
                )
            matches.append({
                **dict(row),
                "innings": innings,
                "score": summary["runs"],
                "wickets": summary["wickets"],
                "overs": summary["overs"],
                "run_rate": summary["run_rate"],
                "target": target,
                "required_run_rate": required_run_rate,
                "is_simulated": row["id"] == "demo" or row["id"].startswith("sim-"),
            })
        return {"matches": matches}

    @app.get("/api/matches/{match_id}")
    def match_details(match_id: str):
        match = db.get_match(match_id)

        if match is None:
            raise HTTPException(404, "Match not found.")

        latest = db.one(
            "SELECT MAX(innings) AS n FROM balls WHERE match_id = ?",
            (match_id,),
        )
        innings = int(latest["n"] or 1)
        summary = match_innings_summary(db, match_id, innings)
        target = None
        required_run_rate = None
        if innings >= 2:
            first = match_innings_summary(db, match_id, 1)
            target = first["runs"] + 1
            remaining_balls = max(0, 120 - summary["legal_balls"])
            required_run_rate = (
                round(max(0, target - summary["runs"]) * 6 / remaining_balls, 2)
                if remaining_balls
                else None
            )

        return {
            **dict(match),
            "is_simulated": match["id"] == "demo" or match["id"].startswith("sim-"),
            "score": summary["runs"],
            "wickets": summary["wickets"],
            "innings": innings,
            "overs": summary["overs"],
            "run_rate": summary["run_rate"],
            "target": target,
            "required_run_rate": required_run_rate,
        }

    @app.get("/api/matches/{match_id}/balls")
    def get_balls(
        match_id: str,
        since: int = Query(default=0, ge=0),
        limit: int = Query(default=500, ge=1, le=1000),
    ):
        if db.get_match(match_id) is None:
            raise HTTPException(404, "Match not found.")

        rows = db.ball_rows(match_id, since, limit)
        balls = serialize_balls(rows)

        next_seq = max(
            (ball["seq"] for ball in balls),
            default=since,
        )

        return {"balls": balls, "nextSeq": next_seq}

    @app.post("/api/matches", status_code=201)
    def create_match(
        payload: MatchCreateRequest,
        _user: dict[str, Any] = Depends(require_admin),
    ):
        team_a = payload.team_a.strip()
        team_b = payload.team_b.strip()
        venue = payload.venue.strip()
        if not team_a or not team_b or not venue:
            raise HTTPException(422, "Teams and venue cannot be empty.")
        if team_a.casefold() == team_b.casefold():
            raise HTTPException(422, "Choose two different teams.")

        match_id = f"sim-{uuid4().hex[:12]}"
        db.execute(
            """INSERT INTO matches(
                id, team_a, team_b, venue, status, stream_url, created_at
            ) VALUES (?, ?, ?, ?, 'live', ?, datetime('now'))""",
            (match_id, team_a, team_b, venue, payload.stream_url),
        )
        return {
            "match": {
                "id": match_id,
                "team_a": team_a,
                "team_b": team_b,
                "venue": venue,
                "status": "live",
                "is_simulated": True,
                "stream_url": payload.stream_url,
            }
        }

    @app.post("/api/matches/{match_id}/predictions", status_code=201)
    async def submit_prediction(
        match_id: str,
        payload: PredictionRequest,
        user: dict[str, Any] = Depends(current_user),
    ):
        if db.get_match(match_id) is None:
            raise HTTPException(404, "Match not found.")

        if payload.bucket not in ("0-5", "6-10", "11+"):
            raise HTTPException(422, "Invalid prediction bucket.")

        try:
            async with event_lock:
                with db.transaction() as connection:
                    latest = connection.execute(
                        "SELECT MAX(innings) AS n FROM balls WHERE match_id = ?",
                        (match_id,),
                    ).fetchone()
                    current_innings = int(latest["n"] or 1)
                    if payload.innings != current_innings:
                        raise HTTPException(422, "That innings has not started.")

                    last_over = connection.execute(
                        "SELECT MAX(over_index) AS n FROM balls "
                        "WHERE match_id = ? AND innings = ?",
                        (match_id, payload.innings),
                    ).fetchone()
                    next_over = int(last_over["n"]) + 2 if last_over["n"] is not None else 1
                    if payload.over < next_over:
                        raise HTTPException(409, "This over is already locked.")
                    if payload.over > next_over:
                        raise HTTPException(422, "Predictions are only open for the next over.")

                    cursor = connection.execute(
                        """INSERT INTO predictions(
                            match_id, user_id, innings, over_number,
                            bucket, created_at
                        ) VALUES (?, ?, ?, ?, ?, datetime('now'))""",
                        (
                            match_id,
                            user["id"],
                            payload.innings,
                            payload.over,
                            payload.bucket,
                        ),
                    )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Prediction already submitted.") from exc

        return {
            "id": cursor.lastrowid,
            "match_id": match_id,
            "innings": payload.innings,
            "over": payload.over,
            "bucket": payload.bucket,
            "message": "Prediction submitted.",
        }

    @app.get("/api/matches/{match_id}/leaderboard")
    def leaderboard(match_id: str):
        if db.get_match(match_id) is None:
            raise HTTPException(404, "Match not found.")

        rows = db.all(
            """SELECT u.id AS user_id, u.name,
            COALESCE(SUM(p.points), 0) AS points,
            COALESCE(SUM(CASE WHEN p.points = 10 THEN 1 ELSE 0 END), 0) AS correct_predictions,
            COUNT(p.id) AS predictions
            FROM users u
            JOIN predictions p ON p.user_id = u.id
            WHERE p.match_id = ?
            GROUP BY u.id, u.name
            ORDER BY points DESC, u.name ASC""",
            (match_id,),
        )

        return {"leaderboard": [dict(row) for row in rows]}

    @app.get("/api/matches/{match_id}/chat")
    def get_chat(match_id: str, limit: int = Query(default=50, ge=1, le=100)):
        if db.get_match(match_id) is None:
            raise HTTPException(404, "Match not found.")
        rows = db.all(
            """SELECT id AS chatId, match_id, user_id, name, text, created_at
            FROM chat_messages WHERE match_id = ?
            ORDER BY id DESC LIMIT ?""",
            (match_id, limit),
        )
        messages = []
        for row in reversed(rows):
            message = dict(row)
            if moderation_reason(message["text"]):
                message["text"] = "Message hidden by moderation."
            messages.append(message)
        return {"messages": messages}

    @app.post("/api/matches/{match_id}/chat", status_code=201)
    async def send_chat(
        match_id: str,
        payload: ChatRequest,
        user: dict[str, Any] = Depends(current_user),
    ):
        if db.get_match(match_id) is None:
            raise HTTPException(404, "Match not found.")

        text = payload.text.strip()
        if not text:
            raise HTTPException(422, "Message cannot be empty.")

        reason = moderation_reason(text)
        if reason:
            raise HTTPException(422, reason)

        if not chat_limiter.allow(int(user["id"])):
            raise HTTPException(429, "Chat rate limit exceeded.")

        if settings.gemini_api_key:
            reason = await asyncio.to_thread(
                moderation_reason,
                text,
                settings.gemini_api_key,
                settings.gemini_model,
            )
            if reason:
                raise HTTPException(422, reason)

        async with event_lock:
            cursor = db.execute(
                """INSERT INTO chat_messages(
                    match_id, user_id, name, text, created_at
                ) VALUES (?, ?, ?, ?, datetime('now'))""",
                (match_id, user["id"], user["name"], text),
            )
            row = db.one(
                "SELECT id, match_id, user_id, name, text, created_at "
                "FROM chat_messages WHERE id = ?",
                (cursor.lastrowid,),
            )
            message = {"chatId": row["id"], **dict(row)}
            await hub.publish(
                match_id,
                {"type": "chat", "message": message},
            )

        return {"message": message}

    @app.post("/api/matches/{match_id}/ask")
    def ask_match(
        match_id: str,
        payload: AskRequest,
        _user: dict[str, Any] = Depends(current_user),
    ):
        if db.get_match(match_id) is None:
            raise HTTPException(404, "Match not found.")
        result = answer_match_question(
            db,
            match_id,
            payload.question,
            settings.gemini_api_key,
            settings.gemini_model,
        )
        return result

    @app.post("/api/matches/{match_id}/simulate")
    async def simulate(
        match_id: str,
        payload: SimulateRequest,
        _user: dict[str, Any] = Depends(require_admin),
    ):
        if db.get_match(match_id) is None:
            raise HTTPException(404, "Match not found.")

        events = []

        for _ in range(payload.count):
            event = await record_delivery(match_id)
            events.append(event)

            if event["type"] != "ball":
                break

        return {"balls": events}

    @app.websocket("/ws")
    async def match_websocket(
        websocket: WebSocket,
        matchId: str = Query(default="demo", min_length=1),
        since: int = Query(default=0, ge=0),
    ):
        if db.get_match(matchId) is None:
            await websocket.close(code=1008)
            return

        await websocket.accept()

        try:
            async with event_lock:
                replay = [
                    {"type": "ball", **ball}
                    for ball in serialize_balls(db.ball_rows(matchId, since))
                ]
                await hub.replay_then_subscribe(matchId, websocket, replay)

            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            await hub.unsubscribe(matchId, websocket)

    return app


async def _update_delivery_commentary(app: FastAPI, ball: dict[str, Any]) -> None:
    settings: Settings = app.state.settings
    try:
        commentary = await asyncio.to_thread(
            generate_ball_commentary,
            ball,
            settings.gemini_api_key,
            settings.gemini_model,
        )
        if commentary == ball["commentary"]:
            return

        app.state.db.execute(
            "UPDATE balls SET commentary = ? WHERE seq = ?",
            (commentary, ball["seq"]),
        )
        await app.state.hub.publish(
            ball["match_id"],
            {
                "type": "commentary",
                "seq": ball["seq"],
                "commentary": commentary,
            },
        )
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Could not save generated commentary for ball %s", ball["seq"])


app = create_app()
