import time

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.routers.historical import DATASET_DIR


def test_health_and_demo_match():
    settings = Settings(":memory:", "test-signing-key", frozenset(), False, 2.2)
    with TestClient(create_app(settings=settings)) as client:
        assert client.get("/").json()["docs"] == "/docs"
        assert client.get("/api/health").json() == {"status": "ok"}
        response = client.get("/api/matches")
        assert response.status_code == 200
        assert response.json()["matches"][0]["id"] == "demo"


def test_demo_simulator_advances_without_manual_requests():
    settings = Settings(":memory:", "test-secret", frozenset(), True, 2.2)
    with TestClient(create_app(settings=settings)) as client:
        time.sleep(2.6)
        balls = client.get("/api/matches/demo/balls").json()["balls"]
        assert balls
        assert balls[0]["seq"] >= 1


def test_historical_dataset_is_in_database_folder():
    assert DATASET_DIR.name == "raw"
    assert DATASET_DIR.parent.parent.name == "database"
    assert (DATASET_DIR / "335982.json").is_file()