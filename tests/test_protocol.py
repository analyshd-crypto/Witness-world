import unittest

from backend import protocol
from backend.security import password_hash, password_matches, token_digest, validate_new_password


class ProtocolTests(unittest.TestCase):
    def test_behavioral_hash_is_reproducible_and_recomputable(self):
        event = {"entity_id": "e-1", "event_type": "TRANSFER", "magnitude_normalized": .5, "context": {"a": 1}, "timestamp": 10, "chain_id": "demo", "block_hash": "b"}
        first = protocol.behavioral_hash(event)
        self.assertEqual(first, protocol.behavioral_hash(event))
        self.assertTrue(protocol.verify_behavioral_hash(event, first))
        self.assertFalse(protocol.verify_behavioral_hash({**event, "timestamp": 11}, first))

    def test_normalized_magnitude_is_bounded(self):
        self.assertEqual(protocol.normalized_magnitude(1000, 100), 1.0)
        self.assertEqual(protocol.normalized_magnitude(0, 100), 0.0)

    def test_ten_thousand_dollar_commons_split_is_exact(self):
        from backend import commons

        split = commons.planned_distribution(1_000_000)
        self.assertEqual(split["creator_cents"], 850_000)
        self.assertEqual(split["commons_cents"], 150_000)
        self.assertEqual(split["creator_funding_cents"], 60_000)
        self.assertEqual(split["infrastructure_cents"], 45_000)
        self.assertEqual(split["negative_space_cents"], 30_000)
        self.assertEqual(split["falsifiability_cents"], 15_000)
        self.assertEqual(split["creator_cents"] + split["commons_cents"], 1_000_000)
        subtotal = (
            split["creator_funding_cents"]
            + split["infrastructure_cents"]
            + split["negative_space_cents"]
            + split["falsifiability_cents"]
        )
        self.assertEqual(subtotal, split["commons_cents"])

    def test_entity_resolution_does_not_claim_identity(self):
        result = protocol.entity_resolution_confidence({"common_funding": 1.0, "synchronized_timing": .9})
        # .40*1 + .25*.9 = .625 over the full weight sum of 1.0: below the .75 gate.
        self.assertAlmostEqual(result["confidence"], .625)
        self.assertFalse(result["candidate_only"])
        self.assertFalse(result["identity_verified"])

    def test_information_balance_uses_only_the_source_stated_constraint(self):
        # A transformed quantity can exceed newly consumed information while
        # remaining non-negative, so the running balance may decrease.
        result = protocol.information_conservation(10, 1, 4)
        self.assertEqual(result["total"], 7)
        self.assertTrue(result["transformed_nonnegative"])
        self.assertTrue(result["constraint_satisfied"])
        self.assertTrue(result["nonnegative"])

    def test_information_balance_reports_negative_running_total_separately(self):
        result = protocol.information_conservation(2, 1, 4)
        self.assertEqual(result["total"], -1)
        self.assertFalse(result["nonnegative"])
        self.assertTrue(result["constraint_satisfied"])

    def test_entropy_and_physical_richness(self):
        self.assertAlmostEqual(protocol.shannon_entropy([1, 1]), 1.0)
        self.assertAlmostEqual(protocol.physical_richness({"a": .2, "b": .8}), .5)

    def test_physical_richness_uses_active_feature_count_as_denominator(self):
        # The source equation is (1/N) * sum(w_i * H_i), not a normalized
        # weighted mean divided by sum(w_i).
        self.assertAlmostEqual(
            protocol.physical_richness({"a": .2, "b": .8}, {"a": 2, "b": 1}),
            .6,
        )
        self.assertEqual(protocol.physical_richness({"a": .2, "b": .8}, {"a": 0, "b": 0}), 0)

    def test_kl_divergence_rejects_invalid_and_infinite_distributions(self):
        with self.assertRaisesRegex(ValueError, "infinite"):
            protocol.kl_divergence([1, 0], [0, 1])
        with self.assertRaisesRegex(ValueError, "finite non-negative"):
            protocol.kl_divergence([1, -1], [1, 1])

    def test_trajectory_anomaly_is_a_review_candidate_not_an_automatic_finding(self):
        result = protocol.trajectory_anomaly([.9, .1], [.1, .9], .1, .1)
        self.assertTrue(result["anomaly_candidate"])
        self.assertTrue(result["human_review_required"])
        self.assertFalse(result["genesis_invalidated"])
        self.assertFalse(result["manipulation_alert_raised"])
        self.assertFalse(result["genesis_confidence_locked"])

    def test_manifestation_gap_is_signed_predicted_minus_observed_seconds(self):
        self.assertEqual(protocol.manifestation_gap(10, 12), -2)
        self.assertEqual(protocol.manifestation_gap(12, 10), 2)
        with self.assertRaisesRegex(ValueError, "finite"):
            protocol.manifestation_gap(float("nan"), 10)

    def test_manipulation_fingerprint_and_adjustment(self):
        result = protocol.manipulation_fingerprints({"cyclic_flow_ratio": .8, "counterparty_count": 2})
        self.assertEqual(result["alerts"][0]["type"], "WASH_TRADING")
        self.assertAlmostEqual(protocol.adjusted_physical(.8, result["score"]), .352)

    def test_master_equation_emits_full_candidate_or_silence(self):
        planes = {"physical": .8, "mental": .7, "spiritual": .9, "conscious": .8, "anima": .7}
        high = protocol.master_equation(planes, threshold=.6, signal_value=123.4, ci95=[120, 127], entity_id="e")
        self.assertEqual(high["signal_type"], "VALUATION")
        self.assertEqual(high["confidence_interval"], [120, 127])
        self.assertIsNone(high["temporal_coherence"])
        self.assertIsNone(high["entropy"])
        self.assertTrue(high["candidate_only"])
        self.assertTrue(high["threshold_met"])
        self.assertFalse(high["ready"])
        self.assertFalse(high["full_signal_ready"])
        low = protocol.master_equation(planes, threshold=.95, timestamp=1)
        self.assertEqual(low["signal_type"], "SILENCE")
        self.assertIsNone(low["signal_value"])
        expected_candidate_payload = protocol.canonical_json({
            "type": "SILENCE",
            "entity": "",
            "value": None,
            "coherence": low["coherence"],
            "time": 1.0,
            "provenance": [],
        }).decode("utf-8")
        expected_digest = protocol.complementary_strands(expected_candidate_payload)
        self.assertEqual(low["candidate_integrity_digest"]["sense"], expected_digest["sense"])
        self.assertIsNotNone(low["silence"])
        self.assertIsNone(low["confidence_interval"])

    def test_master_equation_marks_unavailable_fields_and_computes_temporal_coherence_only_with_inputs(self):
        planes = {name: .8 for name in protocol.PLANE_NAMES}
        candidate = protocol.master_equation(planes, timestamp=1000)
        self.assertEqual(candidate["metadata_status"]["temporal_coherence"], "unavailable_plane_timestamps_not_supplied")
        self.assertIsNone(candidate["validator_hhi"])
        timestamps = {name: 990 for name in protocol.PLANE_NAMES}
        measured = protocol.master_equation(
            planes,
            timestamp=1000,
            plane_timestamps=timestamps,
            temporal_ttl_min_seconds=20,
            derivation_entropy=.4,
            ci95=[.2, .9],
        )
        self.assertAlmostEqual(measured["temporal_coherence"], .5)
        self.assertAlmostEqual(measured["entropy"], .4)
        self.assertEqual(measured["metadata_status"]["confidence_interval"], "caller_supplied_unvalidated")

    def test_master_equation_compounds_signal_with_source_moat_formula(self):
        planes = {name: .9 for name in protocol.PLANE_NAMES}
        factors = {name: .5 for name in ("depth", "quality", "regulatory", "cross_chain", "falsification", "network")}
        result = protocol.master_equation(planes, asset_type="new_token", threshold=.5, signal_value=100, moat_factors=factors, elapsed_years=2)
        self.assertAlmostEqual(result["compounded_value"], 100 * __import__("math").exp((.5 ** 6) * 2))
        self.assertAlmostEqual(sum(protocol.ASSET_WEIGHTS["new_token"].values()), 1)

    def test_missing_plane_is_not_silently_filled(self):
        result = protocol.master_equation({"physical": .9})
        self.assertEqual(result["reason"], "missing_planes")
        self.assertIsNone(result["coherence"])

    def test_dynamic_threshold_and_signal_selection(self):
        self.assertAlmostEqual(protocol.dynamic_threshold(.5), .735)
        self.assertTrue(protocol.signal_selection(2, 0, 100)["selected"])

    def test_genesis_and_resurrection(self):
        self.assertEqual(protocol.genesis_confidence(0, .1), 0)
        self.assertAlmostEqual(protocol.genesis_blend(.25, .8, .4), .5)
        self.assertAlmostEqual(protocol.resurrection_score(30, "MIGRATION", 1, 1, 1, 1, 1), 1)
        self.assertAlmostEqual(
            protocol.resurrection_score(0, "ABANDONED", .8, .9, .5, .4, .25),
            .036,
        )

    def test_biological_and_liquidity_calculators(self):
        self.assertAlmostEqual(protocol.biological_capital(1, .5, 2, 1), 1)
        self.assertAlmostEqual(protocol.natural_liquidity(.5, .5, .5, .5), .0625)
        self.assertAlmostEqual(protocol.cross_species_liquidity(1, 1, 1, 0), 1)

    def test_signal_type_inventory_has_nineteen_entries(self):
        self.assertEqual(len(protocol.SignalType), 19)
        self.assertIn("SILENCE", protocol.formula_catalog()["signal_types"])
        self.assertEqual(protocol.formula_catalog()["callable_operation_count"], len(protocol.CALCULATORS))

    def test_anima_distribution_has_required_fields_without_point_prediction_or_false_calibration(self):
        result = protocol.anima_probability_distribution(
            {"down": .1, "flat": .2, "up": .7},
            outcome_values={"down": -1, "flat": 0, "up": 1},
        )
        self.assertAlmostEqual(result["mean"], .6)
        self.assertAlmostEqual(result["std_dev"], .44 ** .5)
        self.assertEqual(result["ci95"], [-1.0, 1.0])
        self.assertIsNone(result["calibration"])
        self.assertFalse(result["calibrated"])
        self.assertNotIn("point_prediction", result)
        self.assertFalse(result["full_signal_ready"])
        self.assertEqual(result["missing_required_fields"], ["calibration"])
        incomplete = protocol.anima_probability_distribution({"first": .4, "second": .6})
        self.assertIsNone(incomplete["mean"])
        self.assertIsNone(incomplete["ci95"])
        self.assertFalse(incomplete["calibrated"])
        self.assertEqual(incomplete["missing_required_fields"], ["mean", "std_dev", "ci95", "calibration"])

    def test_sovereign_assessment_carries_dignity_metadata_without_claiming_readiness(self):
        metrics = {"economic": .5, "institutional": .6, "social": .4, "governance": .7, "cross_capital": .3}
        result = protocol.sovereign_behavioral_assessment(metrics)
        self.assertEqual(result["status"], "research_candidate")
        self.assertIsNone(result["ci95"])
        self.assertIsNone(result["cultural_context_vector"])
        self.assertEqual(result["data_sources"], [])
        self.assertFalse(result["appeal_mechanism"]["available"])
        self.assertFalse(result["full_signal_ready"])
        supplied = protocol.sovereign_behavioral_assessment(
            metrics,
            ci95=[.2, .8],
            cultural_context_vector=[.1, .9],
            data_sources=["user supplied composite"],
        )
        self.assertEqual(supplied["ci95"], [.2, .8])
        self.assertEqual(supplied["data_sources"], ["user supplied composite"])

    def test_security_hashes_password_and_stores_only_token_digest(self):
        salt, digest = password_hash("a sufficiently long local password")
        self.assertTrue(password_matches("a sufficiently long local password", salt, digest))
        self.assertFalse(password_matches("wrong password", salt, digest))
        self.assertNotEqual(token_digest("opaque-token"), "opaque-token")

    def test_new_password_policy_requires_long_noncommon_passwords(self):
        validate_new_password("a memorable local passphrase 2040", username="example_member")
        with self.assertRaisesRegex(ValueError, "15 characters"):
            validate_new_password("short phrase")
        with self.assertRaisesRegex(ValueError, "common-password"):
            validate_new_password("passwordpassword1")
        with self.assertRaisesRegex(ValueError, "service name"):
            validate_new_password("Witness.World.Trion")
        with self.assertRaisesRegex(ValueError, "username"):
            validate_new_password("policy_member_2026", username="policy_member_2026")


if __name__ == "__main__":
    unittest.main()
