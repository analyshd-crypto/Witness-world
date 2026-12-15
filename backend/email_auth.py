"""Optional SMTP-backed account email verification.

The local-first app does not require email. When an operator configures SMTP,
new accounts must verify their address before password sign-in is allowed.
Verification tokens are generated and stored by the account API, not here.
"""

from __future__ import annotations

import os
import re
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Mapping
from urllib.parse import urlsplit


_LOCAL_PART = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}$")
_DOMAIN_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)


class EmailConfigurationError(ValueError):
    pass


class EmailDeliveryError(RuntimeError):
    pass


@dataclass(frozen=True)
class SMTPConfig:
    host: str
    port: int
    sender: str
    public_base_url: str
    username: str | None = None
    password: str | None = None
    use_ssl: bool = False
    timeout_seconds: float = 10.0


def normalize_email(value: str) -> str:
    normalized = value.strip()
    if len(normalized) > 254 or "\r" in normalized or "\n" in normalized or normalized.count("@") != 1:
        raise ValueError("Enter a valid email address.")
    local, domain = normalized.rsplit("@", 1)
    if not _LOCAL_PART.fullmatch(local) or local.startswith(".") or local.endswith(".") or ".." in local:
        raise ValueError("Enter a valid email address.")
    try:
        ascii_domain = domain.encode("idna").decode("ascii").lower()
    except UnicodeError as error:
        raise ValueError("Enter a valid email address.") from error
    labels = ascii_domain.split(".")
    if not ascii_domain or len(ascii_domain) > 253 or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels):
        raise ValueError("Enter a valid email address.")
    return f"{local}@{ascii_domain}"


def config_from_env(environ: Mapping[str, str] | None = None) -> SMTPConfig | None:
    env = os.environ if environ is None else environ
    keys = (
        "TRION_SMTP_HOST",
        "TRION_SMTP_PORT",
        "TRION_SMTP_FROM",
        "TRION_SMTP_USERNAME",
        "TRION_SMTP_PASSWORD",
        "TRION_SMTP_USE_SSL",
        "TRION_SMTP_TIMEOUT_SECONDS",
        "TRION_PUBLIC_BASE_URL",
    )
    configured = any(env.get(key, "").strip() for key in keys)
    if not configured:
        return None

    host = env.get("TRION_SMTP_HOST", "").strip()
    sender_raw = env.get("TRION_SMTP_FROM", "").strip()
    public_base_url = env.get("TRION_PUBLIC_BASE_URL", "").strip()
    if not host or len(host) > 255 or any(character.isspace() for character in host):
        raise EmailConfigurationError("TRION_SMTP_HOST is invalid.")
    try:
        port = int(env.get("TRION_SMTP_PORT", ""))
    except ValueError as error:
        raise EmailConfigurationError("TRION_SMTP_PORT must be a valid port number.") from error
    if not 1 <= port <= 65535:
        raise EmailConfigurationError("TRION_SMTP_PORT must be between 1 and 65535.")
    try:
        sender = normalize_email(sender_raw)
    except ValueError as error:
        raise EmailConfigurationError("TRION_SMTP_FROM must be a valid email address.") from error

    parsed = urlsplit(public_base_url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise EmailConfigurationError("TRION_PUBLIC_BASE_URL must be a public HTTP(S) origin without credentials, query, or fragment.")
    if parsed.scheme == "http" and parsed.hostname.lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise EmailConfigurationError("TRION_PUBLIC_BASE_URL must use HTTPS outside localhost.")
    if len(public_base_url) > 512:
        raise EmailConfigurationError("TRION_PUBLIC_BASE_URL is too long.")

    username = env.get("TRION_SMTP_USERNAME", "").strip() or None
    password = env.get("TRION_SMTP_PASSWORD", "") or None
    if (username is None) != (password is None):
        raise EmailConfigurationError("SMTP username and password must be configured together.")
    ssl_raw = env.get("TRION_SMTP_USE_SSL", "false").strip().lower()
    if ssl_raw not in {"true", "false", "1", "0"}:
        raise EmailConfigurationError("TRION_SMTP_USE_SSL must be true or false.")
    try:
        timeout_seconds = float(env.get("TRION_SMTP_TIMEOUT_SECONDS", "10"))
    except ValueError as error:
        raise EmailConfigurationError("TRION_SMTP_TIMEOUT_SECONDS must be numeric.") from error
    if not 1 <= timeout_seconds <= 30:
        raise EmailConfigurationError("TRION_SMTP_TIMEOUT_SECONDS must be between 1 and 30.")

    return SMTPConfig(
        host=host,
        port=port,
        sender=sender,
        public_base_url=public_base_url.rstrip("/"),
        username=username,
        password=password,
        use_ssl=ssl_raw in {"true", "1"},
        timeout_seconds=timeout_seconds,
    )


def send_verification_email(config: SMTPConfig, recipient: str, username: str, token: str) -> None:
    normalized_recipient = normalize_email(recipient)
    if not token or len(token) > 128 or any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for character in token):
        raise ValueError("The verification token has an invalid format.")
    verification_url = f"{config.public_base_url}/#verify-email={token}"
    message = EmailMessage()
    message["From"] = config.sender
    message["To"] = normalized_recipient
    message["Subject"] = "Verify your Witness World email"
    message.set_content(
        f"Hello {username},\n\n"
        "Use this link to verify your Witness World account. It expires in 24 hours and can only be used once.\n\n"
        f"{verification_url}\n\n"
        "If you did not create this account, you can ignore this email."
    )

    try:
        if config.use_ssl:
            with smtplib.SMTP_SSL(
                config.host,
                config.port,
                timeout=config.timeout_seconds,
                context=ssl.create_default_context(),
            ) as server:
                server.ehlo()
                if config.username is not None and config.password is not None:
                    server.login(config.username, config.password)
                server.send_message(message)
        else:
            with smtplib.SMTP(config.host, config.port, timeout=config.timeout_seconds) as server:
                server.ehlo()
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
                if config.username is not None and config.password is not None:
                    server.login(config.username, config.password)
                server.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        # Error bodies can contain SMTP diagnostics and configuration details;
        # callers receive a constant message and logs never include credentials.
        raise EmailDeliveryError("The verification email could not be delivered.") from error
