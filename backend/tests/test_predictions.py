from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.scoring_service import score_over_predictions


def test_prediction_locking_scoring_and_leaderboard():
    settings = Settings(":memory:", "test-secret", frozenset(), False, 2.2)
    app = create_app(settings=settings)
    with TestClient(app) as client:
        users = []
        for email, name in (("exact@example.test", "Exact"), ("near@example.test", "Near")):
            result = client.post(
                "/api/auth/signup",
                json={"email": email, "password": "long-password", "name": name},
            ).json()
            users.append(result["access_token"])
        requests = [
            {"innings": 1, "over": 1, "bucket": "6-10"},
            {"innings": 1, "over": 1, "bucket": "0-5"},
        ]
        for token, payload in zip(users, requests):
            response = client.post(
                "/api/matches/demo/predictions",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
            )
            assert response.status_code == 201
        assert client.post(
            "/api/matches/demo/predictions",
            json=requests[0],
            headers={"Authorization": f"Bearer {users[0]}"},
        ).status_code == 409
        for runs in (1, 2, 0, 1, 2, 1):
            row = app.state.db.one(
                "SELECT COALESCE(SUM(legal_ball), 0) AS n FROM balls WHERE match_id='demo' AND innings=1"
            )
            legal = int(row["n"])
            ball = app.state.db.insert_ball("demo", 1, legal // 6, 1, runs, 0, None, False, "test")
        score_over_predictions(app.state.db, "demo", 1, 0)
        board = client.get("/api/matches/demo/leaderboard").json()["leaderboard"]
        assert [(row["name"], row["points"]) for row in board] == [("Exact", 10), ("Near", 3)]
        locked = client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 1, "bucket": "11+"},
            headers={"Authorization": f"Bearer {users[1]}"},
        )
        assert locked.status_code == 409


def test_prediction_locks_when_the_over_starts_and_rejects_future_over():
    settings = Settings(":memory:", "test-secret", frozenset(), False, 2.2)
    app = create_app(settings=settings)
    with TestClient(app) as client:
        token = client.post(
            "/api/auth/signup",
            json={"email": "fan@example.test", "password": "long-password", "name": "Fan"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 1, "bucket": "6-10"},
            headers=headers,
        ).status_code == 201
        app.state.db.insert_ball("demo", 1, 0, 1, 1, 0, None, False, "first ball")
        locked = client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 1, "bucket": "0-5"},
            headers=headers,
        )
        future = client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 3, "bucket": "11+"},
            headers=headers,
        )
        assert locked.status_code == 409
        assert future.status_code == 422