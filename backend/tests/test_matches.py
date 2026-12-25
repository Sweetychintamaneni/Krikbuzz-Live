from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_admin_can_create_and_simulate_a_labeled_match():
    settings = Settings(
        ":memory:",
        "test-secret",
        frozenset({"admin@example.test"}),
        False,
        2.2,
    )
    with TestClient(create_app(settings=settings)) as client:
        fan = client.post(
            "/api/auth/signup",
            json={"email": "fan@example.test", "password": "long-password", "name": "Fan"},
        ).json()
        admin = client.post(
            "/api/auth/signup",
            json={"email": "admin@example.test", "password": "long-password", "name": "Admin"},
        ).json()
        fan_headers = {"Authorization": f"Bearer {fan['token']}"}
        admin_headers = {"Authorization": f"Bearer {admin['token']}"}
        payload = {
            "team_a": "Harbour XI",
            "team_b": "Valley XI",
            "venue": "Demo Ground",
        }

        assert client.post(
            "/api/matches", json=payload, headers=fan_headers
        ).status_code == 403
        created = client.post(
            "/api/matches", json=payload, headers=admin_headers
        )
        assert created.status_code == 201
        match = created.json()["match"]
        assert match["is_simulated"] is True
        assert match["status"] == "live"

        result = client.post(
            f"/api/matches/{match['id']}/simulate",
            json={"count": 1},
            headers=admin_headers,
        )
        assert result.status_code == 200
        assert result.json()["balls"][0]["type"] == "ball"


def test_completed_match_creates_four_hour_upcoming_match():
    settings = Settings(":memory:", "test-secret", frozenset({"admin@example.test"}), False, 2.2)
    with TestClient(create_app(settings=settings)) as client:
        token = client.post(
            "/api/auth/signup",
            json={"email": "admin@example.test", "password": "long-password", "name": "Admin"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        for _ in range(40):
            result = client.post(
                "/api/matches/demo/simulate",
                json={"count": 12},
                headers=headers,
            )
            assert result.status_code == 200
            if any(event["type"] == "match_completed" for event in result.json()["balls"]):
                break

        matches = client.get("/api/matches").json()["matches"]
        completed = next(match for match in matches if match["status"] == "completed")
        upcoming = next(match for match in matches if match["status"] == "upcoming")

        assert completed["winner"]
        assert upcoming["starts_at"]