from typing import Any

from app.database import Database, serialize_ball

BUCKETS = ("0-5", "6-10", "11+")


def bucket_for_runs(runs: int) -> str:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_over_predictions(db: Database, match_id: str, innings: int, over_index: int) -> None:
    runs_row = db.one(
        """SELECT COALESCE(SUM(total_runs), 0) AS runs FROM balls
        WHERE match_id = ? AND innings = ? AND over_index = ?""",
        (match_id, innings, over_index),
    )
    actual_index = BUCKETS.index(bucket_for_runs(int(runs_row["runs"])))
    rows = db.all(
        """SELECT id, bucket FROM predictions
        WHERE match_id = ? AND innings = ? AND over_number = ? AND scored = 0""",
        (match_id, innings, over_index + 1),
    )
    for prediction in rows:
        try:
            predicted_index = BUCKETS.index(prediction["bucket"])
        except ValueError:
            points = 0
        else:
            points = 10 if predicted_index == actual_index else 3 if abs(predicted_index - actual_index) == 1 else 0
        db.execute("UPDATE predictions SET points = ?, scored = 1 WHERE id = ?", (points, prediction["id"]))


def match_innings_summary(db: Database, match_id: str, innings: int) -> dict[str, Any]:
    row = db.one(
        """SELECT COALESCE(SUM(total_runs), 0) AS runs,
        COALESCE(SUM(wicket), 0) AS wickets,
        COALESCE(SUM(legal_ball), 0) AS legal_balls
        FROM balls WHERE match_id = ? AND innings = ?""",
        (match_id, innings),
    )
    legal_balls = int(row["legal_balls"])
    runs = int(row["runs"])
    return {
        "innings": innings,
        "runs": runs,
        "wickets": int(row["wickets"]),
        "legal_balls": legal_balls,
        "overs": f"{legal_balls // 6}.{legal_balls % 6}",
        "run_rate": round(runs * 6 / legal_balls, 2) if legal_balls else 0.0,
    }


def serialize_balls(rows: list[Any]) -> list[dict[str, Any]]:
    return [serialize_ball(row) for row in rows]