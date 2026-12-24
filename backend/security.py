"""Helpers for hashing identifiers and encrypting short-lived eval API keys."""
import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken


def sha256_hex(value: str, length: int = 64) -> str:
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()[:length]


def tenant_hash(api_key: str) -> str:
    """Short non-reversible tenant fingerprint safe for logs, DB keys, and caches."""
    return sha256_hex(f"tenant:{api_key}", length=16)


def phone_hash(phone: str) -> str:
    """Hash normalised phone digits so raw numbers are never stored in opt-outs or logs."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) > 10:
        digits = digits[-10:]
    return sha256_hex(f"phone:{digits}", length=32)


def _fernet(secret_key: str) -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(secret_key.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_secret(plaintext: str, secret_key: str) -> str:
    return _fernet(secret_key).encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str, secret_key: str) -> str | None:
    if not token:
        return None
    try:
        return _fernet(secret_key).decrypt(token.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None
