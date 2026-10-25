"""Outbound email seam.

The single place the app hands a message to the outside world. Three delivery
modes, in priority order:

1. ``settings.smtp_host`` is set — deliver over SMTP. ``smtplib`` is blocking, so
   it runs in a worker thread via :func:`asyncio.to_thread`.
2. ``settings.email_outbox_dir`` is set — write an ``.eml`` file there. This is
   the dev/test path: no network, and a test can read the message back.
3. Neither — log a warning and report failure. Callers that will destroy state
   to send a message (a password reset, say) must check
   :func:`email_delivery_configured` first, not just ``send_email``'s return
   value: by then the state is already gone.

Message bodies can carry secrets (a temporary password), so nothing here logs
the body: success logs recipient and subject, failure logs the exception only.
:func:`send_email` never raises; a failed send returns ``False`` so callers can
stay fire-and-forget.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import uuid
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)

SMTP_TIMEOUT_SECONDS = 15


def email_delivery_configured() -> bool:
    """Whether email can actually leave the process (SMTP or dev outbox)."""
    return bool(settings.smtp_host or settings.email_outbox_dir)


def _build_message(to: str, subject: str, body: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=False)
    message.set_content(body)
    return message


def _deliver_over_smtp(to: str, subject: str, body: str) -> None:
    message = _build_message(to, subject, body)
    if settings.smtp_ssl:
        client: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT_SECONDS
        )
    else:
        client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT_SECONDS)
    with client:
        if settings.smtp_starttls and not settings.smtp_ssl:
            client.starttls()
        if settings.smtp_username:
            client.login(settings.smtp_username, settings.smtp_password)
        client.send_message(message)


def _write_to_outbox(to: str, subject: str, body: str) -> Path:
    outbox = Path(settings.email_outbox_dir)
    outbox.mkdir(parents=True, exist_ok=True)
    path = outbox / f"{uuid.uuid4().hex}.eml"
    path.write_text(_build_message(to, subject, body).as_string(), encoding="utf-8")
    return path


async def send_email(to: str, subject: str, body: str) -> bool:
    """Deliver one email; ``True`` when it left the process. Never raises."""
    if settings.smtp_host:
        try:
            await asyncio.to_thread(_deliver_over_smtp, to, subject, body)
        except Exception:
            logger.warning(
                "Email delivery via SMTP failed to=%s subject=%s", to, subject, exc_info=True
            )
            return False
        logger.info("Email delivered via SMTP to=%s subject=%s", to, subject)
        return True

    if settings.email_outbox_dir:
        try:
            path = await asyncio.to_thread(_write_to_outbox, to, subject, body)
        except OSError:
            logger.warning("Email outbox write failed to=%s subject=%s", to, subject, exc_info=True)
            return False
        logger.info("Email captured in outbox path=%s to=%s subject=%s", path, to, subject)
        return True

    logger.warning(
        "Email not sent: neither smtp_host nor email_outbox_dir is configured to=%s subject=%s",
        to,
        subject,
    )
    return False
