import json
import unittest
from pathlib import Path

from backend.protocol import CALCULATORS, formula_catalog


SAMPLES = {
    "behavioral_hash": {"event": {"entity_id": "e", "event_type": "TRANSFER", "magnitude_normalized": .3, "context": {}, "timestamp": 1, "chain_id": "demo", "block_hash": "b"}},
    "normalized_magnitude": {"usd_value": 12, "max_observed_90d": 100},
    "genomic_key_evolution": {"previous_key": "a", "behavioral_event": "b", "temporal_marker": "c", "context_vector": "d"},
    "complementary_strands": {"payload": "test"},
    "combined_security_score": {"living_security": .5, "pqc_assessment": .5, "conventional_crypto_assessment": .5},
    "entity_resolution_confidence": {"features": {"common_funding": .4}},
    "resonance_communicates": {"freq_a": ["x"], "freq_b": ["x", "y"]},
    "information_conservation": {"previous": 10, "consumed": 5, "transformed": 3},
    "signal_selection": {"information_gained": 5, "entropy_cost": 2, "threshold": .5},
    "evolutionary_fitness": {"predictive_accuracy": .7, "information_efficiency": .8, "adaptation_speed": .9, "love": .5},
    "shannon_entropy": {"values": [1, 2, 3]},
    "physical_richness": {"features": {"volume": .4, "breadth": .8}},
    "manipulation_fingerprints": {"observations": {}},
    "adjusted_physical": {"phi": .8, "mf_score": .2},
    "temporal_coherence": {"plane_timestamps": [10, 11], "reference_time": 10, "ttl_min": 30},
    "transduction_integrity": {"calibration": .9, "drift_correction": .9, "cross_verification": .9},
    "akashic_depth": {"samples": [{"time": 0, "absorption": 1, "mental": .5, "coherence": .7}, {"time": 1, "absorption": 1, "mental": .6, "coherence": .8}]},
    "cosine_similarity": {"a": [1, 0], "b": [1, 1]},
    "genesis_confidence": {"depth": 3, "lam": .1},
    "genesis_blend": {"confidence": .2, "direct": .5, "archetype": .8},
    "genesis_archetype_valuation": {"similarities": [.8, .2], "archetype_values": [10, 20]},
    "resurrection_score": {"dormancy_days": 10, "dormancy_type": "HIBERNATION", "weight_d": 1, "weight_c": 1, "similarity": .8, "weight_x": .8, "cross_chain_continuation": .8},
    "resurrection_classification": {"similarity": .8, "hostile_signature": False, "confidence": .9},
    "empirical_convergence_floor": {"errors": [.1, -.2]},
    "fork_resolution": {"cc_a": .8, "cc_b": .2, "inherited_depth": 100},
    "kl_divergence": {"observed": [.4, .6], "expected": [.5, .5]},
    "trajectory_anomaly": {"actual": [.8, .2], "expected": [.5, .5], "baseline_mean": .1, "baseline_stddev": .05},
    "mental_confidence": {"interval_width": .2, "baseline_width": 1},
    "observer_adjustment": {"score": .8, "observer_effect": .25},
    "anima_score": {"pattern_coherence_ratio": .8, "historical_accuracy": .75, "cross_source_agreement": .9},
    "pattern_coherence_ratio": {"pattern_coherences": [.9, .7, .8], "theta_pcr": .75},
    "source_credibility_update": {"prior": .8, "elapsed_days": 5, "verification_events": [1], "beta_update": .1},
    "source_weighted_agreement": {"credibilities": [.8, .5], "agreements": [.9, .7]},
    "anima_reflexivity_adjustment": {"score": .8, "reflexivity": .2, "beta": .5},
    "reflexivity_assessment": {"score": .8, "reflexivity": .6, "beta": .5, "theta_reflexivity": .5},
    "manifestation_gap": {"predicted_timestamp": 10, "observed_timestamp": 12},
    "manifestation_gap_rolling": {"gaps": [2, -1, 3]},
    "predictive_completeness_limit": {"irreducible_entropy": .2, "future_entropy": 1},
    "intelligence_maintenance": {"current_accuracy": .8, "baseline_accuracy": .9},
    "intelligence_maintenance_status": {"current_accuracy": .7, "baseline_accuracy": .9, "threshold": .8, "degraded_hours": 10},
    "validator_diversity": {"stake_shares": [.5, .3, .2], "correlations_to_median": [0, .5, -1]},
    "diversity_weighted_consensus": {"predictions": [1, 1.02], "stake_shares": [.5, .5], "correlations_to_median": [.2, .3]},
    "diversity_weighted_bft": {"predictions": [1, 1.02], "stake_shares": [.5, .5], "correlations_to_median": [.2, .3], "reference_value": 1, "delta_base": .05, "volatility": .1},
    "validator_slash_amount": {"condition": "UPTIME_FAILURE", "stake": 100, "uptime_shortfall_days": 2},
    "validator_reward": {"base_reward": 100, "accuracy_factor": .9, "diversity": .5, "uptime_factor": .95, "slashing_penalty": .1},
    "dispute_outcome": {"slash_amount": 50, "challenge_bond": 10, "upheld": True},
    "anima_probability_distribution": {"probabilities": {"up": .6, "down": .4}},
    "information_ledger": {"bh_generated": 10, "anima_absorbed": 5, "signal_emitted": 3, "information_lost": 1},
    "hhi_response_tier": {"hhi": 1200},
    "geographic_validator_status": {"continent_shares": [.3, .25, .25, .2], "region_shares": [.3, .3, .2, .2], "jurisdiction_shares": [.25, .25, .25, .25]},
    "security_bootstrap": {"depth": 10, "lam_boot": .1, "classical_security": .8, "living_security": .7},
    "dynamic_threshold": {"volatility": .5},
    "master_equation": {"planes": {"physical": .8, "mental": .8, "spiritual": .8, "conscious": .8, "anima": .8}},
    "silence_signal": {"threshold": .8, "coherence": .5, "coherence_history": [.4, .45, .5], "limiting_plane": "physical"},
    "biological_time": {"timestamp": 100000},
    "biological_capital": {"flow": 1, "resilience": .8, "uniqueness": 2, "interdependence": .7},
    "biological_capital_inputs": {"net_primary_productivity": 2, "biomass_density": .5, "recovery_speed": .8, "disturbance_magnitude": .4, "endemic_species_count": 10, "comparable_ecosystem_baseline": 9, "keystone_connectivity": .7},
    "ecosystem_health_signal": {"current_biological_capital": 80, "baseline_biological_capital": 100, "theta_bc_warning": .1},
    "natural_liquidity": {"depth_entropy": .8, "origin": .8, "consistency": .8, "stress_resilience": .8},
    "liquidity_origin": {"top_five_share": .4, "lp_beo_count": 10},
    "oracle_price_deviation": {"spot_price": 105, "reference_price": 100},
    "cyclic_flow_ratio": {"funds_returning_to_origin": 30, "total_volume": 100},
    "mev_extraction_rate": {"extracted_value": 1, "total_volume": 100},
    "sybil_lp_ratio": {"top_five_share": .5, "lp_beo_count": 10},
    "liquidity_health": {"score": .8},
    "liquidity_consistency": {"current_depth_entropy": [.8, .7, .9], "baseline_depth_entropy": [.75, .72, .85]},
    "liquidity_stress_resilience": {"stress_depth_entropy": .6, "normal_depth_entropy": .8},
    "value_creation_ratio": {"value_flowing_to_purpose": 80, "value_extracted_as_mev": 10, "fees": 10},
    "protocol_activity_entropy": {"interaction_counts": [1, 2, 3]},
    "deployer_commitment": {"active_core_contributor_count": 3, "median_commit_tenure": 12, "total_contributor_count": 10, "baseline_value": 5},
    "energy_participation": {"value_creation_ratio": .8, "activity_entropy": .7, "deployer_commitment": .9},
    "economic_behavioral_signal": {"cross_border_capital_flow_counts": [1, 2, 3], "trade_balance_trend": .8, "stablecoin_adoption": .6},
    "institutional_quality_signal": {"stated_policy": [.8, .6, .9], "onchain_enforcement": [.7, .6, .8]},
    "social_stability_signal": {"natural_liquidity_score": .8, "energy_participation_score": .7, "citizen_wallet_activity": .9},
    "governance_behavioral_signal": {"government_wallet_behavioral_consistency": .85},
    "cross_chain_capital_confidence": {"foreign_capital_inflow": 120, "foreign_capital_outflow": 80},
    "sovereign_behavioral_assessment": {"metrics": {"economic": .5, "institutional": .5, "social": .5, "governance": .5, "cross_capital": .5}},
    "territory_viability": {"viable_habitat_area": 100, "minimum_viable_population_habitat_requirement": 50},
    "food_security": {"prey_biomass_density": 80, "species_metabolic_requirement": 40},
    "reproduction_rate": {"current_reproduction_rate": 1.2, "historical_baseline_reproduction_rate": 1},
    "threat_pressure": {"threats": {"habitat_loss": [.8, .5], "poaching": [.4, .7]}},
    "cross_species_liquidity": {"territory_viability": .8, "food_security": .7, "reproduction_ratio": .9, "threat_pressure": .2},
    "moat_value": {"factors": {"depth": .5, "quality": .5, "regulatory": .5, "cross_chain": .5, "falsification": .5, "network": .5}, "elapsed_years": 1},
    "initialization_valid": {"validator_count": 100, "continent_count": 4, "akashic_depth": 100, "d_minimum": 50, "chains_indexed": 3, "security_bootstrapped": True, "love_score": 1},
    "anti_weaponization_enforced": {"no_single_entity_controls_signal_weights": True, "no_single_entity_controls_validator_selection": True, "public_good_charter_pct": .15, "sovereignty_dignity_protocol_active": True, "right_to_invisibility_enforced": True, "gratitude": 1},
    "gratitude_ratio": {"value_given_to_life": 2, "value_received_from_life": 1},
    "unknown_unknown_budget": {"revenue": 1000, "requested_spend": 50, "governance_approval_pct": .8, "time_lock_days": 30, "multisig_custody": True},
}


class CalculatorCatalogTests(unittest.TestCase):
    def test_every_exposed_calculator_returns_json_safe_output(self):
        self.assertEqual(set(SAMPLES), set(CALCULATORS))
        for name, calculator in CALCULATORS.items():
            with self.subTest(formula=name):
                result = calculator(**SAMPLES[name])
                json.dumps(result, allow_nan=False)

    def test_every_callable_formula_operation_is_in_the_source_crosswalk(self):
        crosswalk = (Path(__file__).resolve().parents[1] / "docs" / "FORMULA_CROSSWALK.md").read_text(encoding="utf-8")
        missing = sorted(name for name in CALCULATORS if name not in crosswalk)
        self.assertEqual(missing, [])

    def test_every_crosswalk_formula_operation_is_exposed_or_is_an_explicit_helper(self):
        import re

        crosswalk = (Path(__file__).resolve().parents[1] / "docs" / "FORMULA_CROSSWALK.md").read_text(encoding="utf-8")
        tick = chr(96)
        references = set()
        for row in crosswalk.splitlines():
            if not row.startswith("| L"):
                continue
            columns = row.strip("|").split("|")
            if len(columns) >= 3:
                references.update(re.findall(tick + r"([A-Za-z_][A-Za-z0-9_]*)" + tick, columns[1]))
        documented_helpers = {"canonical_json", "verify_behavioral_hash", "WEIGHT_PROFILES", "ASSET_WEIGHTS"}
        self.assertEqual(set(CALCULATORS), references - documented_helpers)

    def test_research_catalog_exposes_required_and_optional_api_inputs(self):
        catalog = formula_catalog()
        operations = {operation["name"]: operation for operation in catalog["operations"]}
        self.assertEqual(set(operations), set(CALCULATORS))
        self.assertEqual(operations["source_credibility_update"]["required_inputs"], [
            "prior", "elapsed_days", "verification_events", "beta_update",
        ])
        self.assertEqual(operations["source_credibility_update"]["optional_inputs"], ["alpha_decay"])
        self.assertEqual(operations["pattern_coherence_ratio"]["required_inputs"], ["pattern_coherences", "theta_pcr"])
        self.assertEqual(operations["validator_diversity"]["optional_inputs"], ["correlations_to_median"])


if __name__ == "__main__":
    unittest.main()
