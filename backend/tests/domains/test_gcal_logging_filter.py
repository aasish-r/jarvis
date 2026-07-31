"""TokenScrubFilter — refresh tokens / OAuth codes / access tokens never leak."""

from __future__ import annotations

import io
import logging

from app.core.logging import TokenScrubFilter, configure_logging


def _capture(logger_name: str, level: int = logging.INFO) -> tuple[logging.Logger, io.StringIO]:
    """Attach an in-memory handler to the named logger."""
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter("%(message)s"))
    # Filter is on root, but child handlers don't always inherit filters
    # in custom test harnesses — attach explicitly for safety.
    handler.addFilter(TokenScrubFilter())
    logger = logging.getLogger(logger_name)
    logger.handlers = []
    logger.addHandler(handler)
    logger.propagate = False
    logger.setLevel(level)
    return logger, buf


def test_oauth_authorization_code_is_redacted():
    logger, buf = _capture("test_gcal_log_oauth_code")
    logger.info("got code 4/0AbCdEfGhIjKlMnOp")
    output = buf.getvalue()
    assert "<redacted-oauth-code>" in output
    assert "4/0AbCdEf" not in output


def test_refresh_token_value_is_redacted():
    logger, buf = _capture("test_gcal_log_refresh_token")
    logger.info("got refresh_token=1//xyz-refresh")
    output = buf.getvalue()
    # The refresh_token=... pattern fires first and turns the value into
    # <redacted>; the raw "1//xyz-refresh" prefix never reaches the handler.
    assert "<redacted>" in output
    assert "1//xyz-refresh" not in output


def test_passthrough_does_not_alter_safe_strings():
    logger, buf = _capture("test_gcal_log_passthrough")
    logger.info("user=%s connected", "abc-uuid")
    output = buf.getvalue()
    assert "abc-uuid" in output
    assert "<redacted" not in output


def test_root_filter_is_attached_after_configure():
    root = logging.getLogger()
    handlers = root.handlers[:]
    try:
        configure_logging("INFO")
        assert any(isinstance(f, TokenScrubFilter) for f in root.filters), (
            "configure_logging must install TokenScrubFilter on the root logger"
        )
    finally:
        root.handlers[:] = handlers
