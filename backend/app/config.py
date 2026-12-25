
import os
from dataclasses import dataclass
from pathlib import Path


def _load_env_file() -> None:
    """Load backend/.env without requiring an additional package."""
    env_path = Path(__file__).resolve().parents[1] / ".env"

    if not env_path.exists():
        return

    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")

        if key:
            os.environ.setdefault(key, value)


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _float_setting(
    name: str,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default

    return min(maximum, max(minimum, value))


@dataclass(frozen=True)
class Settings:
    database_path: str
    jwt_secret: str
    admin_emails: frozenset[str]
    simulator_enabled: bool
    simulator_interval: float
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    sportmonks_api_token: str = ""
    sportmonks_poll_interval: float = 15.0


def get_settings() -> Settings:
    _load_env_file()

    return Settings(
        database_path=os.getenv(
            "DATABASE_PATH",
            str(
                Path(__file__).resolve().parents[2]
                / "database"
                / "krikbuzz.db"
            ),
        ),
        jwt_secret=os.getenv(
            "JWT_SECRET",
            "development-only-change-me",
        ),
        admin_emails=frozenset(
            item.strip().lower()
            for item in os.getenv("ADMIN_EMAILS", "").split(",")
            if item.strip()
        ),
        simulator_enabled=_bool(
            os.getenv("SIMULATOR_ENABLED"),
            True,
        ),
        simulator_interval=_float_setting(
            "SIMULATOR_INTERVAL_SECONDS",
            2.2,
            0.1,
            2.9,
        ),
        gemini_api_key=os.getenv(
            "GEMINI_API_KEY",
            "",
        ).strip(),
        gemini_model=os.getenv(
            "GEMINI_MODEL",
            "gemini-3.8-flash",
        ).strip(),
        sportmonks_api_token=os.getenv(
            "SPORTMONKS_API_TOKEN",
            "",
        ).strip(),
        sportmonks_poll_interval=_float_setting(
            "SPORTMONKS_POLL_INTERVAL_SECONDS",
            15.0,
            5.0,
            120.0,
        ),
    )
