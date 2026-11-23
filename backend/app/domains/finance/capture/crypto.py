"""Fernet+HKDF encryption for capture secrets and raw evidence.

Capture stores the raw transaction-alert body as immutable evidence. It goes
through the shared secret seam (``app.core.secrets``), derived from
``settings.jwt_secret``. ``encrypt_secret`` / ``decrypt_secret`` live there now
(#543) and are re-exported here so existing capture callers keep working.

Rotating ``JWT_SECRET`` makes stored bodies undecryptable (the evidence is then
unreadable, not corrupt); raw bodies are never logged, and the Google token
scrubber in ``app.core.logging`` remains the defensive net for accidental token
output elsewhere.
"""

from __future__ import annotations

from app.core.secrets import decrypt_secret, encrypt_secret, secret_fernet

__all__ = ["decrypt_body", "decrypt_secret", "encrypt_body", "encrypt_secret"]


def encrypt_body(text: str) -> bytes:
    """Encrypt one raw transaction-alert body for immutable evidence storage."""
    return secret_fernet().encrypt(text.encode("utf-8"))


def decrypt_body(ciphertext: bytes) -> str:
    return secret_fernet().decrypt(ciphertext).decode("utf-8")
