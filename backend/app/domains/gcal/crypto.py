"""Fernet+HKDF refresh-token encryption for the GCal domain.

Per RESEARCH.md Pattern 5 (Phase 8). Derives a 32-byte symmetric key from
``settings.jwt_secret`` via HKDF (SHA-256) once per process and caches the
resulting Fernet via ``lru_cache`` so repeated encrypts share the same instance.

Key rotation is OUT OF SCOPE for v2.0a (assumption A4 in RESEARCH.md). If
``JWT_SECRET`` ever rotates, every refresh token becomes undecryptable and
every user must reconnect Google — accepted degradation for a single-user app.

The TokenScrubFilter in ``app/core/logging.py`` is the defensive net for
accidental token leakage; this module never logs ciphertext or plaintext.
"""

from __future__ import annotations

import base64
from functools import lru_cache

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings


@lru_cache(maxsize=1)
def _gcal_fernet() -> Fernet:
    """Build the per-process Fernet from HKDF(JWT_SECRET).

    A bare ``HKDF(...)`` instance can only be ``derive()``'d once
    (``AlreadyFinalized`` on second call) — this helper builds a fresh HKDF
    each invocation, but the lru_cache means it runs exactly once per process.
    """
    raw = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"gcal-refresh-token-v1",
        info=b"jarvis:gcal:fernet",
    ).derive(settings.jwt_secret.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(raw))


def encrypt_refresh_token(plaintext: str) -> bytes:
    """Encrypt a Google refresh token for at-rest storage."""
    return _gcal_fernet().encrypt(plaintext.encode("utf-8"))


def decrypt_refresh_token(ciphertext: bytes) -> str:
    """Decrypt a stored Google refresh token. Returns the original string."""
    return _gcal_fernet().decrypt(ciphertext).decode("utf-8")
