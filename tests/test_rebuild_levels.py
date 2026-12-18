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

    def test_trajectory_lock_review_and_resumed_growth(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        from backend import action_economy, beo, protocol

        with self.app_module.db() as connection:
            owner_id = connection.execute(
                "SELECT id FROM users WHERE username=?", ("rebuildtest",)
            ).fetchone()["id"]
            entity = beo.create_entity(
                connection,
                display_name="Trajectory Review BEO",
                entity_kind="Person",
                owner_user_id=owner_id,
                visibility="public",
            )
            beo_id = entity["beo_id"]
            prototype = None
            prototype_matches = None
            for name, vector in action_economy.ARCHETYPE_VECTORS.items():
                features = dict(zip(action_economy.FEATURE_NAMES, vector))
                matches = action_economy.archetype_matches(features)
                if matches and matches[0]["archetype"] == name:
                    prototype = features
                    prototype_matches = matches
                    break
            self.assertIsNotNone(prototype, "No self-matching archetype prototype")
            seeded = []
            for index in range(3):
                seeded.append(
                    action_economy.record_action(
                        connection,
                        beo_id=beo_id,
                        action_type="build",
                        title=f"Baseline build note {index}",
                        detail="A stable baseline observation of the same build practice.",
                        actor_id=owner_id,
                        source="web",
                        features=prototype,
                    )
                )
        for record in seeded:
            self.assertFalse(record["conf_genesis_locked"])
            self.assertAlmostEqual(record["trajectory_anomaly"]["kl_divergence"], 0.0, places=6)

        locked = self.client.post(
            "/api/actions",
            json={
                "beo_id": beo_id,
                "action_type": "care",
                "title": "A sudden different care practice",
                "detail": "A much longer and different narrative with new context, evidence and unrelated detail " * 3,
            },
            headers=self.headers,
        )
        self.assertEqual(locked.status_code, 201, locked.text)
        locked_record = locked.json()
        self.assertTrue(locked_record["trajectory_anomaly"]["anomaly_candidate"])
        self.assertTrue(locked_record["conf_genesis_locked"])
        locked_conf = float(locked_record["conf_genesis"])

        profile = self.client.get(f"/api/beo/{beo_id}")
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertTrue(profile.json()["grow"]["conf_genesis_locked"])
        self.assertAlmostEqual(profile.json()["conf_genesis"], locked_conf, places=6)

        state = self.client.get(f"/api/beo/{beo_id}/trajectory-anomaly")
        self.assertEqual(state.status_code, 200, state.text)
        self.assertTrue(state.json()["conf_genesis_locked"])
        self.assertIsNotNone(state.json()["lock"])

        unauth = self.client.post(
            f"/api/beo/{beo_id}/trajectory-anomaly/review",
            json={"decision": "clear"},
            headers=self.origin_headers(),
        )
        self.assertIn(unauth.status_code, (401, 403), unauth.text)

        maintained = self.client.post(
            f"/api/beo/{beo_id}/trajectory-anomaly/review",
            json={"decision": "maintain", "note": "Still needs owner review."},
            headers=self.headers,
        )
        self.assertEqual(maintained.status_code, 200, maintained.text)
        self.assertFalse(maintained.json()["lock_cleared"])
        self.assertTrue(maintained.json()["conf_genesis_locked"])
        self.assertAlmostEqual(maintained.json()["conf_genesis"], locked_conf, places=6)

        cleared = self.client.post(
            f"/api/beo/{beo_id}/trajectory-anomaly/review",
            json={"decision": "clear", "note": "Owner reviewed the action history."},
            headers=self.headers,
        )
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertTrue(cleared.json()["lock_cleared"])
        self.assertFalse(cleared.json()["conf_genesis_locked"])
        self.assertGreater(cleared.json()["conf_genesis"], locked_conf)

        after_review = self.client.get(f"/api/beo/{beo_id}/trajectory-anomaly")
        self.assertEqual(after_review.status_code, 200, after_review.text)
        self.assertFalse(after_review.json()["conf_genesis_locked"])
        self.assertEqual(after_review.json()["reviews"][-1]["decision"], "clear")
        self.assertEqual(len(after_review.json()["reviews"]), 2)

        resumed = self.client.post(
            "/api/actions",
            json={
                "beo_id": beo_id,
                "action_type": "care",
                "title": "Another care practice update",
                "detail": "A much longer and different narrative with new context, evidence and unrelated detail " * 3,
            },
            headers=self.headers,
        )
        self.assertEqual(resumed.status_code, 201, resumed.text)
        resumed_record = resumed.json()
        self.assertFalse(resumed_record["conf_genesis_locked"])
        self.assertGreater(resumed_record["conf_genesis"], locked_conf)

        final_profile = self.client.get(f"/api/beo/{beo_id}")
        self.assertEqual(final_profile.status_code, 200, final_profile.text)
        final_grow = final_profile.json()["grow"]
        self.assertFalse(final_grow["conf_genesis_locked"])
        self.assertEqual(final_grow["trajectory_review"]["decision"], "clear")
        self.assertGreater(final_profile.json()["conf_genesis"], locked_conf)
        self.assertAlmostEqual(
            final_profile.json()["conf_genesis"],
            protocol.genesis_confidence(
                final_profile.json()["stats"]["depth"], action_economy.GENESIS_LAMBDA
            ),
            places=6,
        )

    def test_z_validator_incident_and_dispute_routes_local_admin(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        private_key = Ed25519PrivateKey.generate()
        public_hex = private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        ).hex()
        registered = self.client.post(
            "/api/validators",
            json={
                "display_name": "Incident test validator",
                "public_key_hex": public_hex,
                "stake": 250.0,
                "continent": "EU",
                "region": "Northern Europe",
                "jurisdiction": "SE",
            },
            headers=self.headers,
        )
        self.assertEqual(registered.status_code, 201, registered.text)
        validator_id = registered.json()["validator_id"]

        previous = os.environ.get("TRION_LOCAL_ADMIN_USERNAMES")
        try:
            os.environ.pop("TRION_LOCAL_ADMIN_USERNAMES", None)
            denied = self.client.post(
                "/api/validators/incidents",
                json={"validator_id": validator_id, "condition": "UPTIME_FAILURE", "uptime_shortfall_days": 10},
                headers=self.headers,
            )
            self.assertEqual(denied.status_code, 403, denied.text)

            os.environ["TRION_LOCAL_ADMIN_USERNAMES"] = "rebuildtest"
            status = self.client.get("/api/auth/status")
            self.assertEqual(status.status_code, 200, status.text)
            self.assertEqual(status.json()["user"]["role"], "admin")

            created = self.client.post(
                "/api/validators/incidents",
                json={
                    "validator_id": validator_id,
                    "condition": "UPTIME_FAILURE",
                    "uptime_shortfall_days": 10,
                    "evidence": {"local_note": "uptime log shortfall"},
                },
                headers=self.headers,
            )
            self.assertEqual(created.status_code, 201, created.text)
            incident = created.json()
            self.assertGreater(incident["amount"], 0)
            self.assertEqual(incident["status"], "pending_dispute")
            incident_id = incident["incident_id"]

            incidents = self.client.get("/api/validators/incidents")
            self.assertEqual(incidents.status_code, 200, incidents.text)
            self.assertEqual(incidents.json()[0]["evidence"]["local_note"], "uptime log shortfall")

            disputed = self.client.post(
                f"/api/validators/incidents/{incident_id}/dispute",
                json={"bond": 5.0, "reviewers": ["owner"]},
                headers=self.headers,
            )
            self.assertEqual(disputed.status_code, 201, disputed.text)
            dispute_id = disputed.json()["dispute_id"]

            disputes = self.client.get("/api/validators/disputes")
            self.assertEqual(disputes.status_code, 200, disputes.text)
            self.assertEqual(disputes.json()[0]["dispute_id"], dispute_id)

            os.environ.pop("TRION_LOCAL_ADMIN_USERNAMES", None)
            forbidden = self.client.post(
                f"/api/validators/disputes/{dispute_id}/resolve",
                json={"outcome": "upheld", "reviewers": ["local reviewer"]},
                headers=self.headers,
            )
            self.assertEqual(forbidden.status_code, 403, forbidden.text)

            os.environ["TRION_LOCAL_ADMIN_USERNAMES"] = "rebuildtest"
            resolved = self.client.post(
                f"/api/validators/disputes/{dispute_id}/resolve",
                json={"outcome": "upheld", "reviewers": ["local reviewer"]},
                headers=self.headers,
            )
            self.assertEqual(resolved.status_code, 200, resolved.text)
            self.assertEqual(resolved.json()["incident_status"], "reversed")
            self.assertTrue(resolved.json()["bond_returned"])

            final_incident = self.client.get("/api/validators/incidents")
            self.assertEqual(final_incident.json()[0]["status"], "reversed")
            final_disputes = self.client.get("/api/validators/disputes")
            self.assertEqual(final_disputes.json()[0]["status"], "upheld")
            self.assertEqual(final_disputes.json()[0]["reviewers"], ["local reviewer"])
        finally:
            if previous is None:
                os.environ.pop("TRION_LOCAL_ADMIN_USERNAMES", None)
            else:
                os.environ["TRION_LOCAL_ADMIN_USERNAMES"] = previous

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
