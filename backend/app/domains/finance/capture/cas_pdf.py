"""Open a password-protected CAS PDF in memory and return its text (#359).

The bytes come straight from the Gmail attachment fetch and never touch disk or
the database; only the parsed holdings are stored. ``pypdf`` is pure Python and
decrypts AES through ``cryptography`` (already a dependency). The PDF is
untrusted input even from a DKIM-verified sender, so size and page count are
capped before any parsing. Blocking; call via a thread.
"""

from __future__ import annotations

import logging
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PAGES = 80
MAX_TEXT_CHARS = 400_000

# pypdf logs every recoverable structural oddity; a statement is not worth a
# warning per page.
logging.getLogger("pypdf").setLevel(logging.ERROR)


class PdfPasswordRequired(Exception):  # noqa: N818 - a state, not a failure
    """The PDF is encrypted and no password is stored."""


class PdfWrongPassword(Exception):  # noqa: N818 - a state, not a failure
    """The stored password does not open the PDF."""


class PdfUnreadable(Exception):  # noqa: N818 - a state, not a failure
    """Not a PDF, too large, or text extraction failed."""


def _candidates(password: str) -> list[str]:
    # NSDL/CDSL use the PAN in capitals; an owner may type it in lower case.
    found = [password]
    for variant in (password.strip(), password.strip().upper()):
        if variant and variant not in found:
            found.append(variant)
    return found


def statement_text(data: bytes, password: str | None) -> str:
    """The PDF's text, page by page, decrypting with ``password`` when needed."""
    if not data or len(data) > MAX_PDF_BYTES:
        raise PdfUnreadable("empty or too large")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            if not password:
                raise PdfPasswordRequired()
            if not any(reader.decrypt(candidate) for candidate in _candidates(password)):
                raise PdfWrongPassword()
        pages = reader.pages
        if len(pages) > MAX_PAGES:
            raise PdfUnreadable("too many pages")
        chunks: list[str] = []
        total = 0
        for page in pages:
            text = page.extract_text() or ""
            chunks.append(text)
            total += len(text)
            if total > MAX_TEXT_CHARS:
                break
    except (PdfPasswordRequired, PdfWrongPassword, PdfUnreadable):
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as exc:
        raise PdfUnreadable(type(exc).__name__) from exc
    except Exception as exc:  # noqa: BLE001 - malformed input must never crash the pass
        raise PdfUnreadable(type(exc).__name__) from exc
    return "\n".join(chunks)[:MAX_TEXT_CHARS]
