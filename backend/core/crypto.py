"""Symmetric encryption for secrets stored at rest (AES-256-GCM).

Used for OAuth tokens in `shop_authorizations` and API credentials in
`api_integrations`. The key comes from `TOKEN_ENCRYPTION_KEY` and is never
written to the database or logs.

Ciphertext format:  base64url(nonce(12) + ciphertext + tag(16))
"""

from __future__ import annotations

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.core.config import get_settings
from backend.core.errors import NotConfiguredError

_NONCE_SIZE = 12
_KEY_SIZE = 32
_PREFIX = "v1:"


class DecryptionError(ValueError):
    """Ciphertext could not be decrypted (wrong key or corrupted value)."""


def _load_key() -> bytes:
    raw = get_settings().token_encryption_key
    if not raw:
        raise NotConfiguredError(
            "TOKEN_ENCRYPTION_KEY is not set; cannot store or read encrypted secrets"
        )
    try:
        key = base64.urlsafe_b64decode(raw)
    except ValueError as exc:
        raise NotConfiguredError("TOKEN_ENCRYPTION_KEY must be base64url-encoded") from exc
    if len(key) != _KEY_SIZE:
        raise NotConfiguredError(
            f"TOKEN_ENCRYPTION_KEY must decode to {_KEY_SIZE} bytes (got {len(key)})"
        )
    return key


def generate_key() -> str:
    """Generate a fresh base64url key (for `.env` setup)."""
    return base64.urlsafe_b64encode(os.urandom(_KEY_SIZE)).decode()


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret string; returns a versioned, base64url ciphertext."""
    aesgcm = AESGCM(_load_key())
    nonce = os.urandom(_NONCE_SIZE)
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    return _PREFIX + base64.urlsafe_b64encode(nonce + ciphertext).decode()


def decrypt_secret(token: str) -> str:
    """Decrypt a value produced by `encrypt_secret`."""
    if not token.startswith(_PREFIX):
        raise DecryptionError("Unsupported ciphertext format")
    try:
        blob = base64.urlsafe_b64decode(token[len(_PREFIX) :])
    except ValueError as exc:
        raise DecryptionError("Ciphertext is not valid base64url") from exc
    nonce, ciphertext = blob[:_NONCE_SIZE], blob[_NONCE_SIZE:]
    try:
        return AESGCM(_load_key()).decrypt(nonce, ciphertext, None).decode("utf-8")
    except InvalidTag as exc:
        raise DecryptionError("Ciphertext failed authentication (wrong key?)") from exc
