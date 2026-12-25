
from __future__ import annotations

from typing import Any

import httpx


SPORTMONKS_BASE_URL = "https://cricket.sportmonks.com/api/v2.0"


COMPLETED_STATUSES = {
    "finished",
    "finish",
    "complete",
    "completed",
    "abandoned",
    "cancelled",
    "canceled",
    "no result",
    "no-result",
    "walkover",
}

UPCOMING_STATUSES = {
    "ns",
    "not started",
    "not-started",
    "scheduled",
    "fixture",
    "upcoming",
    "tba",
}

LIVE_STATUSES = {
    "live",
    "1st innings",
    "2nd innings",
    "3rd innings",
    "4th innings",
    "innings break",
    "break",
    "lunch",
    "tea",
    "stumps",
    "rain delay",
    "delayed",
    "drinks",
}


class SportmonksError(Exception):
    def __init__(
        self,
        message: str,
        *,
        rate_limited: bool = False,
    ):
        super().__init__(message)
        self.rate_limited = rate_limited


async def _fetch_fixtures(
    client: httpx.AsyncClient,
    api_token: str,
    endpoint: str,
    params: dict[str, Any],
) -> list[dict[str, Any]]:

    if not api_token or not api_token.strip():
        raise SportmonksError(
            "Sportmonks API token is not configured."
        )

    request_params = {
        "api_token": api_token,
        **params,
    }

    try:
        response = await client.get(
            f"{SPORTMONKS_BASE_URL}/{endpoint}",
            params=request_params,
        )
        response.raise_for_status()

    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            raise SportmonksError(
                "Sportmonks rate limit reached (HTTP 429).",
                rate_limited=True,
            ) from None

        try:
            error_payload = exc.response.json()
        except ValueError:
            error_payload = {}

        provider_message = (
            error_payload.get("message")
            if isinstance(error_payload, dict)
            else None
        )

        if isinstance(provider_message, dict):
            provider_message = provider_message.get("message")

        if isinstance(provider_message, str):
            if "too many attempts" in provider_message.casefold():
                raise SportmonksError(
                    "Sportmonks rate limit reached.",
                    rate_limited=True,
                ) from None

        raise SportmonksError(
            f"Sportmonks returned HTTP {exc.response.status_code}."
        ) from None

    except httpx.RequestError as exc:
        raise SportmonksError(
            f"Sportmonks request failed ({type(exc).__name__})."
        ) from None

    try:
        payload = response.json()
    except ValueError:
        raise SportmonksError(
            "Sportmonks returned invalid JSON."
        ) from None

    if not isinstance(payload, dict):
        raise SportmonksError(
            "Sportmonks returned an unexpected response."
        )

    fixtures = payload.get("data")

    if not isinstance(fixtures, list):
        raise SportmonksError(
            "Sportmonks returned an unexpected response shape."
        )

    if not all(isinstance(item, dict) for item in fixtures):
        raise SportmonksError(
            "Sportmonks returned an invalid fixture entry."
        )

    return fixtures


async def fetch_inplay_fixtures(
    client: httpx.AsyncClient,
    api_token: str,
) -> list[dict[str, Any]]:
    return await _fetch_fixtures(
        client,
        api_token,
        "livescores",
        {
            "include": "localteam,visitorteam,venue,runs,balls",
        },
    )


async def fetch_fixtures_between(
    client: httpx.AsyncClient,
    api_token: str,
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    """Fetch fixtures scheduled within an inclusive date range."""

    return await _fetch_fixtures(
        client,
        api_token,
        "fixtures",
        {
            "include": "localteam,visitorteam,venue,runs,balls",
            "filter[starts_between]": f"{start_date},{end_date}",
        },
    )


def get_fixture_status(
    fixture: dict[str, Any],
) -> str:

    raw_status = str(
        fixture.get("status") or ""
    ).strip()

    normalized_status = raw_status.casefold()

    if normalized_status in UPCOMING_STATUSES:
        return "upcoming"

    if normalized_status in COMPLETED_STATUSES:
        return "completed"

    if normalized_status in LIVE_STATUSES:
        return "live"

    # Unknown statuses are never automatically marked LIVE.
    return "upcoming"


def normalize_fixture(
    fixture: dict[str, Any],
) -> dict[str, Any]:

    fixture_id = fixture.get("id")
    localteam = fixture.get("localteam")
    visitorteam = fixture.get("visitorteam")
    venue = fixture.get("venue")

    if (
        fixture_id is None
        or not isinstance(localteam, dict)
        or not isinstance(visitorteam, dict)
    ):
        raise SportmonksError(
            "A fixture is missing its ID or included team data."
        )

    if not localteam.get("name") or not visitorteam.get("name"):
        raise SportmonksError(
            f"Fixture {fixture_id} has no team names."
        )

    raw_status = str(
        fixture.get("status") or ""
    ).strip()

    status = get_fixture_status(fixture)

    winner_team_id = fixture.get("winner_team_id")

    if winner_team_id is None:
        winner = None

    elif str(winner_team_id) == str(localteam.get("id")):
        winner = str(localteam["name"])

    elif str(winner_team_id) == str(visitorteam.get("id")):
        winner = str(visitorteam["name"])

    else:
        winner = None

    raw_balls = fixture.get("balls")

    if raw_balls is None:
        raw_balls = []

    if not isinstance(raw_balls, list):
        raise SportmonksError(
            f"Fixture {fixture_id} has an invalid balls field."
        )

    deliveries = [
        normalize_delivery(ball)
        for ball in raw_balls
    ]

    deliveries.sort(
        key=lambda ball: (
            ball["innings"],
            ball["over_index"],
            ball["ball_order"],
            ball["source_order"],
        )
    )

    return {
        "external_id": str(fixture_id),
        "team_a": str(localteam["name"]),
        "team_b": str(visitorteam["name"]),
        "team_a_id": localteam.get("id"),
        "team_b_id": visitorteam.get("id"),
        "venue": (
            str(venue.get("name"))
            if isinstance(venue, dict) and venue.get("name")
            else "Venue not provided"
        ),
        "status": status,
        "provider_status": raw_status,
        "starts_at": (
            fixture.get("starting_at")
            if status == "upcoming"
            else None
        ),
        "winner": winner,
        "deliveries": deliveries,
    }


def safe_int(
    value: Any,
    default: int = 0,
) -> int:

    if value is None:
        return default

    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalize_delivery(
    ball: Any,
) -> dict[str, Any]:

    if not isinstance(ball, dict) or ball.get("id") is None:
        raise SportmonksError(
            "A provider delivery is missing its stable ID."
        )

    score = ball.get("score")

    if not isinstance(score, dict):
        raise SportmonksError(
            f"Provider delivery {ball['id']} has no score data."
        )

    scoreboard = str(
        ball.get("scoreboard") or ""
    ).strip()

    if (
        len(scoreboard) < 2
        or scoreboard[0].upper() != "S"
        or not scoreboard[1:].isdigit()
    ):
        raise SportmonksError(
            f"Provider delivery {ball['id']} has an unknown innings."
        )

    raw_ball_number = ball.get("ball")

    try:
        ball_order = float(raw_ball_number)

        if ball_order < 0:
            raise ValueError

        over_index = int(
            str(raw_ball_number).split(".", 1)[0]
        )

    except (TypeError, ValueError):
        raise SportmonksError(
            f"Provider delivery {ball['id']} has an invalid ball number."
        ) from None

    source_id = str(ball["id"])

    try:
        source_order = int(ball["id"])
    except (TypeError, ValueError):
        source_order = 0

    batter_score = safe_int(score.get("runs"))
    byes = safe_int(score.get("bye"))
    leg_byes = safe_int(score.get("leg_bye"))
    no_ball_runs = safe_int(score.get("noball_runs"))
    no_ball_count = safe_int(score.get("noball"))

    is_no_ball = (
        no_ball_count > 0
        or no_ball_runs > 0
    )

    is_wide = (
        score.get("ball") is False
        and not is_no_ball
    )

    if is_wide:
        batter_runs = 0
        extras = batter_score + byes + leg_byes
        extra_type = "wide"

    elif is_no_ball:
        batter_runs = max(
            0,
            batter_score - no_ball_runs,
        )
        extras = no_ball_runs + byes + leg_byes
        extra_type = "no_ball"

    else:
        batter_runs = batter_score
        extras = byes + leg_byes

        if byes:
            extra_type = "bye"

        elif leg_byes:
            extra_type = "leg_bye"

        else:
            extra_type = None

    legal_ball = (
        bool(score.get("ball", True))
        and not is_no_ball
        and not is_wide
    )

    if bool(score.get("four")):
        boundary = "four"

    elif bool(score.get("six")):
        boundary = "six"

    else:
        boundary = None

    return {
        "source_id": source_id,
        "source_order": source_order,
        "innings": int(scoreboard[1:]),
        "over_index": over_index,
        "ball_order": ball_order,
        "legal_ball": legal_ball,
        "batter_runs": batter_runs,
        "boundary": boundary,
        "extras": extras,
        "extra_type": extra_type,
        "wicket": (
            bool(score.get("is_wicket"))
            or bool(score.get("out"))
        ),
    }
