
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()

        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

        self.connection = sqlite3.connect(
            path,
            check_same_thread=False,
        )
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")

        if path != ":memory:":
            self.connection.execute("PRAGMA journal_mode = WAL")

    def initialize(self) -> None:
        with self._lock, self.connection:
            self.connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'fan',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS matches (
                    id TEXT PRIMARY KEY,
                    team_a TEXT NOT NULL,
                    team_b TEXT NOT NULL,
                    venue TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS balls (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    match_id TEXT NOT NULL REFERENCES matches(id),
                    innings INTEGER NOT NULL,
                    over_index INTEGER NOT NULL,
                    delivery_in_over INTEGER NOT NULL,
                    legal_ball_in_over INTEGER NOT NULL,
                    legal_ball INTEGER NOT NULL,
                    batter_runs INTEGER NOT NULL,
                    extras INTEGER NOT NULL,
                    total_runs INTEGER NOT NULL,
                    extra_type TEXT,
                    wicket INTEGER NOT NULL DEFAULT 0,
                    commentary TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS ix_balls_match_seq
                ON balls(match_id, seq);

                CREATE INDEX IF NOT EXISTS ix_balls_match_innings_over
                ON balls(match_id, innings, over_index);

                CREATE TABLE IF NOT EXISTS predictions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    match_id TEXT NOT NULL REFERENCES matches(id),
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    innings INTEGER NOT NULL,
                    over_number INTEGER NOT NULL,
                    bucket TEXT NOT NULL,
                    points INTEGER,
                    scored INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE(match_id, user_id, innings, over_number)
                );

                CREATE INDEX IF NOT EXISTS ix_predictions_match_innings_over
                ON predictions(match_id, innings, over_number);

                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    match_id TEXT NOT NULL REFERENCES matches(id),
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    name TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS ix_chat_match_id
                ON chat_messages(match_id, id);
                """
            )

            migrations = {
                "winner": (
                    "matches",
                    "ALTER TABLE matches ADD COLUMN winner TEXT",
                ),
                "starts_at": (
                    "matches",
                    "ALTER TABLE matches ADD COLUMN starts_at TEXT",
                ),
                "stream_url": (
                    "matches",
                    "ALTER TABLE matches ADD COLUMN stream_url TEXT",
                ),
                "source": (
                    "matches",
                    "ALTER TABLE matches ADD COLUMN source TEXT NOT NULL DEFAULT 'simulator'",
                ),
                "external_id": (
                    "matches",
                    "ALTER TABLE matches ADD COLUMN external_id TEXT",
                ),
                "provider_status": (
                    "matches",
                    "ALTER TABLE matches ADD COLUMN provider_status TEXT",
                ),
                "source_id": (
                    "balls",
                    "ALTER TABLE balls ADD COLUMN source_id TEXT",
                ),
                "boundary": (
                    "balls",
                    "ALTER TABLE balls ADD COLUMN boundary TEXT",
                ),
            }

            for name, (table, sql) in migrations.items():
                columns = {
                    row["name"]
                    for row in self.connection.execute(
                        f"PRAGMA table_info({table})"
                    )
                }

                if name not in columns:
                    self.connection.execute(sql)

            self.connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS ux_matches_source_external
                ON matches(source, external_id)
                WHERE external_id IS NOT NULL
                """
            )

            self.connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS ux_balls_match_source
                ON balls(match_id, source_id)
                WHERE source_id IS NOT NULL
                """
            )

            self.connection.execute(
                """
                INSERT OR IGNORE INTO matches(
                    id, team_a, team_b, venue, status, created_at
                )
                VALUES (
                    'demo',
                    'Mumbai Strikers',
                    'Chennai Kings',
                    'Wankhede Stadium',
                    'live',
                    ?
                )
                """,
                (utc_now(),),
            )

    def close(self) -> None:
        with self._lock:
            self.connection.close()

    def execute(
        self,
        sql: str,
        params: tuple[Any, ...] = (),
    ) -> sqlite3.Cursor:
        with self._lock, self.connection:
            return self.connection.execute(sql, params)

    def one(
        self,
        sql: str,
        params: tuple[Any, ...] = (),
    ) -> sqlite3.Row | None:
        with self._lock:
            return self.connection.execute(sql, params).fetchone()

    def all(
        self,
        sql: str,
        params: tuple[Any, ...] = (),
    ) -> list[sqlite3.Row]:
        with self._lock:
            return self.connection.execute(sql, params).fetchall()

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection, None, None]:
        with self._lock:
            self.connection.execute("BEGIN IMMEDIATE")

            try:
                yield self.connection
            except BaseException:
                self.connection.rollback()
                raise
            else:
                self.connection.commit()

    def get_match(self, match_id: str) -> sqlite3.Row | None:
        return self.one(
            "SELECT * FROM matches WHERE id = ?",
            (match_id,),
        )

    def ball_rows(
        self,
        match_id: str,
        since: int = 0,
        limit: int | None = None,
    ) -> list[sqlite3.Row]:
        sql = """
            SELECT *
            FROM balls
            WHERE match_id = ? AND seq > ?
            ORDER BY seq
        """

        params: tuple[Any, ...] = (match_id, since)

        if limit is not None:
            sql += " LIMIT ?"
            params += (limit,)

        return self.all(sql, params)

    def insert_ball(
        self,
        match_id: str,
        innings: int,
        over_index: int,
        legal_ball: int,
        batter_runs: int,
        extras: int,
        extra_type: str | None,
        wicket: bool,
        commentary: str,
        source_id: str | None = None,
        boundary: str | None = None,
    ) -> dict[str, Any]:

        with self._lock, self.connection:
            if source_id is not None:
                existing = self.connection.execute(
                    """
                    SELECT *
                    FROM balls
                    WHERE match_id = ? AND source_id = ?
                    """,
                    (match_id, source_id),
                ).fetchone()

                if existing is not None:
                    result = dict(existing)
                    result["legal_ball"] = bool(result["legal_ball"])
                    result["wicket"] = bool(result["wicket"])
                    result["over"] = (
                        f"{result['over_index'] + 1}."
                        f"{result['legal_ball_in_over']}"
                    )
                    return result

            previous = self.connection.execute(
                """
                SELECT
                    COUNT(*) AS n,
                    COALESCE(SUM(legal_ball), 0) AS legal_n
                FROM balls
                WHERE match_id = ?
                  AND innings = ?
                  AND over_index = ?
                """,
                (match_id, innings, over_index),
            ).fetchone()

            total = batter_runs + extras

            cursor = self.connection.execute(
                """
                INSERT INTO balls(
                    match_id,
                    innings,
                    over_index,
                    delivery_in_over,
                    legal_ball_in_over,
                    legal_ball,
                    batter_runs,
                    extras,
                    total_runs,
                    extra_type,
                    wicket,
                    commentary,
                    created_at,
                    source_id,
                    boundary
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    match_id,
                    innings,
                    over_index,
                    int(previous["n"]) + 1,
                    int(previous["legal_n"]) + int(legal_ball),
                    legal_ball,
                    batter_runs,
                    extras,
                    total,
                    extra_type,
                    int(wicket),
                    commentary,
                    utc_now(),
                    source_id,
                    boundary,
                ),
            )

            row = self.connection.execute(
                "SELECT * FROM balls WHERE seq = ?",
                (cursor.lastrowid,),
            ).fetchone()

            result = dict(row)
            result["legal_ball"] = bool(result["legal_ball"])
            result["wicket"] = bool(result["wicket"])
            result["over"] = (
                f"{over_index + 1}."
                f"{result['legal_ball_in_over']}"
            )

            return result


def sum_legal_balls(
    db: Database,
    match_id: str,
    innings: int,
    over_index: int,
) -> int:
    row = db.one(
        """
        SELECT COALESCE(SUM(legal_ball), 0) AS n
        FROM balls
        WHERE match_id = ?
          AND innings = ?
          AND over_index = ?
        """,
        (match_id, innings, over_index),
    )

    return int(row["n"])


def serialize_ball(
    row: sqlite3.Row | dict[str, Any],
) -> dict[str, Any]:
    result = dict(row)

    result["legal_ball"] = bool(result["legal_ball"])
    result["wicket"] = bool(result["wicket"])

    result["over"] = (
        f"{result['over_index'] + 1}."
        f"{result['legal_ball_in_over']}"
    )

    return result
