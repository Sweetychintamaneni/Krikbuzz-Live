import asyncio
import time
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

import app.main as main_module
from app.config import Settings
from app.main import create_app
from app.services.sportmonks_service import (
    SportmonksError,
    fetch_inplay_fixtures,
    normalize_delivery,
    normalize_fixture,
)


def test_normalize_delivery_preserves_extra_and_legal_ball_scoring():
    boundary = normalize_delivery(
        {
            "id": 10,
            "ball": 1.2,
            "scoreboard": "S1",
            "score": {
                "runs": 4,
                "four": True,
                "bye": 0,
                "leg_bye": 0,
                "noball": 0,
                "noball_runs": 0,
                "ball": True,
                "is_wicket": False,
            },
        }
    )
    no_ball = normalize_delivery(
        {
            "id": 11,
            "ball": 1.3,
            "scoreboard": "S1",
            "score": {
                "runs": 5,
                "four": True,
                "bye": 0,
                "leg_bye": 0,
                "noball": 1,
                "noball_runs": 1,
                "ball": True,
                "is_wicket": False,
            },
        }
    )
    wide = normalize_delivery(
        {
            "id": 12,
            "ball": 1.4,
            "scoreboard": "S1",
            "score": {
                "runs": 1,
                "bye": 0,
                "leg_bye": 0,
                "noball": 0,
                "noball_runs": 0,
                "ball": False,
                "is_wicket": False,
            },
        }
    )

    assert (boundary["batter_runs"], boundary["extras"], boundary["legal_ball"]) == (
        4,
        0,
        True,
    )
    assert boundary["boundary"] == "four"
    assert normalize_delivery(
        {
            "id": 13,
            "ball": 1.5,
            "scoreboard": "S1",
            "score": {
                "runs": 6,
                "six": True,
                "ball": True,
                "is_wicket": False,
            },
        }
    )["boundary"] == "six"
    assert (no_ball["batter_runs"], no_ball["extras"], no_ball["legal_ball"]) == (
        4,
        1,
        False,
    )
    assert (wide["batter_runs"], wide["extras"], wide["extra_type"]) == (
        0,
        1,
        "wide",
    )


def test_normalize_fixture_sorts_deliveries_by_innings_and_provider_id():
    fixture = {
        "id": 7,
        "live": True,
        "status": "2nd Innings",
        "localteam": {"id": 1, "name": "Harbour XI"},
        "visitorteam": {"id": 2, "name": "Valley XI"},
        "venue": {"name": "Demo Ground"},
        "balls": [
            {
                "id": 12,
                "ball": 0.1,
                "scoreboard": "S2",
                "score": {"runs": 0, "ball": True},
            },
            {
                "id": 10,
                "ball": 0.1,
                "scoreboard": "S1",
                "score": {"runs": 1, "ball": True},
            },
            {
                "id": 11,
                "ball": 0.1,
                "scoreboard": "S1",
                "score": {"runs": 0, "ball": False},
            },
        ],
    }

    normalized = normalize_fixture(fixture)

    assert normalized["status"] == "live"
    assert normalized["provider_status"] == "2nd Innings"
    assert [ball["source_id"] for ball in normalized["deliveries"]] == [
        "10",
        "11",
        "12",
    ]


def test_fetch_inplay_fixtures_uses_server_token_and_requested_includes():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"data": [{"id": 44}]})

    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_inplay_fixtures(client, "test-only-token")

    fixtures = asyncio.run(fetch())

    assert fixtures == [{"id": 44}]
    assert requests[0].url.path.endswith("/livescores")
    assert requests[0].url.params["include"] == "localteam,visitorteam,venue,runs,balls"
    assert requests[0].url.params["api_token"] == "test-only-token"


def test_fetch_inplay_fixtures_identifies_provider_rate_limit():
    async def fetch():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _request: httpx.Response(
                    400,
                    json={"message": {"message": "Too Many Attempts."}},
                )
            )
        ) as client:
            return await fetch_inplay_fixtures(client, "test-only-token")

    try:
        asyncio.run(fetch())
    except SportmonksError as exc:
        assert exc.rate_limited is True
        assert "rate limit" in str(exc).lower()
    else:
        raise AssertionError("The provider rate limit should be reported.")


def test_provider_poll_persists_fixture_ball_once(monkeypatch):
    fetch_count = 0

    async def fake_fetch(_client, api_token):
        nonlocal fetch_count
        fetch_count += 1
        assert api_token == "test-only-token"
        return [
            {
                "id": 502,
                "live": True,
                "status": "Innings Break",
                "localteam": {"id": 1, "name": "Harbour XI"},
                "visitorteam": {"id": 2, "name": "Valley XI"},
                "venue": {"name": "Demo Ground"},
                "balls": [
                    {
                        "id": 881,
                        "ball": 0.1,
                        "scoreboard": "S1",
                        "score": {
                            "runs": 4,
                            "four": True,
                            "bye": 0,
                            "leg_bye": 0,
                            "noball": 0,
                            "noball_runs": 0,
                            "ball": True,
                            "is_wicket": False,
                        },
                    }
                ],
            }
        ]

    monkeypatch.setattr(main_module, "fetch_inplay_fixtures", fake_fetch)
    settings = Settings(
        ":memory:",
        "test-secret",
        frozenset(),
        False,
        2.2,
        sportmonks_api_token="test-only-token",
        sportmonks_poll_interval=0.1,
    )

    with TestClient(create_app(settings=settings)) as client:
        match = None
        for _ in range(50):
            matches = client.get("/api/matches").json()["matches"]
            match = next(
                (item for item in matches if item["id"] == "sportmonks-502"),
                None,
            )
            if match:
                break
            time.sleep(0.02)

        assert match is not None
        for _ in range(50):
            if fetch_count >= 2:
                break
            time.sleep(0.02)
        assert match["is_simulated"] is False
        assert match["status"] == "live"
        assert match["provider_status"] == "Innings Break"
        assert (match["score"], match["wickets"], match["overs"]) == (4, 0, "0.1")
        status = client.get("/api/provider/status").json()
        assert status["configured"] is True
        assert status["last_error"] is None
        assert "SPORTMONKS_API_TOKEN" not in str(status)
        balls = client.get("/api/matches/sportmonks-502/balls").json()["balls"]
        assert [ball["source_id"] for ball in balls] == ["881"]
        assert balls[0]["boundary"] == "four"


def test_completed_provider_match_announces_next_real_fixture(monkeypatch):
    provider_state = {"completed": False}
    starts_at = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()

    def fixture(fixture_id, status, *, live, winner_team_id=None, starting_at=None):
        return {
            "id": fixture_id,
            "live": live,
            "status": status,
            "winner_team_id": winner_team_id,
            "starting_at": starting_at,
            "localteam": {"id": 1, "name": "Harbour XI"},
            "visitorteam": {"id": 2, "name": "Valley XI"},
            "venue": {"name": "Demo Ground"},
            "balls": [],
        }

    async def fake_fetch(_client, _api_token):
        completed = provider_state["completed"]
        current_status = "Finished" if completed else "1st Innings"
        return [
            fixture(
                601,
                current_status,
                live=not completed,
                winner_team_id=1 if completed else None,
            ),
            fixture(602, "NS", live=False, starting_at=starts_at),
        ]

    monkeypatch.setattr(main_module, "fetch_inplay_fixtures", fake_fetch)
    settings = Settings(
        ":memory:",
        "test-secret",
        frozenset(),
        False,
        2.2,
        sportmonks_api_token="test-only-token",
        sportmonks_poll_interval=0.1,
    )

    with TestClient(create_app(settings=settings)) as client:
        live_match = None
        for _ in range(100):
            live_match = client.get("/api/matches/sportmonks-601").json()
            if live_match["status"] == "live":
                break
            time.sleep(0.02)

        assert live_match["status"] == "live"
        with client.websocket_connect(
            "/ws?matchId=sportmonks-601&since=0"
        ) as socket:
            provider_state["completed"] = True
            event = socket.receive_json()

        assert event["type"] == "match_completed"
        assert event["winner"] == "Harbour XI"
        assert event["next_match_id"] == "sportmonks-602"
        assert event["starts_at"] == starts_at
        completed = client.get("/api/matches/sportmonks-601").json()
        assert completed["status"] == "completed"
        assert completed["winner"] == "Harbour XI"
        assert completed["starts_at"] is None
        upcoming = client.get("/api/matches/sportmonks-602").json()
        assert upcoming["status"] == "upcoming"
        assert upcoming["starts_at"] == starts_at
        assert not any(
            match["id"].startswith("next-")
            for match in client.get("/api/matches").json()["matches"]
        )
