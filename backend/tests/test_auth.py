from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_signup_login_and_server_controlled_admin_role():
    settings = Settings(":memory:", "a-test-secret", frozenset({"admin@krikbuzz.test"}), False, 2.2)
    with TestClient(create_app(settings=settings)) as client:
        fan = client.post(
            "/api/auth/signup",
            json={"email": "fan@example.test", "password": "fan-password", "name": "Fan"},
        )
        admin = client.post(
            "/api/auth/signup",
            json={"email": "admin@krikbuzz.test", "password": "admin-password", "name": "Admin"},
        )
        assert fan.status_code == 201
        assert fan.json()["user"]["role"] == "fan"
        assert fan.json()["token"] == fan.json()["access_token"]
        assert admin.json()["user"]["role"] == "admin"
        logged_in = client.post(
            "/api/auth/login",
            json={"email": "fan@example.test", "password": "fan-password"},
        )
        assert logged_in.status_code == 200
        assert logged_in.json()["access_token"] == fan.json()["access_token"] or logged_in.json()["user"]["id"] == fan.json()["user"]["id"]
        assert client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {logged_in.json()['token']}"},
        ).json()["user"]["email"] == "fan@example.test"
        assert client.post(
            "/api/auth/login",
            json={"email": "fan@example.test", "password": "incorrect"},
        ).status_code == 401
        duplicate = client.post(
            "/api/auth/signup",
            json={"email": "fan@example.test", "password": "fan-password", "name": "Fan"},
        )
        assert duplicate.status_code == 409