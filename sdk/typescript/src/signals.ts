/**
 * TRION's proposed signal envelope, transcribed from the supplied protocol PDF.
 * These types describe the target wire contract; the local Witness World API
 * does not yet emit oracle signals or claim that their contents are verified.
 */

export const SIGNAL_TYPES = [
  "VALUATION",
  "SILENCE",
  "MANIPULATION_ALERT",
  "GENESIS",
  "RESURRECTION",
  "FORK_DIVERGENCE",
  "TRAJECTORY",
  "NEGATIVE_SPACE",
  "PHASE_TRANSITION",
  "SYSTEMIC_RISK",
  "LIQUIDITY_HEALTH",
  "GOVERNANCE_SIGNAL",
  "CROSS_CHAIN_COHERENCE",
  "STABLECOIN_HEALTH",
  "MEV_EXPOSURE",
  "INSTITUTIONAL_BEHAVIORAL",
  "REGULATORY_BEHAVIORAL",
  "ECOSYSTEM_HEALTH",
  "BOOTSTRAP",
] as const;

export type SignalType = (typeof SIGNAL_TYPES)[number];
export type PlaneType = "physical" | "mental" | "spiritual" | "conscious" | "anima";

declare const hexBytesBrand: unique symbol;
/** Hex encoded bytes of exactly N bytes at runtime; validate before casting. */
export type HexBytes<N extends number> = string & { readonly [hexBytesBrand]: N };

export interface BehavioralHash {
  sense: HexBytes<32>;
  antisense: HexBytes<32>;
  payload_hash: HexBytes<32>;
}

export interface PlaneBreakdown {
  physical: number;
  mental: number;
  spiritual: number;
  conscious: number;
  anima: number;
  limiting_plane: PlaneType;
}

export interface BiologicalTime {
  circadian_phase: number;
  ultradian_phase: number;
  lunar_phase: number;
  seasonal_phase: number;
}

/** Fields required by the protocol's complete TRIONSignal envelope. */
export interface TrionSignalEnvelope {
  signal_id: HexBytes<32>;
  entity_id: HexBytes<32>;
  signal_value: number;
  confidence_interval: readonly [number, number];
  coherence: number;
  threshold: number;
  margin: number;
  plane_breakdown: PlaneBreakdown;
  temporal_coherence: number;
  entropy: number;
  akashic_depth: number;
  observer_effect: number;
  bootstrap_phase: boolean;
  conf_genesis: number;
  reflexivity_flag: boolean;
  genomic_signature: HexBytes<64>;
  immune_clearance: boolean;
  security_generation: number;
  provenance: readonly BehavioralHash[];
  validator_count: number;
  validator_hhi: number;
  timestamp: number;
  ttl: number;
  biological_time: BiologicalTime;
}

export interface SignalDetailsByType {
  VALUATION: Record<string, never>;
  SILENCE: {
    gap_value: number;
    coherence_trend: "rising" | "falling" | "flat" | "unknown";
    estimated_time_to_threshold_seconds: number | null;
  };
  MANIPULATION_ALERT: {
    manipulation_type: string;
    confidence: number;
    affected_beo_entities: readonly HexBytes<32>[];
    duration_estimate_seconds: number | null;
    fingerprint_match: string;
  };
  GENESIS: {
    matched_archetypes: readonly { archetype: string; similarity: number }[];
    trajectory_monitoring_status: string;
  };
  RESURRECTION: {
    dormancy_duration_seconds: number;
    classification_type: "ABANDONED" | "HIBERNATION" | "MIGRATION" | "REGULATORY_PAUSE" | "EXPLOIT_RECOVERY";
    behavioral_similarity: number;
  };
  FORK_DIVERGENCE: {
    history_inheritance_weights: Readonly<Record<string, number>>;
    cc_a: number;
    cc_b: number;
  };
  TRAJECTORY: {
    probability_distribution: Readonly<Record<string, number>>;
    manifestation_window: readonly [number, number];
    historical_match_count: number;
    reflexivity_flag: boolean;
  };
  NEGATIVE_SPACE: {
    expected_pattern: string;
    absence_duration_seconds: number;
    significance: number;
  };
  PHASE_TRANSITION: {
    lifecycle_classification: "birth" | "growth" | "maturity" | "decline";
    historical_trajectory_matches: number;
  };
  SYSTEMIC_RISK: {
    cascade_reach_estimate: number;
    time_to_impact_seconds: number | null;
  };
  LIQUIDITY_HEALTH: {
    natural_liquidity_score: number;
    score_breakdown: Readonly<Record<string, number>>;
  };
  GOVERNANCE_SIGNAL: {
    power_concentration: number;
    coordination_patterns: readonly unknown[];
    historical_outcome_quality: number;
  };
  CROSS_CHAIN_COHERENCE: {
    chain_divergence: Readonly<Record<string, number>>;
  };
  STABLECOIN_HEALTH: {
    behavioral_depeg_risk: number;
    collateral_behavioral_quality: number;
  };
  MEV_EXPOSURE: {
    extractors: readonly string[];
    extraction_rate: number;
    extraction_direction: string;
    energy_participation_impact: number;
  };
  INSTITUTIONAL_BEHAVIORAL: {
    positioning_shifts: readonly unknown[];
    pre_filing_match: boolean;
  };
  REGULATORY_BEHAVIORAL: {
    historical_pattern_matches: readonly unknown[];
    jurisdiction_flags: readonly string[];
  };
  ECOSYSTEM_HEALTH: {
    developer_activity: number;
    user_retention: number;
    competitive_signals: readonly unknown[];
    biological_capital_component: number;
    energy_participation_component: number;
  };
  BOOTSTRAP: {
    archetype_derived: true;
    lower_confidence: true;
    transition_threshold: number;
  };
}

/** Discriminated union: consumers must handle SILENCE separately from VALUATION. */
export type TrionSignal<T extends SignalType = SignalType> = T extends SignalType
  ? TrionSignalEnvelope & { signal_type: T } & SignalDetailsByType[T]
  : never;

export function isValuationSignal(signal: TrionSignal): signal is TrionSignal<"VALUATION"> {
  return signal.signal_type === "VALUATION";
}

export function isSilenceSignal(signal: TrionSignal): signal is TrionSignal<"SILENCE"> {
  return signal.signal_type === "SILENCE";
}
