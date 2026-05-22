"""Crypto roundtrip + Fernet IV nondeterminism + lru_cache stability."""

from __future__ import annotations

import pytest

from app.domains.gcal import crypto


@pytest.fixture(autouse=True)
def _stable_jwt_secret(monkeypatch):
    # The Fernet key derives from settings.jwt_secret via HKDF. The shared dev
    # default already exceeds 32 bytes; pin it explicitly so tests don't depend
    # on whichever .env happens to be loaded.
    from app.config import settings

    monkeypatch.setattr(
        settings,
        "jwt_secret",
        "test-jwt-secret-for-gcal-crypto-tests-must-be-long-enough",
        raising=True,
    )
    crypto._gcal_fernet.cache_clear()
    yield
    crypto._gcal_fernet.cache_clear()


def test_roundtrip_returns_original_string():
    plaintext = "1//abc-refresh-token"
    ciphertext = crypto.encrypt_refresh_token(plaintext)
    assert isinstance(ciphertext, bytes)
    assert crypto.decrypt_refresh_token(ciphertext) == plaintext


def test_two_encrypts_yield_different_ciphertexts():
    plaintext = "1//xyz-refresh-token"
    a = crypto.encrypt_refresh_token(plaintext)
    b = crypto.encrypt_refresh_token(plaintext)
    assert a != b, "Fernet must use a fresh IV per encrypt"
    assert crypto.decrypt_refresh_token(a) == plaintext
    assert crypto.decrypt_refresh_token(b) == plaintext


def test_lru_cache_returns_same_fernet_instance():
    first = crypto._gcal_fernet()
    second = crypto._gcal_fernet()
    assert first is second, "lru_cache must memoize the Fernet (HKDF derives once)"
