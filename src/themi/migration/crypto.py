"""MG2, MG3: the keys two Themis pair with, and how a bundle is sealed to one.

Each Themi has two key pairs, made once: Ed25519 to sign what it sends, X25519 to receive. A
bundle is encrypted to the target's X25519 key (an ephemeral X25519 exchange, HKDF-SHA256,
AES-256-GCM) and signed by the source's Ed25519 key. Public keys travel as base64 text.
"""

from __future__ import annotations

import base64
import os

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

RAW = serialization.Encoding.Raw
INFO = b"themi account migration v1"


class CryptoError(Exception):
    """A signature or a seal that doesn't check out."""


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def unb64(text: str) -> bytes:
    try:
        return base64.b64decode(text.encode(), validate=True)
    except ValueError as exc:
        raise CryptoError("not base64") from exc


def _private_raw(key: Ed25519PrivateKey | X25519PrivateKey) -> bytes:
    return key.private_bytes(RAW, serialization.PrivateFormat.Raw, serialization.NoEncryption())


def new_keys() -> tuple[bytes, bytes]:
    """(sign private, box private), raw."""
    return _private_raw(Ed25519PrivateKey.generate()), _private_raw(X25519PrivateKey.generate())


def sign_public(sign_private: bytes) -> str:
    key = Ed25519PrivateKey.from_private_bytes(sign_private).public_key()
    return b64(key.public_bytes(RAW, serialization.PublicFormat.Raw))


def box_public(box_private: bytes) -> str:
    key = X25519PrivateKey.from_private_bytes(box_private).public_key()
    return b64(key.public_bytes(RAW, serialization.PublicFormat.Raw))


def sign(sign_private: bytes, data: bytes) -> str:
    return b64(Ed25519PrivateKey.from_private_bytes(sign_private).sign(data))


def verify(public: str, data: bytes, signature: str) -> None:
    try:
        Ed25519PublicKey.from_public_bytes(unb64(public)).verify(unb64(signature), data)
    except (InvalidSignature, ValueError) as exc:
        raise CryptoError("the signature doesn't match") from exc


def _key(shared: bytes, ephemeral: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=ephemeral, info=INFO).derive(shared)


def seal(box_public_key: str, data: bytes) -> bytes:
    """`data` encrypted so only the holder of `box_public_key`'s private key opens it."""
    try:
        theirs = X25519PublicKey.from_public_bytes(unb64(box_public_key))
    except ValueError as exc:
        raise CryptoError("not a public key") from exc
    ephemeral = X25519PrivateKey.generate()
    mine = ephemeral.public_key().public_bytes(RAW, serialization.PublicFormat.Raw)
    nonce = os.urandom(12)
    sealed = AESGCM(_key(ephemeral.exchange(theirs), mine)).encrypt(nonce, data, INFO)
    return mine + nonce + sealed


def open_sealed(box_private: bytes, sealed: bytes) -> bytes:
    if len(sealed) < 32 + 12 + 16:
        raise CryptoError("too short to be a bundle")
    theirs, nonce, body = sealed[:32], sealed[32:44], sealed[44:]
    shared = X25519PrivateKey.from_private_bytes(box_private).exchange(
        X25519PublicKey.from_public_bytes(theirs)
    )
    try:
        return AESGCM(_key(shared, theirs)).decrypt(nonce, body, INFO)
    except InvalidTag as exc:
        raise CryptoError("it wasn't sealed to this Themi, or it was changed") from exc
