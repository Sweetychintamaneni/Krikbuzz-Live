from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_match_qa_answers_only_from_match_data():
    settings = Settings(":memory:", "test-secret", frozenset(), False, 2.2)
    with TestClient(create_app(settings=settings)) as client:
        token = client.post(
            "/api/auth/signup",
            json={"email": "ask@example.test", "password": "long-password", "name": "Asker"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        score = client.post(
            "/api/matches/demo/ask", json={"question": "What is the score?"}, headers=headers
        ).json()
        unknown = client.post(
            "/api/matches/demo/ask", json={"question": "Who will win?"}, headers=headers
        ).json()
        top_scorer = client.post(
            "/api/matches/demo/ask", json={"question": "Who is the top scorer?"}, headers=headers
        ).json()
        overs = client.post(
            "/api/matches/demo/ask", json={"question": "How many overs are completed?"}, headers=headers
        ).json()
        assert score["grounded"] is True
        assert "0/0" in score["answer"]
        assert unknown["grounded"] is False
        assert top_scorer["grounded"] is False
        assert overs["grounded"] is True
        assert "0.0 overs" in overs["answer"]


def test_simulation_is_admin_only():
    settings = Settings(
        ":memory:", "test-secret", frozenset({"admin@example.test"}), False, 2.2
    )
    with TestClient(create_app(settings=settings)) as client:
        tokens = []
        for email in ("fan@example.test", "admin@example.test"):
            result = client.post(
                "/api/auth/signup",
                json={"email": email, "password": "long-password", "name": email.split("@")[0]},
            ).json()
            tokens.append(result["access_token"])
        assert client.post(
            "/api/matches/demo/simulate",
            json={"count": 1},
            headers={"Authorization": f"Bearer {tokens[0]}"},
        ).status_code == 403
        result = client.post(
            "/api/matches/demo/simulate",
            json={"count": 1},
            headers={"Authorization": f"Bearer {tokens[1]}"},
        )
        assert result.status_code == 200
        assert result.json()["balls"][0]["type"] == "ball"