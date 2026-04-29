from pathlib import Path

from pydantic_settings import BaseSettings

ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"


class Settings(BaseSettings):
    database_url: str = "sqlite+aiosqlite:///data/jarvis.db"
    # Default is a 48-byte placeholder — exceeds the 32-byte HS256 minimum to silence
    # pytest warnings, but MUST be replaced via .env in any non-test environment.
    jwt_secret: str = "change-me-to-a-random-string-of-at-least-32-bytes"
    jwt_expiry_days: int = 30
    llm_model: str = "deepseek/deepseek-chat"
    llm_extraction_model: str | None = None
    llm_planning_model: str | None = None
    llm_simple_model: str | None = None
    llm_api_key: str = ""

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
