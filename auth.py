"""Passwords are never stored as plain text. We store a random salt and a PBKDF2 hash."""
import hashlib
import hmac
import re
import secrets

ITERATIONS = 200_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_email(addr) -> bool:
    return bool(EMAIL_RE.match((addr or "").strip()))


def hash_password(password: str, salt: str = None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), ITERATIONS).hex()
    return salt, digest


def check_password(password: str, salt: str, digest: str) -> bool:
    if not salt or not digest:
        return False
    _, candidate = hash_password(password or "", salt)
    return hmac.compare_digest(candidate, digest)
