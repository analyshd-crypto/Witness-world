from __future__ import annotations

import hashlib
import hmac
import os
import unittest
from unittest.mock import patch

from backend import payments


class PaystackSecurityTests(unittest.TestCase):
    def test_provider_split_keeps_the_creator_at_85_percent_and_fees_on_platform(self):
        config = payments.PaystackConfig(
            "sk_test_example123",
            "whsec_example_signing_secret_123456",
            "https://witness.example.com",
            "NGN",
        )
        client = payments.PaystackClient(config)
        with patch.object(client, "request_json", return_value={
            "status": True,
            "data": {"subaccount_code": "ACCT_test", "currency": "NGN"},
        }) as request:
            account = client.create_subaccount(
                business_name="Creator",
                bank_code="058",
                account_number="0000001234",
                email="creator@example.test",
                currency="NGN",
            )
        self.assertEqual(account["subaccount_code"], "ACCT_test")
        account_payload = request.call_args.args[2]
        self.assertEqual(account_payload["settlement_bank"], "058")
        self.assertEqual(account_payload["percentage_charge"], 15)
        self.assertNotIn("bank_code", account_payload)
        self.assertEqual(account_payload["account_number"], "0000001234")

        with patch.object(client, "request_json", return_value={
            "status": True,
            "data": {"reference": "ww-reference-123456", "authorization_url": "https://checkout.paystack.com/abc"},
        }) as request:
            checkout = client.initialize_transaction(
                email="supporter@example.test",
                amount_minor=2500,
                currency="NGN",
                reference="ww-reference-123456",
                subaccount_code="ACCT_test",
            )
        self.assertEqual(checkout["authorization_url"], "https://checkout.paystack.com/abc")
        checkout_payload = request.call_args.args[2]
        self.assertEqual(checkout_payload["subaccount"], "ACCT_test")
        self.assertEqual(checkout_payload["bearer"], "account")
        self.assertEqual(checkout_payload["callback_url"], "https://witness.example.com/payments/return")

    def test_webhook_signature_covers_timestamp_and_exact_raw_body(self):
        secret = "whsec_example_signing_secret_123456"
        body = b'{"event":"charge.success","data":{"id":123}}'
        now = 1_800_000_000
        timestamp = str(now)
        digest = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha512).hexdigest()

        signed_header = f"t={timestamp},v1=whk_testkey:{digest}"
        self.assertTrue(payments.verify_webhook_signature(body, signed_header, secret, now=now))
        self.assertFalse(payments.verify_webhook_signature(body + b" ", signed_header, secret, now=now))
        self.assertFalse(payments.verify_webhook_signature(body, f"t={now - 301},v1=whk_testkey:{digest}", secret, now=now))
        self.assertFalse(payments.verify_webhook_signature(body, f"t={timestamp},v1=whk_testkey:{'0' * 128}", secret, now=now))

    def test_webhook_signature_rejects_ambiguous_or_oversized_headers(self):
        secret = "whsec_example_signing_secret_123456"
        self.assertFalse(payments.verify_webhook_signature(b"{}", None, secret))
        self.assertFalse(payments.verify_webhook_signature(b"{}", "t=1,t=2,v1=whk_id:abc", secret))
        self.assertFalse(payments.verify_webhook_signature(b"{}", "x" * 2049, secret))

    def test_provider_transaction_requires_exact_success_amount_currency_and_fee(self):
        base = {"id": 12345, "reference": "ww-reference-123456", "status": "success", "amount": 2500, "currency": "NGN", "fees": 100}
        self.assertEqual(
            payments.verified_transaction_matches(base, reference="ww-reference-123456", amount_minor=2500, currency="NGN"),
            ("12345", 100),
        )
        for change in (
            {"status": "pending"},
            {"amount": 2499},
            {"currency": "USD"},
            {"fees": None},
            {"id": True},
        ):
            with self.subTest(change=change), self.assertRaises(payments.PaymentVerificationError):
                payments.verified_transaction_matches({**base, **change}, reference="ww-reference-123456", amount_minor=2500, currency="NGN")

    def test_provider_is_off_until_all_strict_configuration_is_present(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(payments.PaystackConfig.from_env())
        with patch.dict(os.environ, {"TRION_PAYSTACK_SECRET_KEY": "sk_test_example123"}, clear=True):
            with self.assertRaises(payments.PaymentConfigurationError):
                payments.PaystackConfig.from_env()
        with patch.dict(os.environ, {
            "TRION_PAYSTACK_SECRET_KEY": "sk_test_example123",
            "TRION_PAYSTACK_WEBHOOK_SECRET": "whsec_example_signing_secret_123456",
            "TRION_PUBLIC_BASE_URL": "http://localhost:8000",
            "TRION_PAYSTACK_CURRENCY": "NGN",
        }, clear=True):
            with self.assertRaises(payments.PaymentConfigurationError):
                payments.PaystackConfig.from_env()


if __name__ == "__main__":
    unittest.main()
