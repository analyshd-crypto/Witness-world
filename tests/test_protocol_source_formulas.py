import math
import tomllib
import unittest
from pathlib import Path

from backend import protocol


class SourceFormulaCoverageTests(unittest.TestCase):
    def test_source_math_matches_shared_julia_validation_vectors(self):
        fixtures_path = Path(__file__).resolve().parents[1] / "math-validation" / "fixtures.toml"
        with fixtures_path.open("rb") as fixtures_file:
            fixtures = tomllib.load(fixtures_file)

        entropy = fixtures["entropy"]
        self.assertAlmostEqual(protocol.shannon_entropy(entropy["counts"]), entropy["normalized_entropy"])
        budget = fixtures["entropy_budget"]
        observed_budget = protocol.signal_selection(
            budget["information_gained"], budget["entropy_cost"], budget["threshold"]
        )
        self.assertAlmostEqual(observed_budget["ratio"], budget["ratio"])
        self.assertEqual(observed_budget["selected"], budget["selected"])

        prediction = fixtures["prediction"]
        labels = [f"outcome_{index}" for index, _ in enumerate(prediction["probabilities"])]
        distribution = protocol.anima_probability_distribution(
            dict(zip(labels, prediction["probabilities"])),
            dict(zip(labels, prediction["outcomes"])),
        )
        self.assertAlmostEqual(distribution["mean"], prediction["mean"])
        self.assertAlmostEqual(distribution["std_dev"], prediction["std_dev"])
        self.assertEqual(distribution["ci95"], prediction["ci95"])
        self.assertFalse(distribution["calibrated"])

    def test_witness_world_profiles_sum_and_oak_golden_vector(self):
        for profile in ("ecosystem", "nation", "ai_agent"):
            weights = protocol.WEIGHT_PROFILES[profile]
            self.assertAlmostEqual(sum(weights.values()), 1.0, places=9)
        oak = [0.82, 0.91, 0.95, 0.78, 0.88, 0.93, 0.96, 0.85, 0.79]
        features = {f"f{index}": value for index, value in enumerate(oak, start=1)}
        phi = protocol.physical_richness(features)
        self.assertAlmostEqual(phi, sum(oak) / len(oak), places=9)
        candidate = protocol.master_equation(
            planes={name: phi for name in protocol.PLANE_NAMES},
            weights_profile="ecosystem",
        )
        self.assertAlmostEqual(candidate["coherence"], phi, places=9)
        self.assertAlmostEqual(candidate["coherence"], 0.89, delta=0.05)

    def test_master_silence_candidate_carries_silence_detail(self):
        candidate = protocol.master_equation(
            planes={"physical": .2, "mental": .2, "spiritual": .2, "conscious": .2, "anima": .2},
            threshold=.9,
        )
        self.assertEqual(candidate["signal_type"], "SILENCE")
        self.assertIsNone(candidate["signal_value"])
        self.assertIsNotNone(candidate["silence_detail"])
        self.assertEqual(candidate["silence_detail"]["limiting_plane"], candidate["plane_breakdown"]["limiting_plane"])

    def test_akashic_depth_is_trapezoidal_integral_of_absorption_mental_confidence_and_coherence(self):
        samples = [
            {"time": 0, "absorption": 2, "mental": .5, "coherence": .8},
            {"time": 2, "absorption": 1, "mental": 1, "coherence": .5},
        ]
        self.assertAlmostEqual(protocol.akashic_depth(samples), 3.4)

    def test_anima_score_uses_pattern_completeness_historical_accuracy_and_cross_source_agreement(self):
        result = protocol.anima_score(.8, .75, .9)
        self.assertAlmostEqual(result["score"], .54)
        self.assertFalse(result["flagged"])
        self.assertFalse(result["disabled"])
        flagged = protocol.anima_score(.8, .65, .9)
        self.assertAlmostEqual(flagged["score"], .468)
        self.assertTrue(flagged["flagged"])
        self.assertFalse(flagged["disabled"])
        disabled = protocol.anima_score(.8, .59, .9)
        self.assertEqual(disabled["score"], 0)
        self.assertTrue(disabled["disabled"])

    def test_anima_reflexivity_dampens_score_by_beta_times_reflexivity(self):
        self.assertAlmostEqual(protocol.anima_reflexivity_adjustment(.8, .2, .5), .72)

    def test_biological_time_uses_protocol_cycle_periods(self):
        result = protocol.biological_time(86400)
        self.assertEqual(result["circadian_phase"], 0)
        self.assertEqual(result["ultradian_phase"], 0)
        self.assertAlmostEqual(result["lunar_phase"], 86400 / 2551442)
        self.assertAlmostEqual(result["seasonal_phase"], 86400 / 31557600)

    def test_combined_security_assessment_is_product_and_explicitly_not_a_proof(self):
        result = protocol.combined_security_score(.5, .5, .5)
        self.assertEqual(result["score"], .125)
        self.assertFalse(result["security_proof"])

    def test_complementary_hash_strands_recompute_from_payload(self):
        first = protocol.complementary_strands("witness")
        self.assertEqual(first, protocol.complementary_strands("witness"))
        self.assertTrue(first["recomputes_from_payload"])
        self.assertFalse(first["self_authenticating"])
        self.assertNotEqual(first["sense"], protocol.complementary_strands("different")["sense"])

    def test_cosine_similarity_matches_dot_product_over_norms(self):
        self.assertAlmostEqual(protocol.cosine_similarity([1, 0], [1, 1]), 1 / math.sqrt(2))

    def test_diversity_weighted_consensus_uses_effective_stake(self):
        result = protocol.diversity_weighted_consensus([1, 1.02], [.5, .5], [.2, .3])
        self.assertAlmostEqual(result["consensus"], 1.0093333333333334)
        self.assertEqual(result["agreement_ratio"], 1)
        self.assertAlmostEqual(result["validator_hhi"], 5022.222222222222)
        self.assertEqual(result["validator_hhi_basis"], "diversity_weighted_effective_stake")
        self.assertFalse(result["verified_bft"])

    def test_diversity_weighted_bft_uses_diversity_weight_and_dynamic_window(self):
        result = protocol.diversity_weighted_bft([1, 1.02], [.5, .5], [.2, .3], 1, .05, .1)
        self.assertAlmostEqual(result["dynamic_window"], .055)
        self.assertAlmostEqual(result["effective_stake"], .75)
        self.assertEqual(result["consensus_score"], 1)
        self.assertAlmostEqual(result["hhi"], 5022.222222222222)
        self.assertFalse(result["bft_live"])

    def test_empirical_convergence_reports_observed_mae_without_claiming_theorem(self):
        result = protocol.empirical_convergence_floor([.1, -.2, .3])
        self.assertAlmostEqual(result["mean_absolute_error"], .2)
        self.assertEqual(result["sample_count"], 3)
        self.assertFalse(result["theorem_proven"])

    def test_energy_participation_is_product_of_three_normalized_inputs(self):
        self.assertAlmostEqual(protocol.energy_participation(.8, .7, .9), .504)

    def test_evolutionary_fitness_is_product_and_zero_love_zeroes_fitness(self):
        self.assertAlmostEqual(protocol.evolutionary_fitness(.7, .8, .9, .5), .252)
        self.assertEqual(protocol.evolutionary_fitness(1, 1, 1, 0), 0)

    def test_fork_resolution_preserves_dominant_depth_and_discounts_minor_branch(self):
        result = protocol.fork_resolution(.8, .2, 100)
        self.assertEqual(result["branch_a_depth"], 100)
        self.assertAlmostEqual(result["branch_b_depth"], 20)
        self.assertFalse(result["divergence_flag"])
        tie = protocol.fork_resolution(.5, .5, 100)
        self.assertEqual((tie["branch_a_depth"], tie["branch_b_depth"]), (50, 50))
        self.assertTrue(tie["divergence_flag"])

    def test_genomic_key_evolution_is_deterministic_digest_chain(self):
        first = protocol.genomic_key_evolution("a", "b", "c", "d")
        self.assertEqual(first, protocol.genomic_key_evolution("a", "b", "c", "d"))
        self.assertEqual(len(first), 64)
        self.assertNotEqual(first, protocol.genomic_key_evolution("a", "b", "c", "e"))

    def test_geographic_validator_status_checks_three_independent_targets(self):
        result = protocol.geographic_validator_status([.3, .25, .25, .2], [.3, .3, .2, .2], [.25, .25, .25, .25])
        self.assertEqual(result["continent_count"], 4)
        self.assertTrue(result["meets_spec_targets"])
        self.assertFalse(result["enforcement_active"])
        out_of_spec = protocol.geographic_validator_status([1, 0], [.5, .5], [.5, .5])
        self.assertFalse(out_of_spec["meets_spec_targets"])

    def test_hhi_tiers_follow_pdf_boundaries(self):
        self.assertEqual(protocol.hhi_response_tier(None)["tier"], "UNAVAILABLE")
        self.assertEqual(protocol.hhi_response_tier(1499)["tier"], "HEALTHY")
        self.assertEqual(protocol.hhi_response_tier(1500)["tier"], "WARNING")
        self.assertEqual(protocol.hhi_response_tier(2500)["tier"], "WARNING")
        self.assertEqual(protocol.hhi_response_tier(4000)["tier"], "DANGER")
        self.assertEqual(protocol.hhi_response_tier(4001)["tier"], "CRITICAL")

    def test_information_ledger_uses_generated_plus_absorbed_minus_emitted_and_lost(self):
        result = protocol.information_ledger(10, 5, 3, 1)
        self.assertEqual(result["information_balance"], 11)
        self.assertTrue(result["nonnegative"])
        self.assertFalse(result["conservation_verified"])

    def test_intelligence_maintenance_is_current_over_baseline_accuracy(self):
        self.assertAlmostEqual(protocol.intelligence_maintenance(.8, .9), .8 / .9)
        self.assertEqual(protocol.intelligence_maintenance(.8, 0), 0)

    def test_liquidity_origin_compares_top_five_share_to_provider_count_baseline(self):
        self.assertAlmostEqual(protocol.liquidity_origin(.4, 10), .8)
        self.assertEqual(protocol.liquidity_origin(.9, 0), 0)

    def test_mental_confidence_is_one_minus_relative_interval_width(self):
        self.assertAlmostEqual(protocol.mental_confidence(.2, 1), .8)
        self.assertEqual(protocol.mental_confidence(1, 1), 0)

    def test_observer_adjustment_applies_the_source_effect_discount(self):
        self.assertAlmostEqual(protocol.observer_adjustment(.8, .25), .6)
        self.assertEqual(protocol.observer_adjustment(.8, 0), .8)
        self.assertEqual(protocol.observer_adjustment(.8, 1), 0)

    def test_moat_multiplier_is_exponential_of_factor_product_and_elapsed_years(self):
        factors = {key: .5 for key in ("depth", "quality", "regulatory", "cross_chain", "falsification", "network")}
        result = protocol.moat_value(factors, 1)
        self.assertAlmostEqual(result["moat_factor"], .5 ** 6)
        self.assertAlmostEqual(result["multiplier"], math.exp(.5 ** 6))
        self.assertFalse(result["empirically_validated"])

    def test_pattern_coherence_ratio_counts_values_strictly_above_theta(self):
        self.assertAlmostEqual(protocol.pattern_coherence_ratio([.9, .7, .8], .75), 2 / 3)
        self.assertEqual(protocol.pattern_coherence_ratio([.7, .75], .75), 0)

    def test_predictive_completeness_limit_is_entropy_ratio(self):
        self.assertEqual(protocol.predictive_completeness_limit(.2, 1), .8)
        self.assertEqual(protocol.predictive_completeness_limit(1, 0), 0)

    def test_resonance_condition_requires_a_shared_frequency(self):
        self.assertTrue(protocol.resonance_communicates(["a", "b"], ["b", "c"]))
        self.assertFalse(protocol.resonance_communicates(["a"], ["c"]))

    def test_security_bootstrap_exponentially_transitions_between_assessments(self):
        result = protocol.security_bootstrap(10, .1, .8, .7)
        weight = math.exp(-1)
        self.assertAlmostEqual(result["bootstrap_weight"], weight)
        self.assertAlmostEqual(result["combined_security_score"], weight * .8 + (1 - weight) * .7)

    def test_source_credibility_applies_daily_decay_then_weighted_event_deltas(self):
        result = protocol.source_credibility_update(.8, 5, [1, -2], .1)
        self.assertAlmostEqual(result, .8 * (.99 ** 5) - .1)

    def test_source_weighted_agreement_requires_review_below_credibility_threshold(self):
        result = protocol.source_weighted_agreement([.8, .2, .05], [.8, 1, .4])
        self.assertAlmostEqual(result["agreement"], .8)
        self.assertEqual(result["included_source_indices"], [0])
        self.assertEqual(result["flagged_source_indices"], [1, 2])
        self.assertEqual(result["excluded_until_reviewed_indices"], [1, 2])
        self.assertEqual(result["low_credibility_excluded_indices"], [2])
        reviewed = protocol.source_weighted_agreement([.8, .2, .05], [.8, 1, .4], [False, True, True])
        self.assertAlmostEqual(reviewed["agreement"], (.8 * .8 + .2 * 1 + .05 * .4) / 1.05)

    def test_temporal_coherence_uses_maximum_plane_deviation_over_minimum_ttl(self):
        result = protocol.temporal_coherence([9, 11], 10, 2)
        self.assertEqual(result["value"], .5)
        self.assertIsNone(result["valid"])

    def test_transduction_integrity_multiplies_calibration_components(self):
        self.assertAlmostEqual(protocol.transduction_integrity(.9, .9, .9), .729)

    def test_validator_hhi_uses_stake_times_one_minus_correlation(self):
        result = protocol.validator_diversity([.5, .3, .2], [0, .5, -1])
        expected = (173 / 441) * 10000
        self.assertAlmostEqual(result["hhi"], expected)
        self.assertAlmostEqual(result["raw_stake_hhi"], 3800)
        self.assertAlmostEqual(result["effective_stake"], 1.05)
        self.assertTrue(result["effective_hhi_available"])
        self.assertEqual(result["hhi_basis"], "diversity_weighted_effective_stake")
        proxy = protocol.validator_diversity([.5, .5])
        self.assertFalse(proxy["effective_hhi_available"])
        self.assertEqual(proxy["hhi_basis"], "stake_only_proxy_correlations_unavailable")

    def test_master_equation_does_not_label_raw_stake_hhi_as_effective_hhi(self):
        planes = {name: .8 for name in protocol.PLANE_NAMES}
        result = protocol.master_equation(planes, validator_stakes=[.5, .5])
        self.assertIsNone(result["validator_hhi"])
        self.assertEqual(result["validator_stake_hhi"], 5000)
        self.assertEqual(result["metadata_status"]["validator_hhi"], "unavailable_correlations_not_supplied")
        measured = protocol.master_equation(
            planes,
            validator_stakes=[.5, .5],
            validator_correlations_to_median=[0, 1],
        )
        self.assertEqual(measured["validator_hhi"], 10000)
        self.assertEqual(measured["validator_stake_hhi"], 5000)
        self.assertEqual(measured["validator_hhi_basis"], "diversity_weighted_effective_stake")

    def test_validator_slash_amount_matches_proposed_rate_schedule(self):
        result = protocol.validator_slash_amount("UPTIME_FAILURE", 100, uptime_shortfall_days=2)
        self.assertAlmostEqual(result["proposed_rate"], .002)
        self.assertAlmostEqual(result["proposed_amount"], .2)
        self.assertEqual(result["challenge_window_hours"], 72)
        self.assertFalse(result["automatic_slashing_active"])

    def test_entity_resolution_applies_timing_and_behavior_thresholds_before_validity(self):
        result = protocol.entity_resolution_confidence({
            "common_funding": 1.0,
            "timing_correlation": .9,
            "behavioral_similarity": .7,
        })
        # Spec denominator is the full weight sum (1.0): .40*1 + .25*.9 + 0 = .625.
        self.assertAlmostEqual(result["confidence"], .625)
        self.assertFalse(result["beo_valid"])
        self.assertFalse(result["threshold_checks"]["behavioral_similarity"]["passed"])
        rejected = protocol.entity_resolution_confidence({"timing_correlation": .5})
        self.assertFalse(rejected["candidate_only"])

    def test_temporal_coherence_compares_value_with_optional_minimum(self):
        result = protocol.temporal_coherence([9, 11], 10, 2, tc_minimum=.4)
        self.assertEqual(result["value"], .5)
        self.assertTrue(result["valid"])
        invalid = protocol.temporal_coherence([0, 11], 10, 2, tc_minimum=.4)
        self.assertFalse(invalid["valid"])

    def test_reflexivity_assessment_flags_and_warns_above_threshold(self):
        result = protocol.reflexivity_assessment(.8, .6, .5, theta_reflexivity=.5)
        self.assertAlmostEqual(result["adjusted_score"], .56)
        self.assertTrue(result["reflexivity_flag"])
        self.assertIn("self-fulfil", result["warning"])
        quiet = protocol.reflexivity_assessment(.8, .2, .5)
        self.assertFalse(quiet["reflexivity_flag"])
        self.assertIsNone(quiet["warning"])

    def test_manifestation_gap_rolling_mean_reports_bias_without_calibration(self):
        result = protocol.manifestation_gap_rolling([2, 4, -3])
        self.assertAlmostEqual(result["rolling_mean_seconds"], 1)
        self.assertEqual(result["bias"], "early")
        self.assertFalse(result["calibrated"])

    def test_intelligence_maintenance_status_lists_actions_inside_24_hour_target(self):
        result = protocol.intelligence_maintenance_status(.7, .9, threshold=.8, degraded_hours=10)
        self.assertAlmostEqual(result["ratio"], .7 / .9)
        self.assertTrue(result["triggered"])
        self.assertTrue(result["within_24_hour_target"])
        self.assertFalse(result["automatic_action_taken"])
        self.assertEqual(len(result["recommended_actions"]), 3)

    def test_validator_reward_matches_source_product_and_penalty(self):
        result = protocol.validator_reward(100, .9, .5, .95, .1, gamma_diversity=.5)
        self.assertAlmostEqual(result["diversity_factor"], 1.25)
        self.assertAlmostEqual(result["reward"], 96.1875)
        self.assertFalse(result["settlement"])

    def test_dispute_outcome_reverses_or_stands_with_72_hour_window(self):
        upheld = protocol.dispute_outcome(50, 10, True, .10)
        self.assertEqual(upheld["validator_slashed"], 0)
        self.assertEqual(upheld["bond_returned"], 10)
        self.assertAlmostEqual(upheld["challenger_reward"], 5)
        rejected = protocol.dispute_outcome(50, 10, False)
        self.assertEqual(rejected["validator_slashed"], 50)
        self.assertEqual(rejected["bond_forfeited"], 10)
        self.assertEqual(rejected["challenge_window_hours"], 72)

    def test_silence_signal_carries_gap_limiting_plane_trend_and_eta(self):
        result = protocol.silence_signal(.8, .5, [.4, .45, .5], limiting_plane="physical")
        self.assertEqual(result["signal_type"], "SILENCE")
        self.assertAlmostEqual(result["gap"], .3)
        self.assertEqual(result["limiting_plane"], "physical")
        self.assertEqual(result["trend"], "rising")
        self.assertAlmostEqual(result["eta_samples"], 6)
        unknown = protocol.silence_signal(.8, .5)
        self.assertEqual(unknown["trend"], "unknown")
        self.assertIsNone(unknown["eta_samples"])

    def test_master_equation_uses_supplied_history_for_silence_trend(self):
        planes = {name: .2 for name in protocol.PLANE_NAMES}
        result = protocol.master_equation(planes, threshold=.9, coherence_history=[.2, .3, .4])
        self.assertEqual(result["signal_type"], "SILENCE")
        self.assertEqual(result["silence"]["trend"], "rising")
        self.assertAlmostEqual(result["silence"]["eta_samples"], 7)

    def test_liquidity_health_consistency_and_stress_resilience(self):
        self.assertEqual(protocol.liquidity_health(.8)["status"], "HEALTHY")
        signal = protocol.liquidity_health(.2)
        self.assertTrue(signal["signal_emitted"])
        self.assertEqual(signal["signal_type"], "LIQUIDITY_HEALTH")
        consistency = protocol.liquidity_consistency([.8, .7, .9], [.75, .72, .85])
        self.assertGreater(consistency["value"], 0)
        self.assertAlmostEqual(protocol.liquidity_stress_resilience(.6, .8)["value"], .75)

    def test_biological_capital_components_and_ecosystem_health(self):
        result = protocol.biological_capital_inputs(2, .5, .8, .4, 10, 9, .7)
        self.assertAlmostEqual(result["flow"], 1)
        self.assertAlmostEqual(result["resilience"], 2)
        self.assertAlmostEqual(result["uniqueness"], 1)
        self.assertAlmostEqual(result["biological_capital"], 1.4)
        warning = protocol.ecosystem_health_signal(80, 100, .1)
        self.assertTrue(warning["triggered"])
        self.assertEqual(warning["signal_type"], "ECOSYSTEM_HEALTH")

    def test_energy_participation_subcomponents(self):
        value = protocol.value_creation_ratio(80, 10, 10)
        self.assertEqual(value["ratio"], 4)
        self.assertEqual(value["normalized"], 1)
        self.assertEqual(protocol.protocol_activity_entropy([1, 1, 1]), 1)
        commitment = protocol.deployer_commitment(3, 12, 10, baseline_value=5)
        self.assertAlmostEqual(commitment["value"], 3.6)
        self.assertAlmostEqual(commitment["normalized"], .72)

    def test_sovereign_signal_subcomponents(self):
        economic = protocol.economic_behavioral_signal([1, 1, 1], .8, .6)
        self.assertAlmostEqual(economic["value"], .48)
        institutional = protocol.institutional_quality_signal([.8, .6, .9], [.7, .6, .8])
        self.assertGreater(institutional["value"], 0)
        self.assertAlmostEqual(protocol.social_stability_signal(.8, .7, .9), .504)
        self.assertEqual(protocol.governance_behavioral_signal(.85)["value"], .85)
        self.assertAlmostEqual(protocol.cross_chain_capital_confidence(120, 80)["value"], .6)

    def test_cross_species_component_helpers(self):
        self.assertAlmostEqual(protocol.territory_viability(100, 50), 2)
        self.assertAlmostEqual(protocol.food_security(80, 40), 2)
        self.assertAlmostEqual(protocol.reproduction_rate(1.2, 1), 1.2)
        self.assertAlmostEqual(
            protocol.threat_pressure({"habitat_loss": [.8, .5], "poaching": [.4, .7]}),
            .68,
        )

    def test_resurrection_classification_and_archetype_valuation(self):
        self.assertEqual(protocol.resurrection_classification(.8)["classification"], "GENUINE_CONTINUATION")
        self.assertEqual(protocol.resurrection_classification(.1)["classification"], "ZOMBIE")
        self.assertEqual(
            protocol.resurrection_classification(.9, hostile_signature=True)["classification"],
            "HOSTILE_TAKEOVER",
        )
        valuation = protocol.genesis_archetype_valuation([.8, .2], [10, 20])
        self.assertAlmostEqual(valuation["value"], 12)
        self.assertTrue(valuation["research_candidate"])

    def test_initialization_and_anti_weaponization_gates(self):
        init = protocol.initialization_valid(100, 4, 100, 50, 3, True, 1)
        self.assertTrue(init["init_valid"])
        blocked = protocol.initialization_valid(99, 4, 100, 50, 3, True, 1)
        self.assertFalse(blocked["signal_emission_allowed"])
        self.assertIn("validators_at_least_100", blocked["blocking_conditions"])
        awa = protocol.anti_weaponization_enforced(True, True, .15, True, True, 1)
        self.assertTrue(awa["awa_enforced"])
        frozen = protocol.anti_weaponization_enforced(True, True, .15, True, True, .5)
        self.assertTrue(frozen["signal_emission_frozen"])

    def test_gratitude_and_unknown_unknown_budget(self):
        gratitude = protocol.gratitude_ratio(2, 1)
        self.assertEqual(gratitude["ratio"], 2)
        self.assertTrue(gratitude["meets_requirement"])
        emergency = protocol.gratitude_ratio(.5, 1, sustained_days=30)
        self.assertTrue(emergency["governance_emergency"])
        reserve = protocol.unknown_unknown_budget(1000, 50, .8, 30, True)
        self.assertEqual(reserve["reserved_budget"], 100)
        self.assertTrue(reserve["spendable"])
        blocked = protocol.unknown_unknown_budget(1000, 50, .8, 30, False)
        self.assertFalse(blocked["spendable"])


if __name__ == "__main__":
    unittest.main()
