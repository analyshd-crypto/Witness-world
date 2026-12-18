import importlib
import os
import tempfile
import unittest


class LevelsPass2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-levels2-")
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "levels2.sqlite3")
        from fastapi.testclient import TestClient

        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        app_module = importlib.import_module("backend.main")
        importlib.reload(app_module)
        cls.app_module = app_module
        cls.database_module = database_module
        if os.path.abspath(database_module.DB_PATH) != os.path.abspath(os.environ["TRION_DB_PATH"]):
            raise RuntimeError("Tests must use their isolated temporary database.")
        cls.client = TestClient(app_module.app)
        cls.client.__enter__()
        cls.headers = cls.auth_setup()
        with app_module.db() as connection:
            row = connection.execute(
                "SELECT beo_id FROM entities WHERE owner_id=(SELECT id FROM users WHERE username=?) AND is_profile=1 LIMIT 1",
                ("levels2test",),
            ).fetchone()
            cls.user_id = connection.execute(
                "SELECT id FROM users WHERE username=?", ("levels2test",)
            ).fetchone()["id"]
            cls.beo_id = row["beo_id"]

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp_dir.cleanup()

    @staticmethod
    def origin_headers():
        return {"Origin": "http://testserver"}

    @classmethod
    def auth_setup(cls):
        register = cls.client.post(
            "/api/auth/register",
            json={"username": "levels2test", "password": "A strong password 2050"},
            headers=cls.origin_headers(),
        )
        assert register.status_code == 201, register.text
        login = cls.client.post(
            "/api/auth/login",
            json={"username": "levels2test", "password": "A strong password 2050"},
            headers=cls.origin_headers(),
        )
        assert login.status_code == 200, login.text
        return {
            "Origin": "http://testserver",
            "X-CSRF-Token": cls.client.cookies.get("trion_csrf", ""),
        }

    def test_a_entity_resolution_clustering(self):
        records = [
            {
                "address": "0xaaa0000000000000000000000000000000000001",
                "chain": "ethereum",
                "funded_by": "0xfunder",
                "controls": ["0xcontract1"],
                "activity_signature": [1, 2, 3, 4, 5, 4, 3, 2],
                "behavior_vector": [0.9, 0.8, 0.7, 0.6],
            },
            {
                "address": "0xaaa0000000000000000000000000000000000002",
                "chain": "ethereum",
                "funded_by": "0xfunder",
                "controls": ["0xcontract1"],
                "activity_signature": [1, 2, 3, 4, 5, 4, 3, 2],
                "behavior_vector": [0.9, 0.8, 0.7, 0.6],
            },
            {
                "address": "0xaaa0000000000000000000000000000000000003",
                "chain": "ethereum",
                "controls": ["0xother"],
                "activity_signature": [5, 1, 4, 2, 3, 0, 2, 5],
                "behavior_vector": [0.1, 0.2, 0.3, 0.4],
            },
        ]
        response = self.client.post(
            "/api/entity-resolution/cluster",
            json={"addresses": records},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["candidate_only"])
        self.assertFalse(body["identity_verified"])
        self.assertEqual(body["edge_count"], 1)
        self.assertEqual(len(body["clusters"]), 1)
        self.assertEqual(body["clusters"][0]["size"], 2)
        self.assertIn(records[0]["address"], body["clusters"][0]["addresses"])
        self.assertIn(records[2]["address"], body["unclustered"])
        self.assertGreater(body["clusters"][0]["confidence"], 0.75)

        invalid = self.client.post(
            "/api/entity-resolution/cluster",
            json={"addresses": records[:1]},
            headers=self.headers,
        )
        self.assertEqual(invalid.status_code, 422, invalid.text)

    def test_b_fitness_inputs_and_validation_gate(self):
        responses = [
            self.client.post(
                "/api/actions",
                json={
                    "beo_id": self.beo_id,
                    "action_type": "build",
                    "title": f"Fitness build record {index}",
                    "detail": "A detailed record of a local build practice with evidence notes.",
                },
                headers=self.headers,
            )
            for index in range(2)
        ]
        for response in responses:
            self.assertEqual(response.status_code, 201, response.text)

        before = self.client.get(f"/api/beo/{self.beo_id}/fitness")
        self.assertEqual(before.status_code, 200, before.text)
        self.assertIsNone(before.json()["fitness"])
        self.assertEqual(before.json()["status"], "unavailable_insufficient_validated_inputs")

        outcomes = [
            (0.8, 0.75), (0.6, 0.68), (0.7, 0.66),
            (0.9, 0.88), (0.5, 0.58), (0.8, 0.79),
        ]
        for predicted, realized in outcomes:
            recorded = self.client.post(
                f"/api/beo/{self.beo_id}/fitness/outcomes",
                json={"predicted": predicted, "realized": realized, "note": "local outcome"},
                headers=self.headers,
            )
            self.assertEqual(recorded.status_code, 201, recorded.text)

        after = self.client.get(f"/api/beo/{self.beo_id}/fitness")
        self.assertEqual(after.status_code, 200, after.text)
        body = after.json()
        self.assertEqual(body["status"], "computed_local_research_candidate")
        self.assertIsNotNone(body["fitness"])
        self.assertGreater(body["fitness"], 0.0)
        for key in ("predictive_accuracy", "information_consumption_efficiency", "adaptation_speed", "love"):
            self.assertIsNotNone(body["inputs"][key]["value"])
        self.assertEqual(body["inputs"]["predictive_accuracy"]["observations"], 6)
        self.assertEqual(body["availability"], "caller_supplied_outcomes_and_local_action_ledger")

        invalid_outcome = self.client.post(
            f"/api/beo/{self.beo_id}/fitness/outcomes",
            json={"predicted": 1.5, "realized": 0.5},
            headers=self.headers,
        )
        self.assertEqual(invalid_outcome.status_code, 422, invalid_outcome.text)

    def test_c_anima_documents_sources_and_distribution(self):
        text = "The river restoration group published a field report with numbers 12 and 48."
        documents = [
            {"source": "local-notes", "title": "Field report", "text": text, "language": "en"},
            {"source": "partner-notes", "title": "Mirror report", "text": text, "language": "en"},
        ]
        ingested = self.client.post(
            f"/api/beo/{self.beo_id}/anima/documents",
            json={"documents": documents},
            headers=self.headers,
        )
        self.assertEqual(ingested.status_code, 201, ingested.text)
        first = ingested.json()["documents"][0]
        self.assertEqual(first["profile"]["token_count"], len(text.split()))
        self.assertNotIn("text", first)
        self.assertEqual(first["crawler"], "caller_supplied_documents_no_network_fetch")

        event = self.client.post(
            f"/api/beo/{self.beo_id}/anima/source-events",
            json={"source": "local-notes", "event": "verified", "note": "local check"},
            headers=self.headers,
        )
        self.assertEqual(event.status_code, 201, event.text)

        evaluated = self.client.get(f"/api/beo/{self.beo_id}/anima")
        self.assertEqual(evaluated.status_code, 200, evaluated.text)
        body = evaluated.json()
        self.assertEqual(body["document_count"], 2)
        self.assertEqual(body["trained_model"], "unavailable_no_trained_model_or_labeled_corpus")
        self.assertEqual(body["nlp_method"], "deterministic_lexicon_and_token_set_analysis_not_trained_model")
        self.assertIsNotNone(body["pattern_coherence_ratio"])
        self.assertIsNotNone(body["cross_source_agreement"])
        self.assertIsNone(body["anima"]["score"])
        self.assertTrue(body["anima"]["disabled"])
        self.assertIsNone(body["probability_distribution"])
        source = {item["source"]: item for item in body["sources"]}
        self.assertGreater(source["local-notes"]["credibility"], source["partner-notes"]["credibility"])

    def test_d_readings_local_calibration_and_sources(self):
        sources = self.client.get("/api/readings/sources")
        self.assertEqual(sources.status_code, 200, sources.text)
        self.assertFalse(sources.json()["external_sources_connected"])
        self.assertTrue(all(not item["status"] == "configured" for item in sources.json()["sources"]))

        passed = self.client.post(
            f"/api/beo/{self.beo_id}/readings",
            json={
                "kind": "liquidity",
                "inputs": {
                    "depth_entropy": 0.8,
                    "origin": 0.5,
                    "consistency": 0.9,
                    "stress_resilience": 0.8,
                },
                "calibration": {
                    "reference_pairs": [
                        {"measured": 0.80, "reference": 0.78},
                        {"measured": 0.90, "reference": 0.92},
                        {"measured": 0.70, "reference": 0.71},
                    ],
                    "tolerance": 0.1,
                },
            },
            headers=self.headers,
        )
        self.assertEqual(passed.status_code, 201, passed.text)
        body = passed.json()
        self.assertEqual(body["calibration"]["status"], "local_calibration_check_passed")
        self.assertFalse(body["calibration"]["external_source_verified"])
        self.assertEqual(body["availability"], "caller_supplied_local_calibration_check_passed")

        failed = self.client.post(
            f"/api/beo/{self.beo_id}/readings",
            json={
                "kind": "liquidity",
                "inputs": {
                    "depth_entropy": 0.8,
                    "origin": 0.5,
                    "consistency": 0.9,
                    "stress_resilience": 0.8,
                },
                "calibration": {
                    "reference_pairs": [
                        {"measured": 0.20, "reference": 0.90},
                        {"measured": 0.30, "reference": 0.90},
                        {"measured": 0.25, "reference": 0.90},
                    ],
                    "tolerance": 0.1,
                },
            },
            headers=self.headers,
        )
        self.assertEqual(failed.status_code, 201, failed.text)
        self.assertFalse(failed.json()["calibration"]["passed"])
        self.assertEqual(failed.json()["availability"], "caller_supplied_local_calibration_check_failed")

    def test_e_validator_consensus_round_local(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from backend import akashic_store

        validator_ids = []
        for index in range(3):
            private_key = Ed25519PrivateKey.generate()
            public_hex = private_key.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw
            ).hex()
            registered = self.client.post(
                "/api/validators",
                json={
                    "display_name": f"Consensus validator {index}",
                    "public_key_hex": public_hex,
                    "stake": 100.0 + index * 10,
                    "continent": ["AF", "EU", "AS"][index],
                    "region": f"Region {index}",
                    "jurisdiction": f"J{index}",
                },
                headers=self.headers,
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            validator_ids.append(registered.json()["validator_id"])
        with self.app_module.db() as connection:
            checkpoint = akashic_store.create_checkpoint(connection, scope="global", window=10)
        root = checkpoint["root_hash"]
        response = self.client.post(
            "/api/validators/consensus",
            json={
                "checkpoint_root": root,
                "reference_value": 0.55,
                "delta_base": 0.05,
                "volatility": 0.2,
                "observations": [
                    {"validator_id": validator_ids[0], "prediction": 0.55, "correlation_to_median": 0.1},
                    {"validator_id": validator_ids[1], "prediction": 0.56, "correlation_to_median": 0.2},
                    {"validator_id": validator_ids[2], "prediction": 0.20, "correlation_to_median": 0.9},
                ],
            },
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body["bft_live"])
        self.assertFalse(body["safety_proof"])
        self.assertGreater(body["result"]["consensus_score"], 0.5)
        self.assertGreater(body["result"]["dynamic_window"], 0.05)
        self.assertIn("akashic_sequence", body)
        self.assertEqual(body["basis"], "local_in_process_diversity_weighted_formula_no_network_transport")

    def test_z_local_registry_scale_101_validators(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from backend import validators

        with self.app_module.db() as connection:
            for index in range(101):
                private_key = Ed25519PrivateKey.generate()
                public_hex = private_key.public_key().public_bytes(
                    serialization.Encoding.Raw, serialization.PublicFormat.Raw
                ).hex()
                validators.register_validator(
                    connection,
                    owner_user_id=self.user_id,
                    display_name=f"Scale validator {index}",
                    public_key_hex=public_hex,
                    stake=10.0,
                    continent=["AF", "EU", "AS", "NA", "SA"][index % 5],
                    region=f"Region {index % 20}",
                    jurisdiction=f"J{index % 40}",
                )
            status = validators.network_status(connection)
        self.assertGreaterEqual(status["active_count"], 101)
        self.assertGreaterEqual(status["continent_count"], 5)
        self.assertEqual(status["hhi_basis"], "stake_only_proxy_correlations_unavailable")
        self.assertIsNotNone(status["hhi"])


if __name__ == "__main__":
    unittest.main()
