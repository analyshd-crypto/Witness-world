from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch


class PaystackLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-payments-")
        cls.previous_db = os.environ.get("TRION_DB_PATH")
        cls.previous_url = os.environ.pop("TRION_DATABASE_URL", None)
        cls.previous_media_dir = os.environ.get("TRION_MEDIA_DIR")
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "payments.sqlite3")
        os.environ["TRION_MEDIA_DIR"] = os.path.join(cls.temp_dir.name, "media")
        from fastapi.testclient import TestClient

        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        app_module = importlib.import_module("backend.main")
        importlib.reload(app_module)
        cls.app = app_module
        cls.creator = TestClient(app_module.app)
        cls.supporter = TestClient(app_module.app)
        cls.creator.__enter__()
        cls.supporter.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.supporter.__exit__(None, None, None)
        cls.creator.__exit__(None, None, None)
        if cls.previous_db is None:
            os.environ.pop("TRION_DB_PATH", None)
        else:
            os.environ["TRION_DB_PATH"] = cls.previous_db
        if cls.previous_url is not None:
            os.environ["TRION_DATABASE_URL"] = cls.previous_url
        if cls.previous_media_dir is None:
            os.environ.pop("TRION_MEDIA_DIR", None)
        else:
            os.environ["TRION_MEDIA_DIR"] = cls.previous_media_dir
        cls.temp_dir.cleanup()

    def setUp(self):
        self.env = patch.dict(os.environ, {
            "TRION_PAYSTACK_SECRET_KEY": "sk_test_paymentflow123",
            "TRION_PAYSTACK_WEBHOOK_SECRET": "whsec_paymentflow_signing_secret_123456",
            "TRION_PAYSTACK_CURRENCY": "NGN",
            "TRION_PUBLIC_BASE_URL": "https://witness.example.com",
            "TRION_SMTP_HOST": "",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    @staticmethod
    def write_headers(client):
        return {"Origin": "http://testserver", "X-CSRF-Token": client.cookies.get("trion_csrf", "")}

    def register_verified(self, client, username, email):
        response = client.post("/api/auth/register", json={"username": username, "password": "A strong payment password 2040"}, headers={"Origin": "http://testserver"})
        self.assertEqual(response.status_code, 201, response.text)
        with self.app.db() as connection:
            connection.execute("UPDATE users SET email=?,email_verified_at=? WHERE username=?", (email, self.app.utc_now(), username))
        login = client.post("/api/auth/login", json={"username": username, "password": "A strong payment password 2040"}, headers={"Origin": "http://testserver"})
        self.assertEqual(login.status_code, 200, login.text)

    def test_checkout_webhook_settles_exactly_once_and_reconciles_fees(self):
        self.register_verified(self.creator, "payment_creator", "creator@example.test")
        self.register_verified(self.supporter, "payment_supporter", "supporter@example.test")
        work = self.creator.post("/api/creations", json={
            "title": "A public water filter record",
            "creator": "Payment Creator",
            "domain": "Water",
            "entity_kind": "Collective",
            "summary": "A public record for testing verified support and payment ledger reconciliation.",
            "tags": ["water"],
            "public": True,
        }, headers=self.write_headers(self.creator))
        self.assertEqual(work.status_code, 201, work.text)
        creation_id = work.json()["id"]

        class FakePaystackClient:
            references = []
            transaction = None

            def __init__(self, config):
                self.config = config

            def resolve_bank_account(self, bank_code, account_number):
                self.asserted_bank = (bank_code, account_number)
                return {"account_name": "Payment Creator"}

            def create_subaccount(self, **kwargs):
                self.asserted_subaccount = kwargs
                return {"subaccount_code": "ACCT_payment_creator", "currency": "NGN"}

            def initialize_transaction(self, **kwargs):
                self.references.append(kwargs["reference"])
                self.checkout_request = kwargs
                return {"reference": kwargs["reference"], "authorization_url": "https://checkout.paystack.com/opaque-test-url"}

            def verify_transaction(self, reference):
                if reference != self.references[0]:
                    raise AssertionError("Verified reference did not match initialized checkout.")
                return dict(self.transaction)

        with patch.object(self.app.payments, "PaystackClient", FakePaystackClient):
            resolved = self.creator.post("/api/payments/accounts/resolve", json={"settlement_bank": "058", "account_number": "0000001234", "currency": "NGN"}, headers=self.write_headers(self.creator))
            self.assertEqual(resolved.status_code, 200, resolved.text)
            connected = self.creator.post("/api/payments/accounts", json={"settlement_bank": "058", "account_number": "0000001234", "currency": "NGN", "confirm_account_name": "Payment Creator"}, headers=self.write_headers(self.creator))
            self.assertEqual(connected.status_code, 201, connected.text)
            self.assertEqual(connected.json()["account_last4"], "1234")

            support_payload = {"amount_cents": 2500, "currency": "NGN", "idempotency_key": "support-intent-test-key-2026"}
            checkout = self.supporter.post(f"/api/creations/{creation_id}/support", json=support_payload, headers=self.write_headers(self.supporter))
            self.assertEqual(checkout.status_code, 201, checkout.text)
            self.assertEqual(checkout.json()["checkout_url"], "https://checkout.paystack.com/opaque-test-url")
            reference = FakePaystackClient.references[0]
            repeated = self.supporter.post(f"/api/creations/{creation_id}/support", json=support_payload, headers=self.write_headers(self.supporter))
            self.assertEqual(repeated.json()["checkout_url"], checkout.json()["checkout_url"])
            self.assertEqual(len(FakePaystackClient.references), 1)

            body = json.dumps({"event": "charge.success", "data": {"id": 912345, "reference": reference}}, separators=(",", ":")).encode()
            signing_secret = self.app.payments.PaystackConfig.from_env().webhook_secret

            def post_webhook(transaction):
                FakePaystackClient.transaction = transaction
                timestamp = str(int(time.time()))
                digest = hmac.new(signing_secret.encode(), timestamp.encode() + b"." + body, hashlib.sha512).hexdigest()
                return self.supporter.post("/api/integrations/payments/paystack/webhook", content=body, headers={"Paystack-Signature": f"t={timestamp},v1=whk_testkey:{digest}", "Content-Type": "application/json"})

            invalid_amount = post_webhook({"id": 912345, "reference": reference, "status": "success", "amount": 2499, "currency": "NGN", "fees": 100})
            self.assertEqual(invalid_amount.status_code, 409, invalid_amount.text)
            with self.app.db() as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) AS n FROM commons_ledger").fetchone()["n"], 0)

            transaction = {"id": 912345, "reference": reference, "status": "success", "amount": 2500, "currency": "NGN", "fees": 100}
            settled = post_webhook(transaction)
            self.assertEqual(settled.status_code, 200, settled.text)
            replay = post_webhook(transaction)
            self.assertEqual(replay.status_code, 200, replay.text)
            returned = self.supporter.get(f"/api/payments/return?reference={reference}")
            self.assertEqual(returned.status_code, 200, returned.text)
            self.assertTrue(returned.json()["payment_processed"])

        with self.app.db() as connection:
            rows = connection.execute("SELECT gross_cents,creator_cents,commons_cents,provider_fee_cents,provider_transaction_id FROM commons_ledger").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(dict(rows[0]), {"gross_cents": 2500, "creator_cents": 2125, "commons_cents": 375, "provider_fee_cents": 100, "provider_transaction_id": "912345"})
            self.assertEqual(connection.execute("SELECT status FROM funding_intents").fetchone()["status"], "settled")
            self.assertEqual(connection.execute("SELECT witnessed_cents FROM creations WHERE id=?", (creation_id,)).fetchone()["witnessed_cents"], 2500)
            self.assertEqual(connection.execute("SELECT COUNT(*) AS n FROM payment_provider_events").fetchone()["n"], 1)
            account = connection.execute("SELECT account_last4,status FROM payment_accounts").fetchone()
            self.assertEqual(dict(account), {"account_last4": "1234", "status": "ready"})

        commons_status = self.supporter.get("/api/commons").json()
        self.assertEqual(commons_status["payment_processing"], "ready")
        self.assertEqual(commons_status["settled"]["commons_net_after_provider_fees_cents"], 275)


if __name__ == "__main__":
    unittest.main()
