"""Logging infrastructure — request-id correlation + GCal token scrubbing.

The ``TokenScrubFilter`` is defense against PITFALLS Security Mistake — never
log refresh tokens / OAuth auth codes / access tokens. It rewrites the rendered
message before any handler emits, so even ``logger.exception(...)`` traces with
embedded token strings get scrubbed.
"""

import logging
import os
import re
import sys
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from pathlib import Path

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


def get_request_id() -> str:
    return request_id_var.get()


class RequestIDFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


# --- Token scrubbing ---------------------------------------------------------
#
# Order matters: the broader prefix-based patterns (refresh_token=..., access_token=...)
# run first so the literal tokens they capture cannot leak through to the
# value-only Google patterns. The Google value patterns (4/0..., 1//..., ya29...)
# are themselves anchored on the well-known prefixes Google's OAuth issuer uses.

_TOKEN_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"(refresh[_-]?token=)([^\s,)]+)", re.IGNORECASE),
        r"\1<redacted>",
    ),
    (
        re.compile(r"(access[_-]?token=)([^\s,)]+)", re.IGNORECASE),
        r"\1<redacted>",
    ),
    (re.compile(r"\b4/0[A-Za-z0-9_\-]+"), "<redacted-oauth-code>"),
    (re.compile(r"\b1//[A-Za-z0-9_\-]+"), "<redacted-refresh-token>"),
    (re.compile(r"\bya29\.[A-Za-z0-9_\-]+"), "<redacted-access-token>"),
]


class TokenScrubFilter(logging.Filter):
    """Scrub OAuth secrets from every log record before it reaches any handler.

    Uses ``record.getMessage()`` to render args once, applies the scrub regex,
    and then rewrites ``record.msg`` while clearing ``record.args`` so the
    formatter does not double-render and reintroduce the secret.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - getMessage is bullet-proof in practice
            return True
        scrubbed = message
        for pattern, replacement in _TOKEN_PATTERNS:
            scrubbed = pattern.sub(replacement, scrubbed)
        if scrubbed != message:
            record.msg = scrubbed
            record.args = None
        return True


LOG_FORMAT = "%(asctime)s %(levelname)-5s %(request_id)s %(name)-30s | %(message)s"
LOG_DATE_FORMAT = "%H:%M:%S"


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())

    if root.handlers:
        for h in root.handlers:
            root.removeHandler(h)

    # Attach TokenScrubFilter to the root logger so every logger inherits it.
    # ``addFilter`` is idempotent for repeated configure_logging() calls (e.g.
    # in tests) only if we check first — re-add cleanly here.
    root.filters = [f for f in root.filters if not isinstance(f, TokenScrubFilter)]
    root.addFilter(TokenScrubFilter())

    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(level.upper())
    handler.addFilter(RequestIDFilter())
    handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT))
    root.addHandler(handler)

    log_dir = Path(__file__).resolve().parents[3] / "data" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(log_dir / "jarvis.log", maxBytes=5_000_000, backupCount=3)
    file_handler.setLevel(level.upper())
    file_handler.addFilter(RequestIDFilter())
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT))
    root.addHandler(file_handler)

    logging.getLogger("uvicorn.access").propagate = False
    logging.getLogger("uvicorn.error").propagate = False
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("aiosqlite").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("litellm").setLevel(logging.WARNING)


class RequestIDMiddleware:
    """Give every HTTP request an id: log context, ``X-Request-ID`` header, access line.

    Pure ASGI on purpose, never ``BaseHTTPMiddleware``: that runs the app in a
    separate task under an anyio cancel scope, so a client that leaves mid-stream
    cancels whatever the app is awaiting, including a half-done SQLite write and
    the connection teardown after it. On staging that left a connection holding
    the write lock and every later write failed until a restart (#570).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        rid = os.urandom(4).hex()
        token = request_id_var.set(rid)
        logger = logging.getLogger(__name__)
        method = scope["method"]
        path = scope["path"]

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = rid
                logger.info("%s %s %s → %s", rid, method, path, message["status"])
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            logger.exception("%s %s %s → unhandled exception", rid, method, path)
            raise
        finally:
            request_id_var.reset(token)
