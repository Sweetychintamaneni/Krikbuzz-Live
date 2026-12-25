from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _insert_legal_ball(db, runs):
    row = db.one(
        "SELECT COALESCE(SUM(legal_ball), 0) AS n FROM balls WHERE match_id='demo' AND innings=1"
    )
    legal_count = int(row["n"])
    return db.insert_ball("demo", 1, legal_count // 6, 1, runs, 0, None, False, "test delivery")


def test_replay_and_legal_over_rate():
    settings = Settings(":memory:", "test-secret", frozenset(), False, 2.2)
    app = create_app(settings=settings)
    with TestClient(app) as client:
        for runs in [1, 2, 0, 4, 1, 1]:
            _insert_legal_ball(app.state.db, runs)
        wide = app.state.db.insert_ball("demo", 1, 1, 0, 0, 1, "wide", False, "wide")
        response = client.get("/api/matches/demo/balls?since=3")
        assert response.status_code == 200
        body = response.json()
        assert [ball["seq"] for ball in body["balls"]] == [4, 5, 6, 7]
        assert body["balls"][-1]["over"] == "2.0"
        assert body["nextSeq"] == wide["seq"]
        match = client.get("/api/matches/demo").json()
        assert match["score"] == 10
        assert match["overs"] == "1.0"
        assert match["run_rate"] == 10.0
        with client.websocket_connect("/ws?matchId=demo&since=5") as socket:
            replay = [socket.receive_json(), socket.receive_json()]
        assert [event["seq"] for event in replay] == [6, 7]
        assert all(event["type"] == "ball" for event in replay)


def test_websocket_receives_new_balls_after_replay():
    settings = Settings(
        ":memory:", "test-secret", frozenset({"admin@example.test"}), False, 2.2
    )
    with TestClient(create_app(settings=settings)) as client:
        token = client.post(
            "/api/auth/signup",
            json={"email": "admin@example.test", "password": "long-password", "name": "Admin"},
        ).json()["access_token"]
        with client.websocket_connect("/ws?matchId=demo&since=0") as first, \
                client.websocket_connect("/ws?matchId=demo&since=0") as second:
            response = client.post(
                "/api/matches/demo/simulate",
                json={"count": 2},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert response.status_code == 200
            events = [first.receive_json(), first.receive_json()]
            second_events = [second.receive_json(), second.receive_json()]
        assert [event["seq"] for event in events] == sorted(event["seq"] for event in events)
        assert all(event["type"] == "ball" for event in events)
        assert [event["seq"] for event in second_events] == [event["seq"] for event in events]