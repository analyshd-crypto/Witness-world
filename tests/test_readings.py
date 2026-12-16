import importlib
import os
import tempfile
import unittest


class ReadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-readings-")
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "readings.sqlite3")
        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        app_module = importlib.import_module("backend.main")
        importlib.reload(app_module)
        cls.app_module = app_module
        cls.database_module = database_module
        if os.path.abspath(database_module.DB_PATH) != os.path.abspath(os.environ["TRION_DB_PATH"]):
            raise RuntimeError("Reading tests must use their isolated temporary database.")
        from fastapi.testclient import TestClient

        cls.client = TestClient(app_module.app)
        cls.client.__enter__()
        with app_module.db() as connection:
            from backend import beo, readings

            entity = beo.create_entity(
                connection,
                display_name="Reading Entity",
                entity_kind="Ecosystem",
                visibility="public",
            )
            cls.beo_id = entity["beo_id"]
            cls.liquidity = readings.record_reading(
                connection,
                cls.beo_id,
                "liquidity",
                {
                    "depth_entropy": 0.8,
                    "origin": 0.5,
                    "consistency": 0.9,
                    "stress_resilience": 0.8,
                },
            )

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp_dir.cleanup()

    def test_l6_bc_persists_and_verifies(self):
        from backend import akashic_store, readings

        with self.app_module.db() as connection:
            record = readings.record_reading(
                connection,
                self.beo_id,
                "biological_capital",
                {
                    "net_primary_productivity": 0.9,
                    "biomass_density": 0.8,
                    "recovery_speed": 0.7,
                    "disturbance_magnitude": 0.5,
                    "endemic_species_count": 12,
                    "comparable_ecosystem_baseline": 5,
                    "keystone_connectivity": 0.75,
                },
            )
            self.assertEqual(record["kind"], "biological_capital")
            self.assertGreater(record["score"], 0.0)
            self.assertTrue(record["digest_verified"])
            self.assertEqual(record["availability"], "caller_supplied_unverified")
            self.assertIn("not an IUCN assessment", record["result"]["note"])
            chain = akashic_store.verify_chain(connection, max_entries=100)
            self.assertTrue(chain["valid"], chain)

    def test_remaining_l6_l9_kinds_and_latest(self):
        from backend import readings

        with self.app_module.db() as connection:
            energy = readings.record_reading(
                connection,
                self.beo_id,
                "energy",
                {"value_creation_ratio": 0.8, "activity_entropy": 0.6, "deployer_commitment": 0.5},
            )
            self.assertAlmostEqual(energy["score"], 0.24, places=6)

            sovereign = readings.record_reading(
                connection,
                self.beo_id,
                "sovereign",
                {
                    "metrics": {
                        "economic": 0.7,
                        "institutional": 0.8,
                        "social": 0.6,
                        "governance": 0.7,
                        "cross_capital": 0.5,
                    }
                },
            )
            self.assertFalse(sovereign["result"]["decision_use"])
            self.assertTrue(sovereign["result"]["appeal_required"])
            self.assertIsNotNone(sovereign["score"])

            species = readings.record_reading(
                connection,
                self.beo_id,
                "species",
                {
                    "viable_habitat_area": 120.0,
                    "minimum_viable_population_habitat_requirement": 100.0,
                    "prey_biomass_density": 50.0,
                    "species_metabolic_requirement": 40.0,
                    "current_reproduction_rate": 1.1,
                    "historical_baseline_reproduction_rate": 1.0,
                    "threats": {"habitat_loss": [0.4, 0.2]},
                },
            )
            self.assertGreater(species["score"], 0.0)
            self.assertIn("threat_pressure", species["result"])

            rhythm = readings.record_reading(
                connection,
                self.beo_id,
                "rhythm",
                {"timestamp": 1700000000},
            )
            self.assertIsNone(rhythm["score"])
            self.assertIn("circadian_phase", rhythm["result"]["biological_time"])

            listed = readings.list_readings(connection, self.beo_id, kind="liquidity")
            self.assertEqual(len(listed), 1)
            self.assertTrue(listed[0]["digest_verified"])
            latest = readings.latest_readings(connection, self.beo_id)
            self.assertTrue(
                {"liquidity", "energy", "sovereign", "species", "rhythm"} <= set(latest)
            )

    def test_invalid_requests_fail_closed(self):
        from backend import readings

        with self.app_module.db() as connection:
            with self.assertRaises(ValueError):
                readings.record_reading(connection, self.beo_id, "unknown_kind", {})
            with self.assertRaises(ValueError):
                readings.record_reading(
                    connection,
                    self.beo_id,
                    "liquidity",
                    {"depth_entropy": 2.0, "origin": 0.5, "consistency": 0.5, "stress_resilience": 0.5},
                )
            with self.assertRaises(ValueError):
                readings.record_reading(connection, "beo_" + "0" * 64, "rhythm", {})


if __name__ == "__main__":
    unittest.main()
