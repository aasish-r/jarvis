"""Open a password-protected CAS PDF in memory and return its text (#359).

The bytes come straight from the Gmail attachment fetch and never touch disk or
the database; only the parsed holdings are stored. ``pypdf`` is pure Python and
decrypts AES through ``cryptography`` (already a dependency). The PDF is
untrusted input even from a DKIM-verified sender, so size, page count and text
per page are capped before any parsing, and the caller runs this in a thread
under a timeout (``cas_import.PDF_TIMEOUT_SECONDS``). Blocking.

Passwords are tried in order: the empty password first (a PDF with only an
owner password opens with it), then each ``(label, password)`` candidate the
caller gives — its own scope's password, then the other scope's.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PAGES = 80
MAX_PAGE_CHARS = 40_000
MAX_TEXT_CHARS = 400_000

# pypdf logs every recoverable structural oddity; a statement is not worth a
# warning per page.
logging.getLogger("pypdf").setLevel(logging.ERROR)


class PdfPasswordRequired(Exception):  # noqa: N818 - a state, not a failure
    """The PDF is encrypted and no password is stored."""


class PdfWrongPassword(Exception):  # noqa: N818 - a state, not a failure
    """No stored password opens the PDF."""


class PdfUnreadable(Exception):  # noqa: N818 - a state, not a failure
    """Not a PDF, too large, or text extraction failed."""


@dataclass(frozen=True)
class PdfText:
    text: str
    encrypted: bool
    opened_with: str | None  # None (not encrypted) | "empty" | a candidate label
    pages: int


def _open(reader: PdfReader, candidates: list[tuple[str, str]]) -> str:
    if reader.decrypt(""):
        return "empty"
    if not candidates:
        raise PdfPasswordRequired()
    for label, password in candidates:
        if password and reader.decrypt(password):
            return label
    raise PdfWrongPassword()


def open_statement(data: bytes, candidates: list[tuple[str, str]]) -> PdfText:
    """The PDF's text, page by page, decrypting with the first password that works."""
    if not data or len(data) > MAX_PDF_BYTES:
        raise PdfUnreadable("empty or too large")
    try:
        reader = PdfReader(BytesIO(data))
        encrypted = bool(reader.is_encrypted)
        opened_with = _open(reader, candidates) if encrypted else None
        pages = reader.pages
        if len(pages) > MAX_PAGES:
            raise PdfUnreadable("too many pages")
        chunks: list[str] = []
        total = 0
        for page in pages:
            text = (page.extract_text() or "")[:MAX_PAGE_CHARS]
            chunks.append(text)
            total += len(text)
            if total > MAX_TEXT_CHARS:
                break
        page_count = len(pages)
    except (PdfPasswordRequired, PdfWrongPassword, PdfUnreadable):
        raise
    except Exception as exc:  # noqa: BLE001 - malformed input must never crash the pass
        raise PdfUnreadable(type(exc).__name__) from exc
    return PdfText(
        text="\n".join(chunks)[:MAX_TEXT_CHARS],
        encrypted=encrypted,
        opened_with=opened_with,
        pages=page_count,
    )


def statement_text(data: bytes, password: str | None) -> str:
    """One-password convenience over :func:`open_statement` (tests, tools)."""
    return open_statement(data, [("password", password)] if password else []).text
