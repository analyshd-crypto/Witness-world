import importlib
import os
import sys
import tempfile
import unittest


class WitnessWorldEconomyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-economy-")
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "economy.sqlite3")
        from fastapi.testclient import TestClient

        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        app_module = importlib.import_module("backend.main")
        importlib.reload(app_module)
        cls.app_module = app_module
        cls.database_module = database_module
        if os.path.abspath(database_module.DB_PATH) != os.path.abspath(os.environ["TRION_DB_PATH"]):
            raise RuntimeError("Economy tests must use their isolated temporary database.")
        cls.client = TestClient(app_module.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp_dir.cleanup()

    def test_actions_feed_akashi_verify_security(self):
        from backend import action_economy, akashic_store, beo, living_security

        with self.app_module.db() as connection:
            entity = beo.create_entity(
                connection,
                display_name="Economy Entity",
                entity_kind="Person",
                visibility="public",
            )
            beo_id = entity["beo_id"]
            record = action_economy.record_action(
                connection,
                beo_id=beo_id,
                action_type="observe",
                title="Observed the pump",
                detail="A field note about observing the pump",
                source="web",
                is_public=True,
            )
            self.assertIn("signal_type", record)
            self.assertIn("coherence", record)
            self.assertIn("depth_delta", record)
            from backend import protocol

            self.assertTrue(
                protocol.verify_behavioral_hash(
                    record["behavioral_hash_event"], record["behavioral_hash"]
                )
            )
            self.assertEqual(len(record["behavioral_hash"]["sense"]), 64)
            self.assertEqual(len(record["behavioral_hash"]["antisense"]), 64)
            self.assertEqual(len(record["feature_vector"]), 9)
            self.assertTrue(record["archetype_matches"])
            similarities = [m["similarity"] for m in record["archetype_matches"]]
            self.assertEqual(similarities, sorted(similarities, reverse=True))
            self.assertGreaterEqual(record["conf_genesis"], 0.0)
            self.assertIn("physical_richness", record)
            self.assertIn("physical_adjusted", record)
            self.assertIn("signal_selected", record)
            self.assertLessEqual(record["physical_adjusted"], record["physical_richness"] + 1e-9)
            feed = action_economy.list_feed(connection, limit=10)
            self.assertEqual(len(feed), 1)
            self.assertEqual(feed[0]["action_type"], "observe")
            hashes = action_economy.behavioral_hashes_for(connection, beo_id)
            self.assertEqual(len(hashes), 1)
            self.assertTrue(hashes[0]["verified"])
            self.assertEqual(len(hashes[0]["sense"]), 64)
            verify = akashic_store.verify_chain(connection, max_entries=100)
            self.assertTrue(verify["valid"], verify)
            self.assertEqual(verify["total_entries"], 1)
            status = living_security.status(connection, beo_id)
            self.assertIsNotNone(status["generation"])

    def test_investment_split_and_summary(self):
        from backend import action_economy, beo, love_protocol

        with self.app_module.db() as connection:
            entity = beo.create_entity(
                connection,
                display_name="Invest Entity",
                entity_kind="Person",
                visibility="public",
            )
            beo_id = entity["beo_id"]
            action_economy.record_action(
                connection,
                beo_id=beo_id,
                action_type="observe",
                title="Observed the river",
                detail="A note about observing the river",
                source="web",
                is_public=True,
            )
            record = love_protocol.record_investment(
                connection,
                beo_id=beo_id,
                investor_id=None,
                amount_units=1000,
                idempotency_key="idem-economy-1",
            )
            split = record["split"]
            self.assertEqual(split["creator_units"], 850)
            self.assertEqual(split["commons_units"], 150)
            self.assertEqual(split["creator_funding_units"], 60)
            self.assertEqual(split["infrastructure_units"], 45)
            self.assertEqual(split["negative_space_units"], 30)
            self.assertEqual(split["falsifiability_units"], 15)
            summary = love_protocol.summary(connection)
            self.assertEqual(summary["totals"]["investments"], 1)

    def test_matching_eligibility_feed_filters_and_love_recipients(self):
        from backend import action_economy, beo, love_protocol

        with self.app_module.db() as connection:
            source = beo.create_entity(
                connection,
                display_name="Match Source",
                entity_kind="Person",
                visibility="public",
            )
            source_id = source["beo_id"]
            creation_id = "work-match-source"
            connection.execute(
                "INSERT INTO creations(id,beo_id,entity_id,title,creator,location,domain,"
                "entity_kind,summary,archetype,depth,coherence,evidence_count,witnesses,"
                "witnessed_cents,accent,glyph,created_at,tags_json,is_sample,visibility) "
                "VALUES(?,?,?,?,?,?,?,?,?,'Awaiting evidence',NULL,NULL,0,0,0,'mint','*',?, '[]',0,'public')",
                (
                    creation_id,
                    source_id,
                    source["id"],
                    "Match source work",
                    "Match Source",
                    "",
                    "Water",
                    "Person",
                    "A public work used to exercise the matching and eligibility policy.",
                    self.app_module.utc_now(),
                ),
            )
            action = action_economy.record_action(
                connection,
                beo_id=source_id,
                action_type="observe",
                title="Filterable water observation",
                detail="A field note used to verify feed filters and matching policy.",
                creation_id=creation_id,
                source="web",
                is_public=True,
            )
            connection.execute(
                "UPDATE beo_profiles SET depth=12,coherence=.8,love_score=.7,negative_space=.1,"
                "archetype='Builder',signal_type='TRION_SIGNAL' WHERE beo_id=?",
                (source_id,),
            )
            candidate = beo.create_entity(
                connection,
                display_name="Match Candidate",
                entity_kind="Collective",
                visibility="public",
            )
            candidate_id = candidate["beo_id"]
            action_economy.record_action(
                connection,
                beo_id=candidate_id,
                action_type="build",
                title="Candidate build",
                detail="A candidate BEO record for connection matching.",
                source="web",
                is_public=True,
            )
            connection.execute(
                "UPDATE beo_profiles SET depth=18,coherence=.85,love_score=.8,negative_space=.15,"
                "archetype='Weaver',signal_type='TRION_SIGNAL' WHERE beo_id=?",
                (candidate_id,),
            )
            ineligible = beo.create_entity(
                connection,
                display_name="Ineligible Teacher",
                entity_kind="Person",
                visibility="public",
            )
            ineligible_id = ineligible["beo_id"]
            action_economy.record_action(
                connection,
                beo_id=ineligible_id,
                action_type="teach",
                title="Teacher build",
                detail="A BEO record that fails the archetype policy gate.",
                source="web",
                is_public=True,
            )
            connection.execute(
                "UPDATE beo_profiles SET depth=18,coherence=.85,love_score=.8,negative_space=.15,"
                "archetype='Teacher',signal_type='TRION_SIGNAL' WHERE beo_id=?",
                (ineligible_id,),
            )

            source_eligibility = action_economy.funding_eligibility(connection, source_id)
            self.assertTrue(source_eligibility["eligible"], source_eligibility)
            self.assertEqual(source_eligibility["certification_label"], "LOCAL_POLICY_CANDIDATE")
            self.assertEqual(source_eligibility["certification_status"], "local_policy_only_not_identity_verified")
            self.assertEqual(source_eligibility["values"]["source_archetype"], "BUILDER")

            teacher_eligibility = action_economy.funding_eligibility(connection, ineligible_id)
            self.assertFalse(teacher_eligibility["eligible"])
            self.assertFalse(teacher_eligibility["checks"]["archetype_in_blueprint_set"])

            matches = action_economy.connection_matches(connection, source_id, limit=50)
            match_ids = {item["beo_id"] for item in matches}
            self.assertIn(candidate_id, match_ids)
            candidate_match = next(item for item in matches if item["beo_id"] == candidate_id)
            self.assertIn("partner_candidate", candidate_match["suggested_roles"])
            self.assertTrue(candidate_match["candidate_funding_eligibility"])
            self.assertTrue(candidate_match["local_candidate_only"])

            policy = action_economy.automatic_policy(connection, source_id)
            self.assertEqual([item["action"] for item in policy["proposals"]], ["auto_connect", "auto_certify", "auto_fund"])
            self.assertFalse(policy["execution_enabled"])
            self.assertEqual(policy["proposals"][1]["claim"], "not_identity_verified")

            feed = action_economy.list_feed(
                connection,
                limit=100,
                archetype=action["archetype"],
                min_depth=10,
                min_coherence=.7,
                domain="Water",
                entity_kind="Person",
            )
            self.assertIn("Filterable water observation", [item["title"] for item in feed])
            self.assertEqual(feed[0]["domain"], "Water")
            self.assertGreaterEqual(feed[0]["profile_depth"], 10)
            empty = action_economy.list_feed(connection, limit=10, min_depth=10000)
            self.assertEqual(empty, [])

            directory = action_economy.directory(
                connection,
                limit=100,
                entity_kind="Person",
                archetype="Builder",
                min_depth=10,
                min_coherence=.7,
            )
            directory_ids = {item["beo_id"] for item in directory}
            self.assertIn(source_id, directory_ids)
            source_entry = next(item for item in directory if item["beo_id"] == source_id)
            self.assertTrue(source_entry["funding_eligibility"]["eligible"])

            recipients = love_protocol._eligible_recipients(connection, source_id, limit=10)
            recipient_ids = {item["beo_id"] for item in recipients}
            self.assertIn(candidate_id, recipient_ids)
            self.assertNotIn(ineligible_id, recipient_ids)

    def test_love_idempotency_replay_and_ten_thousand_split(self):
        from backend import beo, love_protocol

        with self.app_module.db() as connection:
            entity = beo.create_entity(
                connection,
                display_name="Idempotency Entity",
                entity_kind="Person",
                visibility="public",
            )
            first = love_protocol.record_investment(
                connection,
                beo_id=entity["beo_id"],
                investor_id="investor-idem-1",
                amount_units=1_000_000,
                idempotency_key="idem-ten-thousand-1",
            )
            self.assertEqual(first["split"]["creator_units"], 850_000)
            self.assertEqual(first["split"]["commons_units"], 150_000)
            self.assertEqual(first["split"]["creator_funding_units"], 60_000)
            self.assertEqual(first["split"]["infrastructure_units"], 45_000)
            self.assertEqual(first["split"]["negative_space_units"], 30_000)
            self.assertEqual(first["split"]["falsifiability_units"], 15_000)
            replay = love_protocol.record_investment(
                connection,
                beo_id=entity["beo_id"],
                investor_id="investor-idem-1",
                amount_units=1_000_000,
                idempotency_key="idem-ten-thousand-1",
            )
            self.assertEqual(replay["id"], first["id"])
            self.assertTrue(replay["idempotent_replay"])
            investments = love_protocol.investments_for(connection, entity["beo_id"])
            self.assertEqual(len(investments), 1)
            self.assertFalse(first["settlement"])

    def test_pan_species_grow_feed_counts_matching_filters_and_love_weight(self):
        from backend import action_economy, beo, love_protocol

        with self.app_module.db() as connection:
            plant = beo.create_entity(
                connection,
                display_name="Audit Oak",
                entity_kind="Plant",
                visibility="public",
            )
            action_economy.record_action(
                connection,
                beo_id=plant["beo_id"],
                action_type="restore",
                title="Recorded oak growth",
                detail="A repeated local observation of the oak canopy and roots.",
                source="web",
                is_public=True,
            )
            animal = beo.create_entity(
                connection,
                display_name="Audit Heron",
                entity_kind="Animal",
                visibility="public",
            )
            action_economy.record_action(
                connection,
                beo_id=animal["beo_id"],
                action_type="observe",
                title="Recorded heron behaviour",
                detail="A repeated local observation of the heron wetland pattern.",
                source="web",
                is_public=True,
            )

            plant_feed = action_economy.list_feed(connection, limit=100, entity_kind="Plant")
            self.assertIn("Recorded oak growth", [item["title"] for item in plant_feed])
            plant_item = next(item for item in plant_feed if item["title"] == "Recorded oak growth")
            self.assertIn("investor_count", plant_item)
            self.assertIn("local_funding_candidate", plant_item)
            self.assertIn("funding_eligibility", plant_item)

            animal_directory = action_economy.directory(connection, limit=100, entity_kind="Animal")
            self.assertIn(animal["beo_id"], {item["beo_id"] for item in animal_directory})

            plant_profile = action_economy.profile_summary(connection, plant["beo_id"])
            self.assertIn("entropy", plant_profile["grow"])
            self.assertIn("negative_space", plant_profile["grow"])
            self.assertIn("brt_phase", plant_profile["grow"])
            self.assertIn("genomic_signature", plant_profile["grow"])
            self.assertIn("novelty", plant_profile["latest_action"]["features"])

            source = beo.create_entity(
                connection,
                display_name="Capability Source",
                entity_kind="Person",
                visibility="public",
            )
            source_id = source["beo_id"]
            action_economy.record_action(
                connection,
                beo_id=source_id,
                action_type="observe",
                title="Capability source observation",
                detail="A source record for capability matching filters.",
                source="web",
                is_public=True,
            )
            candidate = beo.create_entity(
                connection,
                display_name="Capability Candidate",
                entity_kind="Collective",
                visibility="public",
            )
            candidate_id = candidate["beo_id"]
            connection.execute(
                "INSERT INTO creations(id,beo_id,entity_id,title,creator,location,domain,"
                "entity_kind,summary,archetype,depth,coherence,evidence_count,witnesses,"
                "witnessed_cents,accent,glyph,created_at,tags_json,is_sample,visibility) "
                "VALUES(?,?,?,?,?,?,?,?,?,'Awaiting evidence',NULL,NULL,0,3,0,'mint','*',?, '[]',0,'public')",
                (
                    "work-capability-candidate",
                    candidate_id,
                    candidate["id"],
                    "Capability candidate water work",
                    "Capability Candidate",
                    "",
                    "Water",
                    "Collective",
                    "A public water work used to exercise capability matching filters.",
                    self.app_module.utc_now(),
                ),
            )
            action_economy.record_action(
                connection,
                beo_id=candidate_id,
                action_type="build",
                title="Capability candidate build",
                detail="A candidate record for domain and archetype matching.",
                creation_id="work-capability-candidate",
                source="web",
                is_public=True,
            )
            connection.execute(
                "UPDATE beo_profiles SET depth=18,coherence=.85,love_score=.9,negative_space=.15,"
                "archetype='Weaver',signal_type='TRION_SIGNAL' WHERE beo_id=?",
                (candidate_id,),
            )
            other = beo.create_entity(
                connection,
                display_name="Capability Other",
                entity_kind="Person",
                visibility="public",
            )
            other_id = other["beo_id"]
            action_economy.record_action(
                connection,
                beo_id=other_id,
                action_type="observe",
                title="Capability other observation",
                detail="A less loved candidate record for Love-weighted allocation ordering.",
                source="web",
                is_public=True,
            )
            connection.execute(
                "UPDATE beo_profiles SET depth=18,coherence=.85,love_score=.6,negative_space=.15,"
                "archetype='Explorer',signal_type='TRION_SIGNAL' WHERE beo_id=?",
                (other_id,),
            )

            all_matches = action_economy.connection_matches(connection, source_id, limit=50)
            all_match_ids = {item["beo_id"] for item in all_matches}
            self.assertIn(candidate_id, all_match_ids)
            self.assertIn(other_id, all_match_ids)
            candidate_match = next(item for item in all_matches if item["beo_id"] == candidate_id)
            self.assertEqual(
                set(candidate_match["components"]),
                {"domain_overlap", "archetype_complementarity", "min_coherence", "resonance", "geography_practicality"},
            )
            self.assertIn("water", candidate_match["domains"])
            self.assertIn("entropy", candidate_match)
            self.assertIn("novelty", candidate_match)
            self.assertIn("diversity", candidate_match)

            weaver_matches = action_economy.connection_matches(connection, source_id, archetype="Weaver", limit=50)
            weaver_ids = {item["beo_id"] for item in weaver_matches}
            self.assertIn(candidate_id, weaver_ids)
            self.assertNotIn(other_id, weaver_ids)

            water_matches = action_economy.connection_matches(connection, source_id, domain="Water", limit=50)
            water_ids = {item["beo_id"] for item in water_matches}
            self.assertIn(candidate_id, water_ids)
            self.assertNotIn(other_id, water_ids)

            with self.assertRaises(ValueError):
                action_economy.connection_matches(connection, source_id, archetype="NotAnArchetype")

            recipients = love_protocol._eligible_recipients(connection, source_id, limit=10)
            ordered = [item["beo_id"] for item in recipients if item["beo_id"] in {candidate_id, other_id}]
            self.assertEqual(ordered, [candidate_id, other_id])

            love_protocol.record_investment(
                connection,
                beo_id=candidate_id,
                investor_id="investor-capability",
                amount_units=1000,
                idempotency_key="idem-capability-1",
            )
            candidate_feed = action_economy.list_feed(connection, limit=100, entity_kind="Collective")
            candidate_item = next(item for item in candidate_feed if item["title"] == "Capability candidate build")
            self.assertGreaterEqual(candidate_item["investment_count"], 1)
            self.assertGreaterEqual(candidate_item["investor_count"], 1)
            self.assertGreaterEqual(candidate_item["investment_units"], 1000)
            self.assertEqual(candidate_item["creation_witnesses"], 3)
            self.assertTrue(candidate_item["local_funding_candidate"])

    def test_ussd_creates_beo(self):
        from backend import ussd

        phone = "+254700000001"
        session_id = "ussd-smoke-1"
        with self.app_module.db() as connection:
            result = ussd.handle(connection, phone=phone, text="", session_id=session_id)
            self.assertIn("Create a BEO", result["response"])
            result = ussd.handle(connection, phone=phone, text="1", session_id=session_id)
            self.assertEqual(result["state"], "create_name")
            result = ussd.handle(connection, phone=phone, text="USSD Test", session_id=session_id)
            self.assertEqual(result["state"], "create_kind")
            result = ussd.handle(connection, phone=phone, text="1", session_id=session_id)
            self.assertIn("Choose a 4-8 digit PIN", result["response"])
            result = ussd.handle(connection, phone=phone, text="1234", session_id=session_id)
            self.assertIn("same PIN", result["response"])
            result = ussd.handle(connection, phone=phone, text="1234", session_id=session_id)
            self.assertTrue(result["end"])
            self.assertIn("BEO created", result["response"])
            account = ussd.account_for_phone(connection, phone)
            self.assertIsNotNone(account)
            self.assertEqual(account["entity_kind"], "Person")


if __name__ == "__main__":
    unittest.main()
