"""AEAD encryption for module privacy at rest.

Every build that asks for encrypted code objects gets its own key; modules are
sealed with AES-256-GCM and only inlined back into a process by the generated
import-time loader. No hand-rolled crypto: only
:class:`cryptography.hazmat.primitives.ciphers.aead.AESGCM`.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

__all__ = [
    "CryptoError",
    "encrypt",
    "decrypt",
    "encrypt_source",
    "decrypt_source",
    "new_key",
    "new_nonce",
]

_NONCE_LENGTH = 12


class CryptoError(ValueError):
    """Raised when a sealed payload is malformed or fails authentication."""


@dataclass(frozen=True)
class SealedBytes:
    """The wire format of a sealed payload: nonce followed by ciphertext."""

    nonce: bytes
    ciphertext: bytes

    def to_bytes(self) -> bytes:
        return self.nonce + self.ciphertext

    @classmethod
    def from_bytes(cls, payload: bytes) -> SealedBytes:
        if len(payload) < _NONCE_LENGTH:
            raise CryptoError("sealed payload is too short")
        return cls(
            nonce=payload[:_NONCE_LENGTH],
            ciphertext=payload[_NONCE_LENGTH:],
        )


def new_key() -> bytes:
    """Return a fresh AES-256 key (32 bytes) from the OS CSPRNG."""
    return secrets.token_bytes(32)


def new_nonce() -> bytes:
    """Return a fresh 12-byte GCM nonce from the OS CSPRNG."""
    return secrets.token_bytes(_NONCE_LENGTH)


def encrypt(
    key: bytes,
    data: bytes,
    *,
    aad: bytes | None = None,
    nonce: bytes | None = None,
) -> bytes:
    """Seal ``data`` with AES-256-GCM.

    The nonce is prepended to the ciphertext (tag is appended by the AEAD
    scheme). ``aad`` authenticates but does not encrypt. Pass an explicit
    ``nonce`` (12 bytes) for reproducible builds; otherwise a fresh CSPRNG
    nonce is drawn.
    """
    _check_key_material(key)
    nonce = nonce or new_nonce()
    if len(nonce) != _NONCE_LENGTH:
        raise CryptoError("AES-256-GCM nonces must be exactly 12 bytes")
    ciphertext = AESGCM(key).encrypt(nonce, data, aad)
    return SealedBytes(nonce=nonce, ciphertext=ciphertext).to_bytes()


def decrypt(key: bytes, payload: bytes, *, aad: bytes | None = None) -> bytes:
    """Unseal :func:`encrypt`-produced bytes and verify authenticity."""
    _check_key_material(key)
    sealed = SealedBytes.from_bytes(payload)
    try:
        return AESGCM(key).decrypt(sealed.nonce, sealed.ciphertext, aad)
    except InvalidTag as exc:
        raise CryptoError("sealed payload failed authentication") from exc


def encrypt_source(
    key: bytes,
    source: str,
    *,
    aad: bytes | None = None,
    nonce: bytes | None = None,
) -> bytes:
    """Encrypt a module's textual source."""
    return encrypt(key, source.encode("utf-8"), aad=aad, nonce=nonce)


def decrypt_source(key: bytes, payload: bytes, *, aad: bytes | None = None) -> str:
    """Decrypt bytes produced by :func:`encrypt_source` back to text."""
    return decrypt(key, payload, aad=aad).decode("utf-8")


def _check_key_material(key: bytes) -> None:
    if len(key) != 32:
        raise CryptoError("AES-256 keys must be exactly 32 bytes")
