
import logging

from app.ai.gemini_client import generate_text
from app.database import Database
from app.services.scoring_service import match_innings_summary


logger = logging.getLogger(__name__)


def answer_match_question(
    db: Database,
    match_id: str,
    question: str,
    api_key: str = "",
    model: str = "gemini-3.5-flash-lite",
) -> dict[str, object]:

    # 1. Verify match exists
    match = db.get_match(match_id)

    if match is None:
        return {
            "answer": "I cannot find that match in the available match data.",
            "grounded": False,
            "source": "database",
        }

    # 2. Get current innings
    latest = db.one(
        """
        SELECT MAX(innings) AS n
        FROM balls
        WHERE match_id = ?
        """,
        (match_id,),
    )

    innings = int(latest["n"] or 1)

    # 3. Identify batting team
    batting_team = (
        match["team_a"] if innings % 2 == 1
        else match["team_b"]
    )

    # 4. Get verified score summary
    summary = match_innings_summary(
        db,
        match_id,
        innings,
    )

    # 5. Get recent deliveries
    recent_rows = db.all(
        """
        SELECT
            innings,
            over_index,
            legal_ball_in_over,
            batter_runs,
            extras,
            total_runs,
            extra_type,
            wicket
        FROM balls
        WHERE match_id = ?
        ORDER BY seq DESC
        LIMIT 12
        """,
        (match_id,),
    )

    recent_balls = [
        dict(row)
        for row in reversed(recent_rows)
    ]

    text = question.casefold()
    unavailable = {
        "answer": "Player-by-player statistics are not available in the stored match data.",
        "grounded": False,
        "source": "database",
    }
    if any(term in text for term in ("top scorer", "highest scorer", "most runs", "most wickets", "top bowler")):
        return unavailable

    previous_over = None
    if "previous over" in text or "last over" in text:
        rows = db.all(
            """SELECT over_index, SUM(total_runs) AS runs, SUM(wicket) AS wickets
            FROM balls WHERE match_id = ? AND innings = ?
            GROUP BY over_index
            HAVING SUM(legal_ball) >= 6
            ORDER BY over_index DESC LIMIT 1""",
            (match_id, innings),
        )
        previous_over = dict(rows[0]) if rows else None

    supported_question = any(
        term in text
        for term in (
            "run rate", "run-rate", "runrate", "wicket", "out", "dismiss",
            "over", "ball", "score", "runs", "how many", "venue", "where",
            "team", "playing", "versus", "against", "situation", "innings",
            "status",
        )
    )
    if not supported_question:
        return {
            "answer": "I cannot answer that from the match data currently available.",
            "grounded": False,
            "source": "database",
        }

    # 6. Generate answer using Gemini
    if api_key:

        prompt = f"""
You are Krikbuzz Live's cricket match assistant.

Answer the user's question using ONLY the verified
match information provided below.

MATCH INFORMATION:

Match ID: {match_id}
Team A: {match['team_a']}
Team B: {match['team_b']}
Venue: {match['venue']}
Match status: {match['status']}

Current innings: {innings}
Current batting team: {batting_team}

CURRENT SCORE:
Runs: {summary['runs']}
Wickets: {summary['wickets']}
Overs: {summary['overs']}
Run rate: {summary['run_rate']}
Previous completed over: {previous_over or "No completed over is available."}

RECENT DELIVERIES:
{recent_balls}

USER QUESTION:
{question}

STRICT RULES:
1. Use only the supplied match data.
2. Never invent player names or statistics.
3. Never invent scores, wickets or match events.
4. If information is unavailable, clearly say so.
5. Answer in simple, natural English.
6. Keep the answer short and useful.
7. Do not confuse innings number with over number.
8. Return only the answer.
"""

        try:
            result = generate_text(
                prompt,
                api_key,
                model,
            )

            if result:
                return {
                    "answer": result,
                    "grounded": True,
                    "source": "gemini",
                }

        except Exception as exc:
            logger.exception(
                "Gemini Ask Match failed: %s: %s",
                type(exc).__name__,
                exc,
            )

    # 7. Rule-based fallback

    if any(
        term in text
        for term in ("run rate", "run-rate", "runrate")
    ):
        answer = (
            f"The current run rate is "
            f"{summary['run_rate']} runs per over."
        )

    elif "previous over" in text or "last over" in text:
        if previous_over is None:
            answer = "No completed over is available in this innings yet."
        else:
            answer = (
                f"Over {int(previous_over['over_index']) + 1} added "
                f"{int(previous_over['runs'])} runs and "
                f"{int(previous_over['wickets'])} wickets."
            )

    elif "over" in text or "ball" in text:
        answer = (
            f"Innings {innings} has used {summary['overs']} overs "
            f"({summary['legal_balls']} legal balls)."
        )

    elif any(
        term in text
        for term in ("wicket", "out", "dismiss")
    ):
        answer = (
            f"{batting_team} have lost "
            f"{summary['wickets']} wickets "
            f"for {summary['runs']} runs."
        )

    elif any(
        term in text
        for term in ("score", "runs", "how many")
    ):
        answer = (
            f"{batting_team} have scored "
            f"{summary['runs']}/{summary['wickets']} "
            f"from {summary['overs']} overs "
            f"in innings {innings}."
        )

    elif "situation" in text or "innings" in text:
        answer = (
            f"{batting_team} are {summary['runs']}/{summary['wickets']} "
            f"after {summary['overs']} overs, scoring at "
            f"{summary['run_rate']} runs per over."
        )

    elif "venue" in text or "where" in text:
        answer = (
            f"The recorded venue is {match['venue']}."
        )

    elif any(
        term in text
        for term in ("team", "playing", "versus", "against")
    ):
        answer = (
            f"The listed teams are "
            f"{match['team_a']} and {match['team_b']}."
        )

    else:
        answer = (
            f"The match status is {match['status']}; the current innings "
            f"is {innings}."
        )

    return {
        "answer": answer,
        "grounded": True,
        "source": "fallback",
    }
