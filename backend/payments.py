"""Paystack hosted-checkout integration with bounded, server-side verification.

Only opaque provider identifiers are persisted by the API. Card and bank
credentials remain on Paystack; account numbers are sent only for explicit
creator onboarding and are not written to logs or the application database.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import re
import ssl
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener


PAYSTACK_API = "https://api.paystack.co"
MAX_PROVIDER_RESPONSE_BYTES = 1_000_000
WEBHOOK_TOLERANCE_SECONDS = 300
SUPPORTED_CURRENCIES = frozenset({"GHS", "KES", "NGN", "ZAR"})


class PaymentError(RuntimeError):
    """Safe-to-report payment integration error."""


class PaymentConfigurationError(PaymentError):
    pass


class PaymentProviderUnavailable(PaymentError):
    pass


class PaymentVerificationError(PaymentError):
    pass


@dataclass(frozen=True)
class PaystackConfig:
    secret_key: str
    webhook_secret: str
    public_base_url: str
    currency: str

    @property
    def callback_url(self) -> str:
        return f"{self.public_base_url.rstrip('/')}/payments/return"

    @classmethod
    def from_env(cls) -> "PaystackConfig | None":
        secret = os.getenv("TRION_PAYSTACK_SECRET_KEY", "").strip()
        webhook = os.getenv("TRION_PAYSTACK_WEBHOOK_SECRET", "").strip()
        base_url = os.getenv("TRION_PUBLIC_BASE_URL", "").strip().rstrip("/")
        currency = os.getenv("TRION_PAYSTACK_CURRENCY", "NGN").strip().upper()
        configured = any((secret, webhook))
        if not configured:
            return None
        if not secret or not webhook or not base_url:
            raise PaymentConfigurationError("Paystack configuration is incomplete.")
        if not re.fullmatch(r"sk_(?:test|live)_[A-Za-z0-9]+", secret):
            raise PaymentConfigurationError("Paystack secret key format is invalid.")
        if not webhook.startswith("whsec_") or len(webhook) < 20:
            raise PaymentConfigurationError("Paystack webhook signing secret format is invalid.")
        if currency not in SUPPORTED_CURRENCIES:
            raise PaymentConfigurationError("Paystack currency is not supported by this integration.")
        from urllib.parse import urlsplit

        parsed = urlsplit(base_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise PaymentConfigurationError("Paystack requires a public HTTPS application URL.")
        hostname = parsed.hostname.rstrip(".").lower()
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None
        if address is not None or hostname == "localhost" or hostname.endswith((".localhost", ".local", ".internal")) or "." not in hostname:
            raise PaymentConfigurationError("Paystack requires a public DNS hostname for callback delivery.")
        return cls(secret, webhook, base_url, currency)


def payment_processing_status() -> str:
    try:
        return "ready" if PaystackConfig.from_env() else "not_configured"
    except PaymentConfigurationError:
        return "misconfigured"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class PaystackClient:
    """Small fixed-origin client; no caller-controlled URLs or redirects."""

    def __init__(self, config: PaystackConfig):
        self.config = config
        self._opener = build_opener(_NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))

    def request_json(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not path.startswith("/") or path.startswith("//") or ".." in path.split("/"):
            raise PaymentConfigurationError("Invalid payment provider route.")
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
        request = Request(
            PAYSTACK_API + path,
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {self.config.secret_key}",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": "WitnessWorld/1.0",
            },
        )
        try:
            with self._opener.open(request, timeout=8) as response:
                raw = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
        except (HTTPError, URLError, TimeoutError, OSError) as error:
            # Do not include provider response text or credentials in an API error/log.
            raise PaymentProviderUnavailable("Payment provider is temporarily unavailable.") from error
        if len(raw) > MAX_PROVIDER_RESPONSE_BYTES:
            raise PaymentProviderUnavailable("Payment provider returned an oversized response.")
        try:
            result = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise PaymentProviderUnavailable("Payment provider returned an invalid response.") from error
        if not isinstance(result, dict) or result.get("status") is not True:
            raise PaymentProviderUnavailable("Payment provider could not complete the request.")
        return result

    def resolve_bank_account(self, bank_code: str, account_number: str) -> dict[str, Any]:
        query = urlencode({"bank_code": bank_code, "account_number": account_number})
        result = self.request_json("GET", f"/bank/resolve?{query}")
        data = result.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("account_name"), str) or not data["account_name"].strip():
            raise PaymentVerificationError("The bank account could not be verified.")
        resolved_number = data.get("account_number")
        if resolved_number is not None and str(resolved_number) != account_number:
            raise PaymentVerificationError("The verified account number does not match the submitted number.")
        return data

    def list_banks(self, currency: str) -> list[dict[str, str]]:
        query = urlencode({"currency": currency, "perPage": 100})
        result = self.request_json("GET", f"/bank?{query}")
        rows = result.get("data")
        if not isinstance(rows, list):
            raise PaymentProviderUnavailable("Payment provider returned no bank list.")
        banks = []
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("name"), str) and isinstance(row.get("code"), str):
                banks.append({"name": row["name"][:100], "code": row["code"][:24]})
        return banks

    def create_subaccount(self, *, business_name: str, bank_code: str, account_number: str, email: str, currency: str) -> dict[str, Any]:
        result = self.request_json("POST", "/subaccount", {
            "business_name": business_name,
            "settlement_bank": bank_code,
            "account_number": account_number,
            "percentage_charge": 15,
            "primary_contact_email": email,
        })
        data = result.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("subaccount_code"), str) or data.get("currency") != currency:
            raise PaymentProviderUnavailable("Payment provider did not create a payout account.")
        return data

    def initialize_transaction(self, *, email: str, amount_minor: int, currency: str, reference: str, subaccount_code: str) -> dict[str, Any]:
        result = self.request_json("POST", "/transaction/initialize", {
            "email": email,
            "amount": amount_minor,
            "currency": currency,
            "reference": reference,
            "callback_url": self.config.callback_url,
            "subaccount": subaccount_code,
            # Paystack's split uses the creator subaccount's 85% share and keeps
            # its 15% percentage_charge in the platform account. The platform
            # bears the provider fee so the advertised split stays gross-based.
            "bearer": "account",
        })
        data = result.get("data")
        if not isinstance(data, dict) or data.get("reference") != reference:
            raise PaymentProviderUnavailable("Payment provider returned an invalid checkout reference.")
        checkout_url = data.get("authorization_url")
        if not isinstance(checkout_url, str):
            raise PaymentProviderUnavailable("Payment provider returned no checkout URL.")
        from urllib.parse import urlsplit

        parsed = urlsplit(checkout_url)
        if parsed.scheme != "https" or parsed.hostname != "checkout.paystack.com" or parsed.username or parsed.password:
            raise PaymentProviderUnavailable("Payment provider returned an unsafe checkout URL.")
        return data

    def verify_transaction(self, reference: str) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", reference):
            raise PaymentVerificationError("Invalid payment reference.")
        result = self.request_json("GET", f"/transaction/verify/{quote(reference, safe='')}")
        data = result.get("data")
        if not isinstance(data, dict):
            raise PaymentVerificationError("Payment provider returned no transaction.")
        return data


def verify_webhook_signature(raw_body: bytes, header: str | None, signing_secret: str, *, now: float | None = None) -> bool:
    """Validate the timestamped Paystack v1 HMAC over the exact request bytes."""
    if not header or len(header) > 2048:
        return False
    timestamp: int | None = None
    signatures: list[str] = []
    for item in header.split(","):
        key, separator, value = item.strip().partition("=")
        if not separator:
            continue
        if key == "t":
            if timestamp is not None or not value.isdigit():
                return False
            timestamp = int(value)
        elif key == "v1":
            key_id, split, signature = value.partition(":")
            if split and re.fullmatch(r"whk_[A-Za-z0-9_-]+", key_id) and re.fullmatch(r"[0-9a-f]{128}", signature):
                signatures.append(signature)
        # Paystack documents additional fields as ignorable. Unknown values
        # do not alter the authenticated material.
    if timestamp is None or not signatures:
        return False
    current = time.time() if now is None else now
    if abs(current - timestamp) > WEBHOOK_TOLERANCE_SECONDS:
        return False
    signed = str(timestamp).encode("ascii") + b"." + raw_body
    expected = hmac.new(signing_secret.encode("utf-8"), signed, hashlib.sha512).hexdigest()
    return any(hmac.compare_digest(expected, supplied) for supplied in signatures)


def verified_transaction_matches(transaction: dict[str, Any], *, reference: str, amount_minor: int, currency: str) -> tuple[str, int]:
    """Return transaction ID and fee after exact provider-side settlement checks."""
    if transaction.get("status") != "success" or transaction.get("reference") != reference:
        raise PaymentVerificationError("Payment has not been verified as successful.")
    amount = transaction.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount != amount_minor:
        raise PaymentVerificationError("Verified payment amount does not match the support intent.")
    if transaction.get("currency") != currency:
        raise PaymentVerificationError("Verified payment currency does not match the support intent.")
    transaction_id = transaction.get("id")
    if isinstance(transaction_id, bool) or not isinstance(transaction_id, (int, str)) or not str(transaction_id).isdigit():
        raise PaymentVerificationError("Verified payment has no valid provider transaction ID.")
    fee = transaction.get("fees")
    if isinstance(fee, bool) or not isinstance(fee, int) or fee < 0:
        raise PaymentVerificationError("Payment provider did not report a valid transaction fee.")
    return str(transaction_id), fee
