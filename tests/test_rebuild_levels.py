import importlib
import os
import tempfile
import unittest
from datetime import datetime, timezone


class RebuildLevelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-rebuild-")
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "rebuild.sqlite3")
        from fastapi.testclient import TestClient

        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        app_module = importlib.import_module("backend.main")
        importlib.reload(app_module)
        cls.app_module = app_module
        cls.database_module = database_module
        if os.path.abspath(database_module.DB_PATH) != os.path.abspath(os.environ["TRION_DB_PATH"]):
            raise RuntimeError("Rebuild tests must use their isolated temporary database.")
        cls.client = TestClient(app_module.app)
        cls.client.__enter__()
        cls.headers = cls.auth_setup()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp_dir.cleanup()

    @classmethod
    def origin_headers(cls):
        return {"Origin": "http://testserver"}

    @classmethod
    def auth_setup(cls):
        register = cls.client.post(
            "/api/auth/register",
            json={"username": "rebuildtest", "password": "A strong password 2041"},
            headers=cls.origin_headers(),
        )
        assert register.status_code == 201, register.text
        login = cls.client.post(
            "/api/auth/login",
            json={"username": "rebuildtest", "password": "A strong password 2041"},
            headers=cls.origin_headers(),
        )
        assert login.status_code == 200, login.text
        return {
            "Origin": "http://testserver",
            "X-CSRF-Token": cls.client.cookies.get("trion_csrf", ""),
        }

    def beo_id_for_user(self):
        with self.app_module.db() as connection:
            row = connection.execute(
                "SELECT beo_id FROM entities WHERE owner_id=(SELECT id FROM users WHERE username=?) AND is_profile=1 LIMIT 1",
                ("rebuildtest",),
            ).fetchone()
            self.assertIsNotNone(row)
            return row["beo_id"]

    def test_readings_routes_and_profile_surface(self):
        beo_id = self.beo_id_for_user()
        created = self.client.post(
            f"/api/beo/{beo_id}/readings",
            json={
                "kind": "liquidity",
                "inputs": {
                    "depth_entropy": 0.8,
                    "origin": 0.5,
                    "consistency": 0.9,
                    "stress_resilience": 0.8,
                },
                "note": "field observation",
            },
            headers=self.headers,
        )
        self.assertEqual(created.status_code, 201, created.text)
        body = created.json()
        self.assertEqual(body["kind"], "liquidity")
        self.assertTrue(body["digest_verified"])
        self.assertAlmostEqual(body["score"], 0.8 * 0.5 * 0.9 * 0.8, places=6)

        listed = self.client.get(f"/api/beo/{beo_id}/readings?kind=liquidity")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(len(listed.json()), 1)
        self.assertEqual(listed.json()[0]["availability"], "caller_supplied_unverified")

        profile = self.client.get(f"/api/beo/{beo_id}")
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertIn("liquidity", profile.json()["readings"])

        invalid = self.client.post(
            f"/api/beo/{beo_id}/readings",
            json={
                "kind": "liquidity",
                "inputs": {
                    "depth_entropy": 2.0,
                    "origin": 0.5,
                    "consistency": 0.9,
                    "stress_resilience": 0.8,
                },
            },
            headers=self.headers,
        )
        self.assertEqual(invalid.status_code, 422, invalid.text)

        foreign = self.client.post(
            f"/api/beo/beo_{'0' * 64}/readings",
            json={"kind": "rhythm", "inputs": {}},
            headers=self.headers,
        )
        self.assertEqual(foreign.status_code, 404, foreign.text)

    def test_action_profiles_carry_trajectory_and_conservation(self):
        beo_id = self.beo_id_for_user()
        for index in range(4):
            response = self.client.post(
                "/api/actions",
                json={
                    "beo_id": beo_id,
                    "action_type": "document",
                    "title": f"Documented iteration {index}",
                    "detail": "A local note about the documented iteration.",
                },
                headers=self.headers,
            )
            self.assertEqual(response.status_code, 201, response.text)
            record = response.json()
            self.assertIn("trajectory_anomaly", record)
            self.assertIn("conf_genesis_locked", record)
            self.assertIn("information_conservation", record)
            last_record = record
            conservation = record["information_conservation"]
            self.assertEqual(conservation["formula"], "L0.4")
            self.assertTrue(conservation["transformed_nonnegative"])
            self.assertAlmostEqual(
                conservation["balance_total"],
                conservation["previous_total"] + conservation["consumed"] - conservation["transformed"],
                places=5,
            )
        self.assertEqual(last_record["trajectory_anomaly"]["status"], "research_candidate")
        self.assertGreaterEqual(last_record["trajectory_anomaly"]["baseline_observations"], 3)
        self.assertIn("anomaly_candidate", last_record["trajectory_anomaly"])
        profile = self.client.get(f"/api/beo/{beo_id}")
        self.assertEqual(profile.status_code, 200, profile.text)
        grow = profile.json()["grow"]
        self.assertIn("trajectory_anomaly", grow)
        self.assertIn("information_conservation", grow)
        self.assertIsInstance(grow["conf_genesis_locked"], bool)
        self.assertIn("kl_divergence", grow["trajectory_anomaly"])

    def test_validator_registration_attestation_and_network(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        from backend import akashic_store, validators

        private_key = Ed25519PrivateKey.generate()
        public_hex = private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        ).hex()
        registered = self.client.post(
            "/api/validators",
            json={
                "display_name": "Local validator",
                "public_key_hex": public_hex,
                "stake": 100.0,
                "continent": "AF",
                "region": "West Africa",
                "jurisdiction": "NG",
            },
            headers=self.headers,
        )
        self.assertEqual(registered.status_code, 201, registered.text)
        validator_id = registered.json()["validator_id"]

        with self.app_module.db() as connection:
            checkpoint = akashic_store.create_checkpoint(connection, scope="global", window=10)
        root = checkpoint["root_hash"]
        signed_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        message = validators.attestation_message(validator_id, root, signed_at)
        signature = private_key.sign(message).hex()
        attested = self.client.post(
            "/api/validators/attest",
            json={
                "validator_id": validator_id,
                "checkpoint_root": root,
                "signature_hex": signature,
                "signed_at": signed_at,
            },
            headers=self.headers,
        )
        self.assertEqual(attested.status_code, 200, attested.text)
        self.assertTrue(attested.json()["accepted"])
        self.assertTrue(attested.json()["finality"]["quorum_met"])

        network = self.client.get("/api/validators")
        self.assertEqual(network.status_code, 200, network.text)
        self.assertEqual(network.json()["active_count"], 1)
        self.assertEqual(network.json()["continent_count"], 1)
        self.assertIn("hhi", network.json())

        finality = self.client.get(f"/api/validators/finality/{root}")
        self.assertEqual(finality.status_code, 200, finality.text)
        self.assertEqual(finality.json()["attestations"], 1)

        bad_signature = self.client.post(
            "/api/validators/attest",
            json={
                "validator_id": validator_id,
                "checkpoint_root": root,
                "signature_hex": "00" * 64,
                "signed_at": signed_at,
            },
            headers=self.headers,
        )
        self.assertEqual(bad_signature.status_code, 422, bad_signature.text)

        governance = self.client.get("/api/governance")
        self.assertEqual(governance.status_code, 200, governance.text)
        self.assertEqual(
            governance.json()["initialization"]["checks"]["continents_ge_4"]["value"], 1
        )


if __name__ == "__main__":
    unittest.main()
