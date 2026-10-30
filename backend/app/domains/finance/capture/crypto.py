"""Fernet+HKDF encryption for capture secrets and raw evidence.

The capture side stores two kinds of sensitive bytes: the Gmail refresh token and
the raw transaction-alert bodies. Both go through this seam, derived from
``settings.jwt_secret`` with a capture-specific salt so a Calendar token and a
capture secret can never decrypt each other even though they share the root key.

The same rotation assumption as the Calendar seam applies: rotating
``JWT_SECRET`` makes every stored secret undecryptable, and the owner reconnects
Gmail. Raw bodies are never logged; the Google token scrubber in
``app.core.logging`` is the defensive net for accidental token output.
"""

from __future__ import annotations

import base64
from functools import lru_cache

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings


@lru_cache(maxsize=1)
def _capture_fernet() -> Fernet:
    """Build the per-process Fernet from HKDF(JWT_SECRET), capture-scoped."""
    raw = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"finance-capture-v1",
        info=b"jarvis:finance:capture",
    ).derive(settings.jwt_secret.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(raw))


def encrypt_secret(plaintext: str) -> bytes:
    """Encrypt the Gmail refresh token for at-rest storage."""
    return _capture_fernet().encrypt(plaintext.encode("utf-8"))


def decrypt_secret(ciphertext: bytes) -> str:
    return _capture_fernet().decrypt(ciphertext).decode("utf-8")


def encrypt_body(text: str) -> bytes:
    """Encrypt one raw transaction-alert body for immutable evidence storage."""
    return _capture_fernet().encrypt(text.encode("utf-8"))


def decrypt_body(ciphertext: bytes) -> str:
    return _capture_fernet().decrypt(ciphertext).decode("utf-8")
