from pathlib import Path

from pydantic_settings import BaseSettings

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_FILE = PROJECT_ROOT / ".env"
# Anchor the default DB path on the project root so it resolves the same way
# whether the process is started from backend/, the repo root, or /app in
# Docker. Four slashes in the URL = absolute sqlite path.
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "jarvis.db"


class Settings(BaseSettings):
    database_url: str = f"sqlite+aiosqlite:///{DEFAULT_DB_PATH}"
    # Default is a 48-byte placeholder — exceeds the 32-byte HS256 minimum to silence
    # pytest warnings, but MUST be replaced via .env in any non-test environment.
    jwt_secret: str = "change-me-to-a-random-string-of-at-least-32-bytes"
    jwt_expiry_days: int = 30
    llm_model: str = "deepseek/deepseek-v4-flash"
    llm_extraction_model: str | None = None
    llm_planning_model: str | None = None
    llm_simple_model: str | None = None
    llm_api_key: str = ""
    log_level: str = "INFO"
    goal_slippage_window_days: int = 14
    telegram_bot_token: str = ""
    telegram_bot_username: str = ""
    telegram_webhook_secret: str = ""
    usda_api_key: str = ""
    gcs_comments_bucket: str = ""
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""
    fcm_credentials_json: str = ""
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = ""
    # Origin of the SPA — used by the OAuth callback to redirect the browser
    # back to the frontend after the round-trip. Empty (default) = host-relative
    # redirect, which is the prod behavior (callback and SPA share an origin
    # via Caddy). Set to e.g. "http://localhost:5173" in dev .env so the
    # callback served by uvicorn on :8000 hops the user to vite on :5173.
    frontend_origin: str = ""

    @property
    def extraction_model(self) -> str:
        return self.llm_extraction_model or self.llm_model

    @property
    def planning_model(self) -> str:
        return self.llm_planning_model or self.llm_model

    @property
    def simple_model(self) -> str:
        return self.llm_simple_model or self.llm_model

    model_config = {"env_file": ENV_FILE, "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
