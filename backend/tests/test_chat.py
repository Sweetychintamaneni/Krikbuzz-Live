from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_chat_moderation_and_five_per_ten_second_limit():
    settings = Settings(":memory:", "test-secret", frozenset(), False, 2.2)
    with TestClient(create_app(settings=settings)) as client:
        token = client.post(
            "/api/auth/signup",
            json={"email": "chat@example.test", "password": "long-password", "name": "Chatter"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post(
            "/api/matches/demo/chat", json={"text": "You are a shit player"}, headers=headers
        ).status_code == 422
        assert client.post(
            "/api/matches/demo/chat", json={"text": "You are stupid and idiot"}, headers=headers
        ).status_code == 422
        for number in range(5):
            assert client.post(
                "/api/matches/demo/chat", json={"text": f"Good shot {number}"}, headers=headers
            ).status_code == 201
        assert client.post(
            "/api/matches/demo/chat", json={"text": "One more"}, headers=headers
        ).status_code == 429


def test_chat_is_persisted_and_broadcast_to_match_websocket():
    settings = Settings(":memory:", "test-secret", frozenset(), False, 2.2)
    with TestClient(create_app(settings=settings)) as client:
        token = client.post(
            "/api/auth/signup",
            json={"email": "chat@example.test", "password": "long-password", "name": "Chatter"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        with client.websocket_connect("/ws?matchId=demo&since=0") as socket:
            response = client.post(
                "/api/matches/demo/chat",
                json={"text": "Great match!"},
                headers=headers,
            )
            event = socket.receive_json()
        assert response.status_code == 201
        assert event["type"] == "chat"
        assert event["message"]["text"] == "Great match!"
        history = client.get("/api/matches/demo/chat").json()["messages"]
        assert history[-1]["text"] == "Great match!"


def test_chat_history_hides_legacy_abusive_text_without_deleting_it():
    settings = Settings(":memory:", "test-secret", frozenset(), False, 2.2)
    app = create_app(settings=settings)
    with TestClient(app) as client:
        user = client.post(
            "/api/auth/signup",
            json={
                "email": "legacy-chat@example.test",
                "password": "long-password",
                "name": "Chatter",
            },
        ).json()["user"]
        app.state.db.execute(
            """INSERT INTO chat_messages(match_id, user_id, name, text, created_at)
            VALUES ('demo', ?, ?, ?, '2026-01-01T00:00:00Z')""",
            (user["id"], user["name"], "You are stupid and idiot"),
        )

        history = client.get("/api/matches/demo/chat").json()["messages"]

        assert history[-1]["text"] == "Message hidden by moderation."
        stored = app.state.db.one(
            "SELECT text FROM chat_messages WHERE match_id = 'demo' ORDER BY id DESC LIMIT 1"
        )
        assert stored["text"] == "You are stupid and idiot"