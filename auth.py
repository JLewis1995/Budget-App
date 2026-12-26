"""Login for the budget app.

The first username and password come from the BUDGET_USER and BUDGET_PASSWORD environment variables.
After someone changes them on the Settings page, the username is stored in the setting table and the
password is stored as a salted scrypt hash in the same table. The stored values are used from then on.
"""
import hashlib
import os
import re
import secrets

from db import db

ENV_USER = os.environ.get("BUDGET_USER", "budget")
ENV_PASSWORD = os.environ.get("BUDGET_PASSWORD") or ""
MIN_LENGTH = 12
PASSWORD_KEY = "password_hash"
USERNAME_KEY = "username"
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,32}$")


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def _verify_hash(password, stored):
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
            n=int(n), r=int(r), p=int(p), dklen=len(digest_hex) // 2,
        )
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(digest.hex(), digest_hex)


def _setting(key):
    with db() as c:
        row = c.execute("SELECT value FROM setting WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def current_username():
    return _setting(USERNAME_KEY) or ENV_USER


def password_ok(password):
    """True if the password matches the one in use (the stored hash, or the environment password before any change)."""
    stored = _setting(PASSWORD_KEY)
    if stored:
        return _verify_hash(password, stored)
    return secrets.compare_digest(password.encode("utf-8"), ENV_PASSWORD.encode("utf-8"))


def check_login(user, password):
    user_ok = secrets.compare_digest(user.encode("utf-8"), current_username().encode("utf-8"))
    return user_ok and password_ok(password)


def valid_username(name):
    return bool(_USERNAME_RE.match(name or ""))


def set_password(new_password):
    _store(PASSWORD_KEY, hash_password(new_password))


def set_username(new_username):
    _store(USERNAME_KEY, new_username)


def _store(key, value):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", (key, value))
