"""Local-first password and opaque-session primitives for TRION."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import unicodedata


PASSWORD_MIN_LENGTH = 15
SCRYPT_N = 1 << 17
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_BYTES = 32

# A small local denylist for widely used passwords and predictable long variants.
# Values are normalized before comparison; the list can be extended by an operator
# without sending candidate passwords to a third party.
_COMMON_PASSWORDS = frozenset(
    """
    123456789012345 1234567890123456 12345678901234567890
    000000000000000 111111111111111 1111111111111111
    qwertyuiopasdfg qwertyuiopasdfgh qwertyuiopasdfghj
    passwordpassword passwordpassword1 password123456789
    password12345678 password1234567 welcome2026welcome
    letmeinletmein letmein123456789 adminadminadmin
    changemechangeme changemechangeme1 iloveyouiloveyou
    thisismypassword thisisapassword thisismysecurepassword
    triontriontrion witnessworld2026
    """.split()
)


def _compact_secret(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


def validate_new_password(password: str, username: str | None = None) -> None:
    """Enforce length and local common/service-context password blocks."""
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"Choose a password with at least {PASSWORD_MIN_LENGTH} characters.")
    compact = _compact_secret(password)
    if compact in _COMMON_PASSWORDS:
        raise ValueError("Choose a password that is not on the common-password blocklist.")
    if compact in {"trion", "witnessworld", "trionwitnessworld", "witnessworldtrion"}:
        raise ValueError("Choose a password that does not use the service name.")
    if username and compact == _compact_secret(username):
        raise ValueError("Your password cannot be your username.")


def password_hash(password: str) -> tuple[str, str]:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_BYTES, maxmem=256 * 1024 * 1024)
    return salt.hex(), digest.hex()


def password_matches(password: str, salt_hex: str, digest_hex: str) -> bool:
    try:
        candidate = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_BYTES, maxmem=256 * 1024 * 1024)
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)
