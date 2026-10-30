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
    # Durable journal-extraction backlog (#journal-extraction-single-source).
    # Every entry must eventually be extracted, not only the one written today;
    # the nightly per-user pass takes the newest unextracted entries first in
    # bounded slices so a first deployment cannot flood the bell in one night.
    journal_backlog_entries_per_pass: int = 3
    journal_backlog_items_per_pass: int = 12
    # Only recent misses are recovered automatically. Journal history is not
    # replayed: an entry older than this stays unextracted (the per-entry
    # "Extract insights" rebuild is the explicit way to process it).
    journal_backlog_max_age_days: int = 7
    # An entry stuck in ``extracting`` longer than this is a crashed run, not an
    # in-flight one: reset it to ``pending`` so a later pass retries it.
    journal_extraction_stuck_minutes: int = 30
    usda_api_key: str = ""
    gcs_comments_bucket: str = ""
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""
    fcm_credentials_json: str = ""
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = ""
    # The finance mail connection is a *separate* Google grant from Calendar
    # (ADR-0055): same OAuth client, its own redirect URI and its own encrypted
    # refresh token. Leave empty to derive the callback from the Calendar URI by
    # swapping the path to /auth/google/finance/callback (the default deploy
    # shape); set it explicitly when the registered URI differs.
    google_finance_oauth_redirect_uri: str = ""
    # Origin of the SPA — used by the OAuth callback to redirect the browser
    # back to the frontend after the round-trip. Empty (default) = host-relative
    # redirect, which is the prod behavior (callback and SPA share an origin
    # via Caddy). Set to e.g. "http://localhost:5173" in dev .env so the
    # callback served by uvicorn on :8000 hops the user to vite on :5173.
    frontend_origin: str = ""
    # Outbound email. With `smtp_host` empty nothing can be delivered over the
    # network; `email_outbox_dir` (dev/test) captures messages as .eml files
    # instead. With neither set, forgot-password refuses to reset the password
    # (so the account cannot be locked out) and logs a warning.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "Jarvis <no-reply@jarvis.local>"
    smtp_starttls: bool = True
    smtp_ssl: bool = False
    email_outbox_dir: str = ""
    # Forced password change: a temporary-password login yields a token scoped
    # to the change-password flow only, and this is how long that token lives.
    password_change_token_expiry_minutes: int = 30
    # Minimum gap between two temporary passwords for the same account.
    password_reset_cooldown_seconds: int = 60

    @property
    def finance_google_redirect_uri(self) -> str:
        """The redirect URI for the separate finance Gmail connection.

        Per ADR-0055 Calendar's consent and connection stay untouched, so Gmail
        uses its own callback path on the same OAuth client. Deriving it from
        the Calendar URI keeps dev/prod working without a second env var; an
        explicit ``GOOGLE_FINANCE_OAUTH_REDIRECT_URI`` wins when set.
        """
        if self.google_finance_oauth_redirect_uri:
            return self.google_finance_oauth_redirect_uri
        base = self.google_oauth_redirect_uri
        marker = "/auth/google/callback"
        if base.endswith(marker):
            return base[: -len(marker)] + "/auth/google/finance/callback"
        # Never silently fall back to the Calendar callback: that would grant
        # the finance flow's code to the wrong handler. Require an explicit URI.
        raise ValueError(
            "Set GOOGLE_FINANCE_OAUTH_REDIRECT_URI (or a Calendar redirect URI ending "
            "in /auth/google/callback) before connecting Gmail."
        )

    @property
    def extraction_model(self) -> str:
        return self.llm_extraction_model or self.llm_model

    @property
    def planning_model(self) -> str:
        return self.llm_planning_model or self.llm_model

    @property
    def simple_model(self) -> str:
        return self.llm_simple_model or self.llm_model

    @property
    def task_similarity_model(self) -> str:
        """The cheap tier for the ADR-0039 duplicate judge.

        The judge runs on the highest-volume create gesture, so it must not
        silently become a full completion on the primary model: prefer the
        configured cheap tier (``LLM_SIMPLE_MODEL``), then the extraction tier.
        The primary model is the last resort only when neither is configured.
        """
        return self.llm_simple_model or self.llm_extraction_model or self.llm_model

    model_config = {"env_file": ENV_FILE, "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
