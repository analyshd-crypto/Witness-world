import importlib
import asyncio
import hashlib
import math
import os
import struct
import tempfile
import threading
import unittest
import zlib
from unittest.mock import patch


class WitnessWorldProductFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-flow-")
        cls.previous_db = os.environ.get("TRION_DB_PATH")
        cls.previous_url = os.environ.pop("TRION_DATABASE_URL", None)
        cls.previous_media_dir = os.environ.get("TRION_MEDIA_DIR")
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "product.sqlite3")
        os.environ["TRION_MEDIA_DIR"] = os.path.join(cls.temp_dir.name, "media")
        from fastapi.testclient import TestClient

        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        app_module = importlib.import_module("backend.main")
        importlib.reload(app_module)
        cls.app_module = app_module
        if os.path.abspath(database_module.DB_PATH) != os.path.abspath(os.environ["TRION_DB_PATH"]):
            raise RuntimeError("Product-flow tests must use their isolated temporary database.")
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

    @staticmethod
    def write_headers(client):
        return {
            "Origin": "http://testserver",
            "X-CSRF-Token": client.cookies.get("trion_csrf", ""),
        }

    def insert_auth_test_user(self, username):
        with self.app_module.db() as connection:
            connection.execute(
                "INSERT INTO users(id,username,password_salt,password_hash,role,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (f"auth-test-{username}", username, "00" * 16, "00" * 32, "member", self.app_module.utc_now()),
            )

    def test_core_product_routes_publish_typed_response_schemas(self):
        schema = self.creator.get("/openapi.json")
        self.assertEqual(schema.status_code, 200, schema.text)
        paths = schema.json()["paths"]
        integrity = paths["/api/creations/{creation_id}/integrity"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        connections = paths["/api/connections"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        timeline = paths["/api/world/timeline"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        health = paths["/api/health"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        auth_status = paths["/api/auth/status"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        profile = paths["/api/profile"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        protocol_catalog = paths["/api/protocol/catalog"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        protocol_calculation = paths["/api/protocol/calculate"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        spectral_analysis = paths["/api/integrations/sensors/analyze"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        protocol_history = paths["/api/protocol/history"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertTrue(integrity.endswith("CreationIntegrityResponse"))
        self.assertTrue(connections["type"] == "array")
        self.assertTrue(connections["items"]["$ref"].endswith("ConnectionCandidateResponse"))
        self.assertTrue(timeline.endswith("WorldTimelineResponse"))
        self.assertTrue(health.endswith("HealthResponse"))
        self.assertTrue(auth_status.endswith("AuthenticationStatusResponse"))
        self.assertTrue(profile.endswith("ProfileResponse"))
        self.assertTrue(protocol_catalog.endswith("FormulaCatalogResponse"))
        self.assertTrue(protocol_calculation.endswith("FormulaCalculationResponse"))
        self.assertTrue(spectral_analysis.endswith("SpectralAnalysisResponse"))
        self.assertEqual(protocol_history["type"], "array")
        self.assertTrue(protocol_history["items"]["$ref"].endswith("FormulaHistoryItemResponse"))
        profile_read_security = paths["/api/profile"]["get"]["security"]
        profile_write = paths["/api/profile"]["put"]
        self.assertEqual(profile_read_security, [{"WitnessSessionCookie": []}])
        self.assertEqual(profile_write["security"], [{
            "WitnessSessionCookie": [], "WitnessCsrfCookie": [], "WitnessCsrfHeader": [],
        }])
        self.assertTrue(any(
            parameter.get("in") == "header" and parameter.get("name") == "Origin" and parameter.get("required")
            for parameter in profile_write["parameters"]
        ))
        sensor_write = paths["/api/integrations/sensors/analyze"]["post"]
        self.assertEqual(sensor_write["security"], profile_write["security"])
        for path_item in paths.values():
            for operation in path_item.values():
                for requirement in operation.get("security", []):
                    if "WitnessCsrfHeader" in requirement:
                        self.assertIn("WitnessSessionCookie", requirement)

    def test_native_signal_analysis_api_is_authenticated_bounded_and_non_persistent(self):
        from fastapi.testclient import TestClient

        with TestClient(self.app_module.app) as client:
            denied = client.post(
                "/api/integrations/sensors/analyze",
                json={"sample_rate_hz": 64, "samples": [0.0, 1.0]},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(denied.status_code, 401, denied.text)

            registered = client.post(
                "/api/auth/register",
                json={"username": "signal_researcher", "password": "A long signal password 2040"},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            headers = self.write_headers(client)
            samples = [math.sin(2 * math.pi * 8 * index / 64) for index in range(64)]

            with self.app_module.db() as connection:
                audit_before = connection.execute("SELECT COUNT(*) AS total FROM audit_log").fetchone()["total"]
                formula_runs_before = connection.execute("SELECT COUNT(*) AS total FROM formula_runs").fetchone()["total"]

            analyzed = client.post(
                "/api/integrations/sensors/analyze",
                json={"sample_rate_hz": 64, "samples": samples},
                headers=headers,
            )
            self.assertEqual(analyzed.status_code, 200, analyzed.text)
            profile = analyzed.json()
            self.assertEqual(profile["sample_count"], 64)
            self.assertAlmostEqual(profile["dominant_frequency_hz"], 8.0, places=6)
            self.assertEqual(profile["status"], "research_candidate")
            self.assertEqual(profile["source"], "caller_supplied_frame")
            self.assertFalse(profile["sensor_calibration_verified"])
            self.assertFalse(profile["persisted"])

            invalid = client.post(
                "/api/integrations/sensors/analyze",
                json={"sample_rate_hz": 64, "samples": [0.0, 1.0, 0.0]},
                headers=headers,
            )
            self.assertEqual(invalid.status_code, 422, invalid.text)

            with self.app_module.db() as connection:
                audit_after = connection.execute("SELECT COUNT(*) AS total FROM audit_log").fetchone()["total"]
                formula_runs_after = connection.execute("SELECT COUNT(*) AS total FROM formula_runs").fetchone()["total"]
            self.assertEqual(audit_after, audit_before)
            self.assertEqual(formula_runs_after, formula_runs_before)

        catalog_response = self.creator.get("/api/protocol/catalog")
        self.assertEqual(catalog_response.status_code, 200, catalog_response.text)
        catalog = catalog_response.json()
        self.assertEqual(catalog["callable_operation_count"], len(catalog["calculators"]))
        contracts = {item["name"]: item for item in catalog["operations"]}
        self.assertEqual(contracts["source_credibility_update"]["required_inputs"], [
            "prior", "elapsed_days", "verification_events", "beta_update",
        ])

    def test_required_text_fields_reject_whitespace_only_values_before_writes(self):
        from fastapi.testclient import TestClient

        with patch.object(self.app_module, "password_hash", return_value=("ab" * 16, "cd" * 32)), TestClient(
            self.app_module.app, client=("198.51.100.89", 47889)
        ) as client:
            registered = client.post(
                "/api/auth/register",
                json={"username": "trim_validation_member", "password": "Trim validation password 2040"},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            headers = self.write_headers(client)

            profile = client.put(
                "/api/profile",
                json={"display_name": "   ", "location": "", "visibility": "private"},
                headers=headers,
            )
            creation = client.post(
                "/api/creations",
                json={
                    "title": "   ",
                    "creator": "A valid author",
                    "domain": "Water",
                    "entity_kind": "Person",
                    "summary": "A sufficiently long description for this request validation test.",
                },
                headers=headers,
            )
            evidence = client.post(
                "/api/creations/work-missing/evidence",
                json={
                    "evidence_type": "field_note",
                    "title": "Evidence title",
                    "detail": "              ",
                    "visibility": "private",
                },
                headers=headers,
            )
            claim = client.post(
                "/api/research/claims",
                json={
                    "title": "A valid claim title",
                    "domain": "Research",
                    "claim_statement": "   ",
                    "method": "A valid method that has sufficient length for validation.",
                    "falsification_criteria": "A valid criterion with enough characters to pass.",
                },
                headers=headers,
            )

        self.assertEqual(profile.status_code, 422, profile.text)
        self.assertEqual(creation.status_code, 422, creation.text)
        self.assertEqual(evidence.status_code, 422, evidence.text)
        self.assertEqual(claim.status_code, 422, claim.text)

    def test_email_verification_delivery_retry_single_use_and_address_change(self):
        from backend.email_auth import EmailDeliveryError, SMTPConfig
        from fastapi.testclient import TestClient

        config = SMTPConfig(
            host="smtp.example.org",
            port=587,
            sender="accounts@example.org",
            public_base_url="https://witness.example.org",
        )
        delivered = []
        delivery_attempts = 0

        def deliver(_recipient, username, token):
            nonlocal delivery_attempts
            delivery_attempts += 1
            if username == "email_flow_member" and delivery_attempts == 1:
                raise EmailDeliveryError("temporary delivery failure")
            delivered.append(token)

        with patch.object(self.app_module, "password_hash", return_value=("ab" * 16, "cd" * 32)), patch.object(
            self.app_module,
            "password_matches",
            side_effect=lambda candidate, _salt, _digest: candidate == "Email flow password 2040",
        ), TestClient(self.app_module.app, client=("198.51.100.77", 47777)) as client:
            with patch.object(self.app_module, "EMAIL_AUTH_CONFIG", config), patch.object(
                self.app_module, "deliver_verification_email", side_effect=deliver
            ):
                registered = client.post(
                    "/api/auth/register",
                    json={
                        "username": "email_flow_member",
                        "password": "Email flow password 2040",
                        "email": "Member@Example.org",
                    },
                    headers={"Origin": "http://testserver"},
                )
                self.assertEqual(registered.status_code, 201, registered.text)
                registered_body = registered.json()
                self.assertFalse(registered_body["authenticated"])
                self.assertTrue(registered_body["email_verification_required"])
                self.assertFalse(registered_body["verification_email_sent"])
                self.assertEqual(len(registered_body["recovery_codes"]), self.app_module.RECOVERY_CODE_COUNT)
                self.assertNotIn("session", "".join(registered.headers.get_list("set-cookie")).lower())

                blocked_login = client.post(
                    "/api/auth/login",
                    json={"username": "email_flow_member", "password": "Email flow password 2040"},
                    headers={"Origin": "http://testserver"},
                )
                self.assertEqual(blocked_login.status_code, 403, blocked_login.text)

                with patch.object(self.app_module, "MAX_EMAIL_VERIFICATION_REQUESTS_PER_ADDRESS", 1):
                    resent = client.post(
                        "/api/auth/email/resend",
                        json={"email": "member@example.org"},
                        headers={"Origin": "http://testserver"},
                    )
                    throttled_resend = client.post(
                        "/api/auth/email/resend",
                        json={"email": "member@example.org"},
                        headers={"Origin": "http://testserver"},
                    )
                self.assertEqual(resent.status_code, 200, resent.text)
                self.assertEqual(throttled_resend.status_code, 200, throttled_resend.text)
                self.assertEqual(len(delivered), 1)
                self.assertEqual(resent.json(), throttled_resend.json())
                verification_token = delivered[0]
                self.assertNotIn(verification_token, resent.text)
                with self.app_module.db() as connection:
                    stored = connection.execute(
                        "SELECT token_hash FROM email_verification_tokens WHERE user_id=?",
                        (registered_body["user"]["id"],),
                    ).fetchone()
                self.assertEqual(stored["token_hash"], self.app_module.token_digest(verification_token))
                self.assertNotEqual(stored["token_hash"], verification_token)

                verified = client.post(
                    "/api/auth/email/verify",
                    json={"token": verification_token},
                    headers={"Origin": "http://testserver"},
                )
                self.assertEqual(verified.status_code, 200, verified.text)
                replay = client.post(
                    "/api/auth/email/verify",
                    json={"token": verification_token},
                    headers={"Origin": "http://testserver"},
                )
                self.assertEqual(replay.status_code, 400, replay.text)

                logged_in = client.post(
                    "/api/auth/login",
                    json={"username": "email_flow_member", "password": "Email flow password 2040"},
                    headers={"Origin": "http://testserver"},
                )
                self.assertEqual(logged_in.status_code, 200, logged_in.text)
                status = client.get("/api/auth/status").json()
                self.assertTrue(status["user"]["email_verified"])
                self.assertEqual(status["user"]["email"], "Member@example.org")

                with patch.object(self.app_module, "MAX_EMAIL_CHANGES_PER_ACCOUNT", 1):
                    changed = client.put(
                        "/api/auth/email",
                        json={
                            "email": "new-address@example.net",
                            "current_password": "Email flow password 2040",
                        },
                        headers=self.write_headers(client),
                    )
                    throttled_change = client.put(
                        "/api/auth/email",
                        json={
                            "email": "second-address@example.net",
                            "current_password": "Email flow password 2040",
                        },
                        headers=self.write_headers(client),
                    )
                self.assertEqual(changed.status_code, 200, changed.text)
                self.assertEqual(throttled_change.status_code, 429, throttled_change.text)
                self.assertTrue(changed.json()["verification_email_sent"])
                self.assertEqual(len(delivered), 2)
                self.assertFalse(client.get("/api/auth/status").json()["user"]["email_verified"])

                verified_again = client.post(
                    "/api/auth/email/verify",
                    json={"token": delivered[-1]},
                    headers={"Origin": "http://testserver"},
                )
                self.assertEqual(verified_again.status_code, 200, verified_again.text)
                final_status = client.get("/api/auth/status").json()
                self.assertTrue(final_status["user"]["email_verified"])
                self.assertEqual(final_status["user"]["email"], "new-address@example.net")

    @staticmethod
    def one_pixel_png():
        def chunk(kind, payload):
            body = kind + payload
            return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\x10\x80\x40\xff"))
            + chunk(b"IEND", b"")
        )

    def test_record_integrity_checks_event_and_evidence_digests_in_viewer_scope(self):
        from fastapi.testclient import TestClient

        with patch.object(self.app_module, "password_hash", return_value=("ef" * 16, "01" * 32)), TestClient(
            self.app_module.app, client=("198.51.100.91", 49191)
        ) as creator, TestClient(self.app_module.app, client=("198.51.100.92", 49192)) as visitor:
            registered = creator.post(
                "/api/auth/register",
                json={"username": "integrity_creator", "password": "Integrity password 2040"},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            created = creator.post(
                "/api/creations",
                json={
                    "title": "A public record with an integrity trail",
                    "creator": "Integrity creator",
                    "domain": "Water",
                    "entity_kind": "Collective",
                    "summary": "A record used to validate event and evidence digest verification and privacy scopes.",
                    "tags": ["water", "integrity"],
                    "public": True,
                },
                headers=self.write_headers(creator),
            )
            self.assertEqual(created.status_code, 201, created.text)
            creation_id = created.json()["id"]

            def add_evidence(title, visibility):
                return creator.post(
                    f"/api/creations/{creation_id}/evidence",
                    json={
                        "evidence_type": "field_note",
                        "title": title,
                        "detail": "A detailed field note that is long enough for the evidence validation rules.",
                        "visibility": visibility,
                    },
                    headers=self.write_headers(creator),
                )

            public_evidence = add_evidence("Public evidence note", "public")
            private_evidence = add_evidence("Private evidence note", "private")
            self.assertEqual(public_evidence.status_code, 201, public_evidence.text)
            self.assertEqual(private_evidence.status_code, 201, private_evidence.text)

            owner_result = creator.get(f"/api/creations/{creation_id}/integrity")
            self.assertEqual(owner_result.status_code, 200, owner_result.text)
            self.assertEqual(owner_result.json()["status"], "consistent")
            self.assertEqual(len(owner_result.json()["events"]), 3)
            self.assertEqual(len(owner_result.json()["evidence"]), 2)
            self.assertTrue(all(item["matches"] for item in owner_result.json()["events"]))
            self.assertTrue(all(item["matches"] for item in owner_result.json()["evidence"]))

            public_result = visitor.get(f"/api/creations/{creation_id}/integrity")
            self.assertEqual(public_result.status_code, 200, public_result.text)
            self.assertEqual(public_result.json()["scope"], "public")
            self.assertEqual(public_result.json()["status"], "consistent")
            self.assertEqual(len(public_result.json()["events"]), 2)
            self.assertEqual(len(public_result.json()["evidence"]), 1)
            self.assertEqual(public_result.json()["evidence"][0]["title"], "Public evidence note")
            self.assertNotIn("Private evidence note", public_result.text)
            self.assertNotIn("actor_id", public_result.text)

            with self.app_module.db() as connection:
                connection.execute(
                    "UPDATE world_events SET payload_json=? WHERE event_hash=?",
                    ('{"tampered":true}', public_evidence.json()["event_hash"]),
                )
            tampered_result = visitor.get(f"/api/creations/{creation_id}/integrity")
            self.assertEqual(tampered_result.status_code, 200, tampered_result.text)
            self.assertEqual(tampered_result.json()["status"], "mismatch")
            self.assertTrue(any(not item["matches"] for item in tampered_result.json()["events"]))

            private_creation = creator.post(
                "/api/creations",
                json={
                    "title": "A private draft hidden from others",
                    "creator": "Integrity creator",
                    "domain": "Learning",
                    "entity_kind": "Person",
                    "summary": "The integrity endpoint must not disclose that this private record exists.",
                    "tags": [],
                    "public": False,
                },
                headers=self.write_headers(creator),
            )
            self.assertEqual(private_creation.status_code, 201, private_creation.text)
            hidden = visitor.get(f"/api/creations/{private_creation.json()['id']}/integrity")
            self.assertEqual(hidden.status_code, 404)

    def test_creation_media_upload_privacy_quota_and_deletion(self):
        from fastapi.testclient import TestClient
        from unittest.mock import patch

        creator = TestClient(self.app_module.app)
        viewer = TestClient(self.app_module.app)
        try:
            registered = creator.post(
                "/api/auth/register",
                json={"username": "media_creator", "password": "a strong media password 2040"},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            self.assertEqual(
                viewer.post(
                    "/api/auth/register",
                    json={"username": "media_viewer", "password": "a strong viewer password 2040"},
                    headers={"Origin": "http://testserver"},
                ).status_code,
                201,
            )

            def create_record(title, public):
                return creator.post(
                    "/api/creations",
                    json={
                        "title": title,
                        "creator": "Media Creator",
                        "location": "",
                        "domain": "Living systems",
                        "entity_kind": "Person",
                        "summary": "A creation record used to verify attached media storage and privacy rules.",
                        "tags": ["media"],
                        "public": public,
                    },
                    headers=self.write_headers(creator),
                )

            private = create_record("Private media record", False)
            self.assertEqual(private.status_code, 201, private.text)
            private_id = private.json()["id"]
            file_bytes = self.one_pixel_png()
            uploaded = creator.post(
                f"/api/creations/{private_id}/media",
                files={"file": ("../private.png", file_bytes, "image/png")},
                headers=self.write_headers(creator),
            )
            self.assertEqual(uploaded.status_code, 201, uploaded.text)
            metadata = uploaded.json()
            self.assertEqual(metadata["name"], "private.png")
            self.assertEqual(metadata["sha256"], hashlib.sha256(file_bytes).hexdigest())
            stored = self.app_module.MEDIA_DIR / (metadata["id"] + ".png")
            self.assertTrue(stored.is_file())
            self.assertFalse(stored.resolve().is_relative_to(self.app_module.DIST.resolve()))

            protected = creator.get(metadata["url"])
            self.assertEqual(protected.status_code, 200, protected.text)
            self.assertEqual(protected.content, file_bytes)
            self.assertEqual(protected.headers.get("x-content-type-options"), "nosniff")
            self.assertIn("sandbox", protected.headers.get("content-security-policy", ""))
            self.assertEqual(viewer.get(metadata["url"]).status_code, 404)
            self.assertEqual(viewer.get(f"/api/creations/{private_id}/media").status_code, 404)

            spoofed = creator.post(
                f"/api/creations/{private_id}/media",
                files={"file": ("page.png", b"<html>not an image</html>", "image/png")},
                headers=self.write_headers(creator),
            )
            self.assertEqual(spoofed.status_code, 415, spoofed.text)

            public = create_record("Public media record", True)
            self.assertEqual(public.status_code, 201, public.text)
            public_id = public.json()["id"]
            public_upload = creator.post(
                f"/api/creations/{public_id}/media",
                files={"file": ("evidence.png", file_bytes, "image/png")},
                headers=self.write_headers(creator),
            )
            self.assertEqual(public_upload.status_code, 201, public_upload.text)
            public_media = public_upload.json()
            self.assertEqual(viewer.get(public_media["url"]).content, file_bytes)
            public_stored = self.app_module.MEDIA_DIR / (public_media["id"] + ".png")

            with patch.object(self.app_module, "MAX_MEDIA_UPLOAD_BYTES", 8):
                too_large = creator.post(
                    f"/api/creations/{private_id}/media",
                    files={"file": ("large.png", file_bytes, "image/png")},
                    headers=self.write_headers(creator),
                )
            self.assertEqual(too_large.status_code, 413, too_large.text)

            exported = creator.get("/api/privacy/export")
            self.assertEqual(exported.status_code, 200)
            self.assertEqual(len(exported.json()["media"]), 2)
            self.assertEqual(exported.json()["media_storage"]["file_count"], 2)

            denied_delete = viewer.delete(
                f"/api/media/{metadata['id']}",
                headers=self.write_headers(viewer),
            )
            self.assertIn(denied_delete.status_code, (401, 404))
            removed = creator.delete(
                f"/api/media/{metadata['id']}",
                headers=self.write_headers(creator),
            )
            self.assertEqual(removed.status_code, 200, removed.text)
            self.assertFalse(stored.exists())
            with self.app_module.db() as connection:
                usage = connection.execute(
                    "SELECT used_bytes,file_count FROM media_storage_usage WHERE user_id=?",
                    (registered.json()["user"]["id"],),
                ).fetchone()
            self.assertEqual(usage["file_count"], 1)
            self.assertEqual(usage["used_bytes"], len(file_bytes))

            # A process crash can leave an in-flight quota reservation and
            # temporary file behind; startup reconciliation recovers both.
            with self.app_module.db() as connection:
                connection.execute(
                    "UPDATE media_storage_usage SET reserved_bytes=4096,reserved_files=1 WHERE user_id=?",
                    (registered.json()["user"]["id"],),
                )
            abandoned_upload = self.app_module.MEDIA_DIR / (".upload-" + "a" * 32 + ".part")
            abandoned_upload.write_bytes(b"partial")
            orphan_file = self.app_module.MEDIA_DIR / ("media-" + "f" * 32 + ".png")
            orphan_file.write_bytes(file_bytes)
            self.app_module.reconcile_media_storage()
            self.assertFalse(abandoned_upload.exists())
            self.assertFalse(orphan_file.exists())
            with self.app_module.db() as connection:
                recovered_usage = connection.execute(
                    "SELECT used_bytes,file_count,reserved_bytes,reserved_files "
                    "FROM media_storage_usage WHERE user_id=?",
                    (registered.json()["user"]["id"],),
                ).fetchone()
            self.assertEqual(recovered_usage["used_bytes"], len(file_bytes))
            self.assertEqual(recovered_usage["file_count"], 1)
            self.assertEqual(recovered_usage["reserved_bytes"], 0)
            self.assertEqual(recovered_usage["reserved_files"], 0)

            deleted = creator.request(
                "DELETE",
                "/api/auth/account",
                json={"current_password": "a strong media password 2040"},
                headers=self.write_headers(creator),
            )
            self.assertEqual(deleted.status_code, 200, deleted.text)
            self.assertFalse(public_stored.exists())
            with self.app_module.db() as connection:
                self.assertIsNone(
                    connection.execute(
                        "SELECT user_id FROM media_storage_usage WHERE user_id=?",
                        (registered.json()["user"]["id"],),
                    ).fetchone()
                )
        finally:
            viewer.close()
            creator.close()

    def test_chunked_api_body_limit_counts_streamed_bytes(self):
        messages = [
            {"type": "http.request", "body": b"a" * 600_000, "more_body": True},
            {"type": "http.request", "body": b"b" * 400_001, "more_body": False},
        ]
        sent = []

        async def receive():
            return messages.pop(0) if messages else {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)

        async def endpoint(scope, receive, send):
            while True:
                message = await receive()
                if message["type"] == "http.request" and not message.get("more_body"):
                    break
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "POST", "path": "/api/auth/login", "query_string": b"",
            "headers": [], "scheme": "http", "server": ("test", 80), "client": ("test", 1),
        }
        middleware = self.app_module.APIRequestSafetyMiddleware(endpoint, max_body_bytes=1_000_000)
        asyncio.run(middleware(scope, receive, send))
        response_start = next(message for message in sent if message["type"] == "http.response.start")
        response_headers = dict(response_start["headers"])
        self.assertEqual(response_start["status"], 413)
        self.assertEqual(response_headers[b"cache-control"], b"no-store")
        self.assertEqual(response_headers[b"x-frame-options"], b"DENY")

    def test_password_work_capacity_rejects_before_reserving_attempts(self):
        from fastapi.testclient import TestClient

        username = "capacity_rejection_target"
        account_hash = self.app_module.account_attempt_key(username)
        source_hash = hashlib.sha256(b"198.51.100.92").hexdigest()
        limited_slots = threading.BoundedSemaphore(1)
        self.assertTrue(limited_slots.acquire(blocking=False))
        try:
            with patch.object(self.app_module, "PASSWORD_WORK_SLOTS", limited_slots):
                with TestClient(self.app_module.app, client=("198.51.100.92", 48992)) as client:
                    response = client.post(
                        "/api/auth/login",
                        json={"username": username, "password": "incorrect"},
                        headers={"Origin": "http://testserver"},
                    )
        finally:
            limited_slots.release()

        self.assertEqual(response.status_code, 429, response.text)
        self.assertEqual(response.headers.get("retry-after"), "2")
        with self.app_module.db() as connection:
            for bucket in (account_hash, source_hash):
                attempts = connection.execute(
                    "SELECT COUNT(*) AS n FROM login_attempts WHERE ip_hash=?",
                    (bucket,),
                ).fetchone()["n"]
                self.assertEqual(attempts, 0)

    def test_login_failure_budget_follows_account_across_client_addresses(self):
        from fastapi.testclient import TestClient

        username = "rate_limit_target"
        self.insert_auth_test_user(username)

        with patch.object(self.app_module, "MAX_FAILED_LOGINS_PER_ACCOUNT", 2), patch.object(
            self.app_module, "password_matches", return_value=False
        ):
            for index, address in enumerate(("198.51.100.10", "198.51.100.11"), start=1):
                with TestClient(self.app_module.app, client=(address, 42000 + index)) as attacker:
                    response = attacker.post(
                        "/api/auth/login",
                        json={"username": username, "password": "wrong password"},
                        headers={"Origin": "http://testserver"},
                    )
                self.assertEqual(response.status_code, 401, response.text)

            with TestClient(self.app_module.app, client=("203.0.113.20", 43000)) as distributed_attacker:
                blocked = distributed_attacker.post(
                    "/api/auth/login",
                    json={"username": username, "password": "another wrong password"},
                    headers={"Origin": "http://testserver"},
                )
            self.assertEqual(blocked.status_code, 429, blocked.text)

        account_hash = self.app_module.account_attempt_key(username)
        with self.app_module.db() as connection:
            account_attempts = connection.execute(
                "SELECT COUNT(*) AS n FROM login_attempts WHERE ip_hash=? AND succeeded=0",
                (account_hash,),
            ).fetchone()["n"]
            self.assertEqual(account_attempts, 2)

    def test_login_attempt_is_reserved_before_password_verification(self):
        from fastapi.testclient import TestClient

        username = "reservation_precedes_hash"
        self.insert_auth_test_user(username)
        account_hash = self.app_module.account_attempt_key(username)
        observed_counts = []

        def inspect_reservation(_password, _salt, _digest):
            with self.app_module.db() as connection:
                count = connection.execute(
                    "SELECT COUNT(*) AS n FROM login_attempts "
                    "WHERE ip_hash=? AND succeeded=0",
                    (account_hash,),
                ).fetchone()["n"]
            observed_counts.append(count)
            return False

        with patch.object(self.app_module, "password_matches", side_effect=inspect_reservation):
            with TestClient(self.app_module.app, client=("198.51.100.40", 48000)) as client:
                response = client.post(
                    "/api/auth/login",
                    json={"username": username, "password": "wrong password"},
                    headers={"Origin": "http://testserver"},
                )

        self.assertEqual(response.status_code, 401, response.text)
        self.assertEqual(observed_counts, [1])

    def test_successful_login_clears_account_failure_bucket(self):
        from fastapi.testclient import TestClient

        username = "clear_failure_bucket"
        self.insert_auth_test_user(username)

        def check_password(candidate, _salt, _digest):
            return candidate == "expected strong password"

        with patch.object(self.app_module, "password_matches", side_effect=check_password):
            with TestClient(self.app_module.app, client=("198.51.100.25", 45000)) as failed_login:
                failed = failed_login.post(
                    "/api/auth/login",
                    json={"username": username, "password": "wrong password"},
                    headers={"Origin": "http://testserver"},
                )
            self.assertEqual(failed.status_code, 401)

            with TestClient(self.app_module.app, client=("203.0.113.25", 46000)) as successful_login:
                succeeded = successful_login.post(
                    "/api/auth/login",
                    json={"username": username, "password": "expected strong password"},
                    headers={"Origin": "http://testserver"},
                )
            self.assertEqual(succeeded.status_code, 200, succeeded.text)
        account_hash = self.app_module.account_attempt_key(username)
        with self.app_module.db() as connection:
            account_attempts = connection.execute(
                "SELECT COUNT(*) AS n FROM login_attempts WHERE ip_hash=? AND succeeded=0",
                (account_hash,),
            ).fetchone()["n"]
            self.assertEqual(account_attempts, 0)

    def test_registration_budget_counts_successful_signups(self):
        from fastapi.testclient import TestClient

        with patch.object(self.app_module, "MAX_REGISTRATIONS_PER_IP", 2), patch.object(
            self.app_module, "password_hash", return_value=("test-salt", "test-hash")
        ):
            with TestClient(self.app_module.app, client=("192.0.2.35", 47000)) as client:
                for index in (1, 2):
                    registered = client.post(
                        "/api/auth/register",
                        json={
                            "username": f"signup_bucket_{index}",
                            "password": "a strong account password 2030",
                        },
                        headers={"Origin": "http://testserver"},
                    )
                    self.assertEqual(registered.status_code, 201, registered.text)
                blocked = client.post(
                    "/api/auth/register",
                    json={
                        "username": "signup_bucket_3",
                        "password": "a strong account password 2030",
                    },
                    headers={"Origin": "http://testserver"},
                )
        self.assertEqual(blocked.status_code, 429, blocked.text)

    def test_registration_enforces_new_password_minimum_and_blocklist(self):
        from fastapi.testclient import TestClient

        with patch.object(self.app_module, "password_hash", return_value=("test-salt", "test-hash")), TestClient(
            self.app_module.app, client=("198.51.100.36", 47036)
        ) as client:
            short = client.post(
                "/api/auth/register",
                json={"username": "password_policy_short", "password": "short pass 203"},
                headers={"Origin": "http://testserver"},
            )
            common = client.post(
                "/api/auth/register",
                json={"username": "password_policy_common", "password": "passwordpassword1"},
                headers={"Origin": "http://testserver"},
            )
            contextual = client.post(
                "/api/auth/register",
                json={"username": "witnessworldtrion", "password": "Witness.World.Trion"},
                headers={"Origin": "http://testserver"},
            )
            accepted = client.post(
                "/api/auth/register",
                json={"username": "password_policy_valid", "password": "a memorable local passphrase 2040"},
                headers={"Origin": "http://testserver"},
            )

        self.assertEqual(short.status_code, 422, short.text)
        self.assertEqual(common.status_code, 422, common.text)
        self.assertIn("common-password", common.json()["detail"])
        self.assertEqual(contextual.status_code, 422, contextual.text)
        self.assertEqual(accepted.status_code, 201, accepted.text)

    def test_recovery_codes_are_one_time_and_revoke_old_sessions(self):
        from fastapi.testclient import TestClient

        username = "recovery_member"
        old_password = "a strong account password 2030"
        new_password = "a fresh recovery password 2040"
        with TestClient(self.app_module.app, client=("192.0.2.65", 48650)) as creator:
            registered = creator.post(
                "/api/auth/register",
                json={"username": username, "password": old_password},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            recovery_codes = registered.json().get("recovery_codes")
            self.assertEqual(len(recovery_codes), self.app_module.RECOVERY_CODE_COUNT)
            self.assertEqual(len(set(recovery_codes)), len(recovery_codes))

            with self.app_module.db() as connection:
                rows = connection.execute(
                    "SELECT code_salt,code_hash,used_at FROM account_recovery_codes "
                    "WHERE user_id=? ORDER BY created_at",
                    (registered.json()["user"]["id"],),
                ).fetchall()
            self.assertEqual(len(rows), self.app_module.RECOVERY_CODE_COUNT)
            self.assertTrue(all(row["used_at"] is None for row in rows))
            self.assertTrue(
                all(code.replace("-", "") not in row["code_hash"] for code in recovery_codes for row in rows)
            )

        chosen_code = recovery_codes[0]
        with TestClient(self.app_module.app, client=("198.51.100.65", 48651)) as recovery:
            recovered = recovery.post(
                "/api/auth/recover",
                json={
                    "username": username,
                    "recovery_code": chosen_code,
                    "new_password": new_password,
                },
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(recovered.status_code, 200, recovered.text)
            self.assertTrue(recovered.json()["password_recovered"])
            self.assertTrue(recovery.cookies.get("trion_session"))

            reused = recovery.post(
                "/api/auth/recover",
                json={
                    "username": username,
                    "recovery_code": chosen_code,
                    "new_password": "another recovery password 2050",
                },
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(reused.status_code, 401, reused.text)

        self.assertFalse(creator.get("/api/auth/status").json()["authenticated"])
        with TestClient(self.app_module.app, client=("203.0.113.65", 48652)) as old_login:
            old_result = old_login.post(
                "/api/auth/login",
                json={"username": username, "password": old_password},
                headers={"Origin": "http://testserver"},
            )
        self.assertEqual(old_result.status_code, 401, old_result.text)

        with TestClient(self.app_module.app, client=("203.0.113.66", 48653)) as new_login:
            new_result = new_login.post(
                "/api/auth/login",
                json={"username": username, "password": new_password},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(new_result.status_code, 200, new_result.text)
            rotated = new_login.post(
                "/api/auth/recovery-codes",
                json={"current_password": new_password},
                headers=self.write_headers(new_login),
            )
            self.assertEqual(rotated.status_code, 200, rotated.text)
            rotated_codes = rotated.json()["recovery_codes"]
            self.assertEqual(len(rotated_codes), self.app_module.RECOVERY_CODE_COUNT)
            self.assertFalse(set(rotated_codes) & set(recovery_codes))

        with TestClient(self.app_module.app, client=("203.0.113.67", 48654)) as invalidated_code:
            old_code_result = invalidated_code.post(
                "/api/auth/recover",
                json={
                    "username": username,
                    "recovery_code": recovery_codes[1],
                    "new_password": "another recovery password 2050",
                },
                headers={"Origin": "http://testserver"},
            )
        self.assertEqual(old_code_result.status_code, 401, old_code_result.text)

    def test_account_to_creation_witness_support_and_connection_lifecycle(self):
        for client, username in ((self.creator, "maker"), (self.supporter, "witness")):
            response = client.post(
                "/api/auth/register",
                json={"username": username, "password": "a strong local password 2030"},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(response.status_code, 201, response.text)
            self.assertTrue(client.cookies.get("trion_session"))

        health = self.creator.get("/api/health")
        self.assertEqual(health.status_code, 200, health.text)
        self.assertEqual(health.json()["database"], self.app_module.DATABASE_KIND)
        self.assertEqual(health.json()["rust_integrity_core"], "ready")
        self.assertEqual(health.json()["signal_processing_core"], "ready")
        self.assertEqual(self.creator.get("/api/auth/status").json()["database"], self.app_module.DATABASE_KIND)
        self.assertEqual(self.creator.get("/api/world/timeline").json()["database"], self.app_module.DATABASE_KIND)

        catalog = self.creator.get("/api/protocol/catalog").json()
        self.assertEqual(catalog["callable_operation_count"], len(catalog["calculators"]))
        self.assertEqual(catalog["formula_count_claimed_by_source"], 57)
        self.assertIn("observer_adjustment", catalog["calculators"])
        contracts = {item["name"]: item for item in catalog["operations"]}
        self.assertEqual(contracts["observer_adjustment"]["required_inputs"], ["score", "observer_effect"])
        observer = self.creator.post(
            "/api/protocol/calculate",
            json={"formula": "observer_adjustment", "inputs": {"score": .8, "observer_effect": .25}},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(observer.status_code, 200, observer.text)
        self.assertAlmostEqual(observer.json()["result"], .6)
        self.assertEqual(observer.json()["status"], "research_candidate")
        anomaly = self.creator.post(
            "/api/protocol/calculate",
            json={"formula": "trajectory_anomaly", "inputs": {"actual": [.9, .1], "expected": [.1, .9], "baseline_mean": .1, "baseline_stddev": .1}},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(anomaly.status_code, 200, anomaly.text)
        self.assertEqual(anomaly.json()["status"], "research_candidate")
        self.assertTrue(anomaly.json()["result"]["anomaly_candidate"])
        self.assertFalse(anomaly.json()["result"]["genesis_invalidated"])

        source_update = self.creator.post(
            "/api/protocol/calculate",
            json={"formula": "source_credibility_update", "inputs": {
                "prior": .8, "elapsed_days": 5, "verification_events": [1], "beta_update": .1,
            }},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(source_update.status_code, 200, source_update.text)
        self.assertAlmostEqual(source_update.json()["result"], .8 * (.99 ** 5) + .1)
        self.assertEqual(source_update.json()["status"], "research_candidate")

        effective_hhi = self.creator.post(
            "/api/protocol/calculate",
            json={"formula": "validator_diversity", "inputs": {
                "stake_shares": [.5, .5], "correlations_to_median": [0, 1],
            }},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(effective_hhi.status_code, 200, effective_hhi.text)
        self.assertEqual(effective_hhi.json()["result"]["hhi"], 10000)
        self.assertEqual(effective_hhi.json()["result"]["raw_stake_hhi"], 5000)

        low_credibility = self.creator.post(
            "/api/protocol/calculate",
            json={"formula": "source_weighted_agreement", "inputs": {
                "credibilities": [.8, .2], "agreements": [.8, 1],
            }},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(low_credibility.status_code, 200, low_credibility.text)
        self.assertAlmostEqual(low_credibility.json()["result"]["agreement"], .8)
        self.assertEqual(low_credibility.json()["result"]["excluded_until_reviewed_indices"], [1])

        profile = self.creator.get("/api/profile").json()
        self.assertEqual(profile["visibility"], "private")
        updated_profile = self.creator.put(
            "/api/profile",
            json={"display_name": "Maker", "location": "", "visibility": "private"},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(updated_profile.status_code, 200, updated_profile.text)

        private = self.creator.post(
            "/api/creations",
            json={
                "title": "A private field note",
                "creator": "Maker",
                "domain": "Community",
                "entity_kind": "Person",
                "summary": "An early draft for my work that is not ready to share publicly.",
                "tags": ["field notes"],
                "public": False,
            },
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(private.status_code, 201, private.text)
        self.assertIs(type(private.json()["is_sample"]), bool)
        self.assertFalse(private.json()["is_sample"])
        self.assertEqual(private.json()["visibility"], "private")
        self.assertEqual(private.json()["record_status"], "private_by_creator_choice")
        self.assertNotIn(private.json()["id"], {row["id"] for row in self.supporter.get("/api/creations").json()})
        self.assertIn(private.json()["id"], {row["id"] for row in self.creator.get("/api/creations").json()})

        evidence = self.creator.post(
            f"/api/creations/{private.json()['id']}/evidence",
            json={
                "evidence_type": "field_note",
                "title": "First observation",
                "detail": "This private evidence is visible only to the account that added it.",
                "visibility": "private",
            },
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(evidence.status_code, 201, evidence.text)
        self.assertEqual(self.supporter.get(f"/api/creations/{private.json()['id']}/evidence").status_code, 404)
        self.assertEqual(self.creator.get("/api/dashboard").json()["network"]["world_events"], 0)
        self.assertEqual(self.creator.get("/api/world/timeline").json()["buckets"], [])

        public_payload = {
            "title": "Community water filter trial",
            "creator": "Maker",
            "location": "",
            "domain": "Water",
            "entity_kind": "Collective",
            "summary": "We are comparing a locally assembled filter against clear household water safety requirements.",
            "tags": ["water", "open design"],
            "public": True,
        }
        public_work = self.creator.post("/api/creations", json=public_payload, headers=self.write_headers(self.creator))
        self.assertEqual(public_work.status_code, 201, public_work.text)
        self.assertIs(type(public_work.json()["is_sample"]), bool)
        self.assertFalse(public_work.json()["is_sample"])
        self.assertEqual(public_work.json()["visibility"], "public")
        self.assertEqual(public_work.json()["record_status"], "public_by_explicit_consent")
        public_profile = self.creator.put(
            "/api/profile",
            json={"display_name": "Maker", "location": "Lagos", "visibility": "public"},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(public_profile.status_code, 200, public_profile.text)
        profile_entity = next(item for item in self.creator.get("/api/entities").json() if item["record_type"] == "profile")
        self.assertIs(type(profile_entity["is_sample"]), bool)
        self.assertFalse(profile_entity["is_sample"])
        self.assertTrue(profile_entity["is_owner"])
        public_entity = next(
            item for item in self.creator.get("/api/entities").json()
            if item["record_type"] == "creation" and item["id"] == public_work.json()["id"]
        )
        self.assertIs(type(public_entity["is_sample"]), bool)

        supporter_work = self.supporter.post(
            "/api/creations",
            json={**public_payload, "title": "Repairable irrigation log", "creator": "Witness", "public": True},
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(supporter_work.status_code, 201, supporter_work.text)

        private_topic = self.supporter.post(
            "/api/creations",
            json={**public_payload, "title": "Private topic draft", "tags": ["quiet seed trial"], "public": False},
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(private_topic.status_code, 201, private_topic.text)
        public_topic = self.creator.post(
            "/api/creations",
            json={**public_payload, "title": "Public topic record", "tags": ["quiet seed trial"], "public": True},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(public_topic.status_code, 201, public_topic.text)

        witness = self.supporter.post(
            f"/api/creations/{public_work.json()['id']}/witness",
            json={},
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(witness.status_code, 201, witness.text)
        duplicate_witness = self.supporter.post(
            f"/api/creations/{public_work.json()['id']}/witness",
            json={},
            headers=self.write_headers(self.supporter),
        )
        self.assertTrue(duplicate_witness.json()["already_recorded"])
        self.assertEqual(witness.json()["creation"]["witnesses"], 1)

        idempotency_key = "product-flow-support-intent-001"
        support_payload = {"amount_cents": 1250, "currency": "USD", "idempotency_key": idempotency_key}
        support = self.supporter.post(
            f"/api/creations/{public_work.json()['id']}/support",
            json=support_payload,
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(support.status_code, 201, support.text)
        self.assertFalse(support.json()["payment_processed"])
        repeated_support = self.supporter.post(
            f"/api/creations/{public_work.json()['id']}/support",
            json=support_payload,
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(repeated_support.json()["id"], support.json()["id"])

        candidates = self.supporter.get("/api/connections").json()
        creator_candidate = next(item for item in candidates if item["name"] == "Maker")
        self.assertEqual(creator_candidate["role"], "Member profile")
        self.assertEqual(creator_candidate["resonance"], {"formula": "L0.3", "communicates": True})
        self.assertIn("water", {topic.casefold() for topic in creator_candidate["shared_topics"]})
        self.assertIn("Shared public topics:", creator_candidate["why"])
        self.assertEqual(creator_candidate["creation_title"], "Public topic record")
        self.assertNotIn("quiet seed trial", {topic.casefold() for topic in creator_candidate["shared_topics"]})
        self.assertNotIn("quiet seed trial", str(candidates))
        requested = self.supporter.post(
            "/api/connections",
            json={"partner_id": creator_candidate["id"]},
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(requested.status_code, 201, requested.text)
        self.assertEqual(requested.json()["status"], "pending")
        inbox = self.creator.get("/api/notifications").json()
        request_notice = next(item for item in inbox if item["event_type"] == "connection.requested")
        self.assertTrue(request_notice["actionable"])
        self.assertEqual(request_notice["payload"]["request_id"], requested.json()["id"])
        accepted = self.creator.post(
            f"/api/connections/requests/{requested.json()['id']}/respond",
            json={"decision": "accepted"},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["status"], "accepted")
        self.assertFalse(next(item for item in self.creator.get("/api/notifications").json() if item["id"] == request_notice["id"])["actionable"])
        self.assertIn("connection.accepted", {item["event_type"] for item in self.supporter.get("/api/notifications").json()})

        dashboard = self.supporter.get("/api/dashboard").json()
        self.assertEqual(dashboard["network"]["sample_records"], 6)
        self.assertGreater(dashboard["network"]["world_events"], 0)
        timeline = self.supporter.get("/api/world/timeline")
        self.assertEqual(timeline.status_code, 200)
        self.assertTrue(timeline.json()["buckets"])
        for bucket in timeline.json()["buckets"]:
            self.assertRegex(bucket["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(self.supporter.get("/api/commons").json()["payment_processing"], "not_configured")
        self.assertTrue(self.supporter.get("/api/privacy/export").json()["creations"])
        self.assertTrue(self.creator.get("/api/audit/verify").json()["valid"])

        deleted = self.supporter.request(
            "DELETE",
            "/api/auth/account",
            json={"current_password": "a strong local password 2030"},
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertFalse(self.supporter.get("/api/auth/status").json()["authenticated"])
        self.assertNotIn("connection.requested", {item["event_type"] for item in self.creator.get("/api/notifications").json()})

        page = self.creator.get("/")
        self.assertIn("/assets/app.js", page.text)
        self.assertIn("/assets/app.css", page.text)
        assets = self.creator.get("/assets/app.js")
        self.assertEqual(assets.status_code, 200)
        self.assertIn("WITNESS WORLD", assets.text)
        self.assertNotIn("Oracle Workbench", assets.text)
        self.assertEqual(assets.headers["X-Frame-Options"], "DENY")


if __name__ == "__main__":
    unittest.main()
