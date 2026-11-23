"""The Fernet secret seam: encrypt a short secret at rest, decrypt it in memory (#543).

One Fernet key, derived by HKDF from ``settings.jwt_secret`` with a fixed salt and
info, encrypts every short secret Jarvis keeps: the Gmail refresh token, private
facts in Memory (``memory/private.py``) and the raw capture evidence (through
``finance/capture/crypto.py``, which re-exports this seam). The salt and info are
the ones the finance capture seam has always used (``finance-capture-v1``), so
ciphertext written before this module existed still decrypts.

Rotating ``JWT_SECRET`` makes stored secrets undecryptable: callers read that as
"not set", never as an error that carries the ciphertext. Nothing here logs, and no
exception raised here carries a plaintext.
"""

from __future__ import annotations

import base64
from functools import lru_cache

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings

# Fixed forever: changing either makes every stored secret unreadable.
_SALT = b"finance-capture-v1"
_INFO = b"jarvis:finance:capture"


@lru_cache(maxsize=1)
def secret_fernet() -> Fernet:
    """The per-process Fernet from HKDF(JWT_SECRET)."""
    raw = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_SALT,
        info=_INFO,
    ).derive(settings.jwt_secret.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(raw))


def encrypt_secret(plaintext: str) -> bytes:
    """Encrypt one secret for at-rest storage."""
    return secret_fernet().encrypt(plaintext.encode("utf-8"))


def decrypt_secret(ciphertext: bytes) -> str:
    """Decrypt one stored secret. Raises ``cryptography.fernet.InvalidToken`` on a rotated key."""
    return secret_fernet().decrypt(ciphertext).decode("utf-8")
