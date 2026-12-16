"""TRION formula workbench.

This module implements the protocol document's computable equations as pure,
deterministic calculations. Inputs are caller-supplied observations; outputs
are research candidates, not verified prices, identity claims, or decisions.
The spec's claims of physical-law derivation, guaranteed security, and proven
convergence are not treated as established results.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import math
import time
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Iterable, Mapping, Sequence

from . import rust_integrity


WEIGHT_PROFILES: dict[str, dict[str, float]] = {
    "balanced": {"physical": .25, "mental": .30, "spiritual": .25, "conscious": .10, "anima": .10},
    "speed": {"physical": .50, "mental": .20, "spiritual": .20, "conscious": .05, "anima": .05},
    "intelligence": {"physical": .15, "mental": .35, "spiritual": .15, "conscious": .05, "anima": .30},
    "certainty": {"physical": .15, "mental": .20, "spiritual": .50, "conscious": .10, "anima": .05},
    "full_spectrum": {"physical": .20, "mental": .20, "spiritual": .20, "conscious": .20, "anima": .20},
    # Witness World kind profiles (build prompt §4.0 mapping).
    "ecosystem": {"physical": .40, "mental": .15, "spiritual": .20, "conscious": .10, "anima": .15},
    "nation": {"physical": .20, "mental": .25, "spiritual": .25, "conscious": .20, "anima": .10},
    "ai_agent": {"physical": .25, "mental": .35, "spiritual": .20, "conscious": .05, "anima": .15},
}
ASSET_WEIGHTS: dict[str, dict[str, float]] = {
    "new_token": {"physical": .40, "mental": .15, "spiritual": .30, "conscious": .10, "anima": .05},
    "mature_protocol": {"physical": .20, "mental": .30, "spiritual": .20, "conscious": .15, "anima": .15},
    "stablecoin": {"physical": .25, "mental": .35, "spiritual": .25, "conscious": .05, "anima": .10},
    "governance_token": {"physical": .15, "mental": .20, "spiritual": .25, "conscious": .25, "anima": .15},
    "bridge_asset": {"physical": .30, "mental": .25, "spiritual": .30, "conscious": .05, "anima": .10},
    "wrapped_asset": {"physical": .20, "mental": .25, "spiritual": .35, "conscious": .05, "anima": .15},
}
PLANE_NAMES = ("physical", "mental", "spiritual", "conscious", "anima")
EVENT_TYPES = tuple("TRANSFER SWAP LIQUIDITY STAKE UNSTAKE GOVERNANCE PROPOSAL BORROW REPAY LIQUIDATE BRIDGE DEPLOY UPGRADE MINT BURN ORACLE_UPDATE MEV_CAPTURE FLASH_LOAN AIRDROP CLAIM".split())
# Witness World application event types (build prompt §4.1): same BH table,
# marked origin=APP in payloads so protocol purity stays auditable.
APP_EVENT_TYPES = ("CREATE", "WITNESS", "INVEST", "CONNECT", "FUND", "ATTEST", "SENSOR_READING", "ANNOTATE")
ALL_EVENT_TYPES = EVENT_TYPES + APP_EVENT_TYPES
RESURRECTION_KAPPA = {"ABANDONED": .008, "HIBERNATION": .003, "MIGRATION": 0.0, "REGULATORY_PAUSE": .001, "EXPLOIT_RECOVERY": .005}


class SignalType(str, Enum):
    VALUATION = "VALUATION"
    SILENCE = "SILENCE"
    MANIPULATION_ALERT = "MANIPULATION_ALERT"
    GENESIS = "GENESIS"
    RESURRECTION = "RESURRECTION"
    FORK_DIVERGENCE = "FORK_DIVERGENCE"
    TRAJECTORY = "TRAJECTORY"
    NEGATIVE_SPACE = "NEGATIVE_SPACE"
    PHASE_TRANSITION = "PHASE_TRANSITION"
    SYSTEMIC_RISK = "SYSTEMIC_RISK"
    LIQUIDITY_HEALTH = "LIQUIDITY_HEALTH"
    GOVERNANCE_SIGNAL = "GOVERNANCE_SIGNAL"
    CROSS_CHAIN_COHERENCE = "CROSS_CHAIN_COHERENCE"
    STABLECOIN_HEALTH = "STABLECOIN_HEALTH"
    MEV_EXPOSURE = "MEV_EXPOSURE"
    INSTITUTIONAL_BEHAVIORAL = "INSTITUTIONAL_BEHAVIORAL"
    REGULATORY_BEHAVIORAL = "REGULATORY_BEHAVIORAL"
    ECOSYSTEM_HEALTH = "ECOSYSTEM_HEALTH"
    BOOTSTRAP = "BOOTSTRAP"


def _bounded(value: float, low: float = 0.0, high: float = 1.0) -> float:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Formula inputs must be finite numbers.")
    return min(high, max(low, value))


def _finite_nonnegative(value: float, label: str) -> float:
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{label} must be a finite non-negative number.")
    return value


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def normalized_magnitude(usd_value: float, max_observed_90d: float) -> float:
    value = _finite_nonnegative(usd_value, "usd_value")
    maximum = _finite_nonnegative(max_observed_90d, "max_observed_90d")
    return _bounded(math.log10(value + 1) / math.log10(maximum + 1)) if maximum else 0.0


def behavioral_hash(event: Mapping[str, Any]) -> dict[str, str]:
    """L0.1. A dual digest following the PDF's construction, not a signature."""
    required = ("entity_id", "event_type", "magnitude_normalized", "context", "timestamp", "chain_id", "block_hash")
    missing = [key for key in required if key not in event]
    if missing:
        raise ValueError("Missing behavioral-hash fields: " + ", ".join(missing))
    if event["event_type"] not in ALL_EVENT_TYPES:
        raise ValueError("event_type must be one of the protocol's 20 types or the APP extensions.")
    normalized = dict(event)
    normalized["magnitude_normalized"] = _bounded(event["magnitude_normalized"])
    payload = canonical_json({key: normalized[key] for key in required})
    sense = hashlib.sha3_256(payload + b"\x00").digest()
    raw_anti = hashlib.sha3_256(payload + b"\xff").digest()
    antisense = bytes(a ^ (b ^ 0xff) for a, b in zip(raw_anti, sense))
    return {"sense": sense.hex(), "antisense": antisense.hex(), "payload_hash": hashlib.sha3_256(payload).hexdigest(), "security_note": "Deterministic integrity digest; not identity proof, a digital signature, or post-quantum security."}


def verify_behavioral_hash(event: Mapping[str, Any], signature: Mapping[str, str]) -> bool:
    expected = behavioral_hash(event)
    return signature.get("sense") == expected["sense"] and signature.get("antisense") == expected["antisense"]


def genomic_key_evolution(previous_key: str, behavioral_event: str, temporal_marker: str, context_vector: str) -> str:
    """LSS digest chain from the proposal; not a key agreement or signature."""
    payload = "|".join((previous_key, behavioral_event, temporal_marker, context_vector)).encode("utf-8")
    return hashlib.sha3_256(payload).hexdigest()


def complementary_strands(payload: str) -> dict[str, str]:
    """Use the native Rust core for the same stable digest shared with the Wasm SDK."""
    return rust_integrity.complementary_strands(payload.encode("utf-8"))


def combined_security_score(living_security: float, pqc_assessment: float, conventional_crypto_assessment: float) -> dict[str, Any]:
    return {"score": math.prod(_bounded(v) for v in (living_security, pqc_assessment, conventional_crypto_assessment)), "security_proof": False, "note": "Input assessments are not cryptographic proof; the source's ontological security claim is unverified."}


def entity_resolution_confidence(features: Mapping[str, float | None]) -> dict[str, Any]:
    """L0.2. Scores supplied evidence; never asserts common real-world identity.

    The source treats synchronized timing and behavioral-pattern evidence as
    threshold tests. When callers supply ``timing_correlation`` or
    ``behavioral_similarity``, those values are compared with the published
    thresholds before they contribute to the weighted confidence. Existing
    normalized feature names remain supported for callers that have already
    applied their own evidence gate.
    """
    weights = {"common_funding": .40, "synchronized_timing": .25, "shared_contract": .25, "behavior_match": .10}
    timing_threshold = .85
    similarity_threshold = .80
    confidence_threshold = .75
    present: dict[str, float] = {}
    threshold_checks: dict[str, Any] = {}
    for key, raw_value in features.items():
        if raw_value is None:
            continue
        if key == "timing_correlation":
            value = _bounded(raw_value)
            passed = value > timing_threshold
            threshold_checks["timing_correlation"] = {"value": value, "threshold": timing_threshold, "passed": passed}
            present["synchronized_timing"] = value if passed else 0.0
        elif key == "behavioral_similarity":
            value = _bounded(raw_value)
            passed = value > similarity_threshold
            threshold_checks["behavioral_similarity"] = {"value": value, "threshold": similarity_threshold, "passed": passed}
            present["behavior_match"] = value if passed else 0.0
        elif key in weights:
            present[key] = _bounded(raw_value)
    weight_sum = sum(weights[key] for key in present)
    # Spec denominator is Σweights over all four evidence types (= 1.0);
    # missing evidence contributes zero rather than being renormalized away.
    confidence = sum(weights[key] * value for key, value in present.items()) if present else None
    return {
        "confidence": confidence,
        "available_evidence": sorted(present),
        "normalized_weights": {k: weights[k] / weight_sum for k in present} if weight_sum else {},
        "threshold": confidence_threshold,
        "evidence_thresholds": {
            "timing_correlation": timing_threshold,
            "behavioral_similarity": similarity_threshold,
            "candidate_confidence": confidence_threshold,
        },
        "threshold_checks": threshold_checks,
        "beo_valid": confidence is not None and confidence > confidence_threshold,
        "candidate_only": confidence is not None and confidence > confidence_threshold,
        "identity_verified": False,
    }


def _frequency_set(values: Iterable[str] | Mapping[str, float]) -> set[str]:
    if isinstance(values, Mapping):
        result = set()
        for key, value in values.items():
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("Resonant-frequency strengths must be finite.")
            if number > 0:
                result.add(str(key))
        return result
    return {str(value) for value in values}


def resonance_communicates(freq_a: Iterable[str] | Mapping[str, float], freq_b: Iterable[str] | Mapping[str, float]) -> bool:
    """L0.3: two systems communicate when they share a positive resonant frequency."""
    return bool(_frequency_set(freq_a).intersection(_frequency_set(freq_b)))


def information_conservation(previous: float, consumed: float, transformed: float, delta_time: float | None = None) -> dict[str, float | bool | None]:
    previous = _finite_nonnegative(previous, "previous")
    consumed = _finite_nonnegative(consumed, "consumed")
    transformed = _finite_nonnegative(transformed, "transformed")
    total = previous + consumed - transformed
    elapsed = None if delta_time is None else _finite_nonnegative(delta_time, "delta_time")
    rate = total / elapsed if elapsed else None
    return {
        "total": total,
        "nonnegative": total >= 0,
        "transformed_nonnegative": transformed >= 0,
        # The source's explicit constraint is ΔI_transformed >= 0. This is an
        # arithmetic input check, not evidence that information is conserved.
        "constraint_satisfied": transformed >= 0,
        "delta_time": elapsed,
        "rate": rate,
        "rate_nonnegative": None if rate is None else rate >= 0,
    }


def signal_selection(information_gained: float, entropy_cost: float, threshold: float) -> dict[str, float | bool]:
    gained = _finite_nonnegative(information_gained, "information_gained")
    cost = _finite_nonnegative(entropy_cost, "entropy_cost")
    threshold = _finite_nonnegative(threshold, "threshold")
    ratio = gained / cost if cost else None
    return {"ratio": ratio, "threshold": threshold, "selected": bool(gained > 0 and (ratio is None or ratio > threshold)), "zero_entropy_cost": cost == 0}


def evolutionary_fitness(predictive_accuracy: float, information_efficiency: float, adaptation_speed: float, love: float) -> float:
    return math.prod(_bounded(x) for x in (predictive_accuracy, information_efficiency, adaptation_speed, love))


def shannon_entropy(values: Sequence[float], normalize: bool = True) -> float:
    counts = [_finite_nonnegative(v, "entropy value") for v in values]
    total = sum(counts)
    nonzero = [v / total for v in counts if v > 0] if total else []
    entropy = -sum(p * math.log2(p) for p in nonzero)
    max_entropy = math.log2(len(counts)) if len(counts) > 1 else 0.0
    return entropy / max_entropy if normalize and max_entropy else (0.0 if normalize else entropy)


def physical_richness(features: Mapping[str, float], weights: Mapping[str, float] | None = None) -> float:
    """L1.1: average the weighted active-feature entropies over N features."""
    if not features:
        raise ValueError("At least one measured physical feature is required.")
    active: dict[str, float] = {}
    for key, value in features.items():
        number = _finite_nonnegative(value, f"{key} entropy")
        if number > 1:
            raise ValueError(f"{key} entropy must be normalized to [0, 1].")
        active[key] = number
    w = {key: _finite_nonnegative((weights or {}).get(key, 1.0), "feature weight") for key in active}
    return math.fsum(active[key] * w[key] for key in active) / len(active)


def manipulation_fingerprints(observations: Mapping[str, float | int | bool | None]) -> dict[str, Any]:
    """L1.2. Thresholded research flags from explicitly supplied metrics."""
    o = observations
    results: list[dict[str, Any]] = []
    def add(name: str, trigger: bool, score: float, reason: str) -> None:
        computed = _bounded(score)
        if trigger and computed > 0:
            results.append({"type": name, "score": computed, "reason": reason})
    cyclic = float(o.get("cyclic_flow_ratio") or 0); counterparties = int(o.get("counterparty_count") or 0)
    add("WASH_TRADING", cyclic > .60 and counterparties < 5, .70 * cyclic, "cyclic ratio > .60 and counterparties < 5")
    sync = float(o.get("sync_buy_ratio") or 0); cluster = int(o.get("synchronized_beo_count") or 0)
    add("COORDINATED_PUMP", sync > .80 and cluster >= 3, .85 * sync, "synchronization > .80 across at least 3 candidate entities")
    deviation = float(o.get("reference_deviation") or 0); swap = bool(o.get("large_swap_within_10_blocks"))
    add("ORACLE_ATTACK_ATTEMPT", deviation > .15 and swap, 1.0, "reference deviation > 15% and large swap within 10 blocks")
    lp_share = float(o.get("top_5_lp_share") or 0); sources = int(o.get("lp_funding_source_count") or 0)
    concentration = _bounded(float(o.get("funding_concentration") if o.get("funding_concentration") is not None else lp_share))
    add("SYBIL_LIQUIDITY", lp_share > .80 and sources < 3, .60 * concentration, "top five LP share > 80% and fewer than 3 funding sources")
    hhi = float(o.get("vote_hhi") or 0); age = float(o.get("proposal_age_hours") or math.inf)
    add("GOVERNANCE_CAPTURE", hhi > 4000 and age < 48, .50 * (hhi - 2500) / 7500, "vote HHI > 4000 and proposal age < 48 hours")
    mev = float(o.get("mev_rate_30d") or 0); days = float(o.get("mev_sustained_days") or 0)
    add("MEV_EXTRACTION_SUSTAINED", mev > .005 and days > 7, .40 * (mev - .005) / .045, "MEV rate > 0.5% for more than 7 days")
    volume_entropy = float(o.get("volume_source_entropy") or 0); baseline = float(o.get("volume_entropy_baseline") or 0); spike = float(o.get("volume_spike_ratio") or 0); limit = float(o.get("volume_entropy_threshold") or .5)
    add("FAKE_VOLUME_PROTOCOL", volume_entropy < limit and spike > 10 and baseline > 0, .80 * (1 - volume_entropy / baseline) if baseline else 0, "low source entropy and volume spike > 10x")
    score = min(1.0, max((entry["score"] for entry in results), default=0.0))
    return {"score": score, "alerts": results, "adjusted_physical": None, "formula": "Phi_adj = Phi * (1 - MF_score)"}


def adjusted_physical(phi: float, mf_score: float) -> float:
    return _bounded(phi) * (1 - _bounded(mf_score))


def oracle_price_deviation(spot_price: float, reference_price: float) -> float:
    """L1.2 type 3: |P_spot - P_TRION| / P_TRION."""
    reference = _finite_nonnegative(reference_price, "reference_price")
    spot = _finite_nonnegative(spot_price, "spot_price")
    if reference == 0:
        raise ValueError("reference_price must be positive.")
    return abs(spot - reference) / reference


def cyclic_flow_ratio(funds_returning_to_origin: float, total_volume: float) -> float:
    """L1.2 type 1: returning funds divided by total volume."""
    returned = _finite_nonnegative(funds_returning_to_origin, "funds_returning_to_origin")
    volume = _finite_nonnegative(total_volume, "total_volume")
    if volume == 0:
        return 0.0 if returned == 0 else 1.0
    return returned / volume


def mev_extraction_rate(extracted_value: float, total_volume: float) -> float:
    """L1.2 type 6: 30-day extracted value divided by total volume."""
    extracted = _finite_nonnegative(extracted_value, "extracted_value")
    volume = _finite_nonnegative(total_volume, "total_volume")
    if volume == 0:
        return 0.0 if extracted == 0 else 1.0
    return extracted / volume


def sybil_lp_ratio(top_five_share: float, lp_beo_count: float) -> float:
    """L7.1: top-five LP share divided by the independent-provider baseline."""
    count = _finite_nonnegative(lp_beo_count, "lp_beo_count")
    share = _finite_nonnegative(top_five_share, "top_five_share")
    if count == 0:
        return 1.0
    return max(0.0, min(1.0, share / (count / 5.0)))


def temporal_coherence(
    plane_timestamps: Sequence[float],
    reference_time: float,
    ttl_min: float,
    tc_minimum: float | None = None,
) -> dict[str, Any]:
    ttl = _finite_nonnegative(ttl_min, "ttl_min")
    minimum = None if tc_minimum is None else _bounded(tc_minimum)
    if not plane_timestamps or ttl == 0:
        return {
            "value": 0.0,
            "valid": False if minimum is not None else None,
            "minimum": minimum,
            "threshold_configured": minimum is not None,
            "reason": "timestamps and positive minimum TTL required",
        }
    reference = float(reference_time)
    timestamps = [float(value) for value in plane_timestamps]
    if not math.isfinite(reference) or any(not math.isfinite(value) for value in timestamps):
        raise ValueError("plane and reference timestamps must be finite")
    deviation = max(abs(value - reference) for value in timestamps)
    value = _bounded(1 - deviation / ttl)
    return {
        "value": value,
        "valid": None if minimum is None else value > minimum,
        "minimum": minimum,
        "threshold_configured": minimum is not None,
        "max_deviation_seconds": deviation,
    }


def transduction_integrity(calibration: float, drift_correction: float, cross_verification: float) -> float:
    return math.prod(_bounded(v) for v in (calibration, drift_correction, cross_verification))


def akashic_depth(samples: Sequence[Mapping[str, float]]) -> float:
    """L2.1 trapezoidal approximation of the specified time integral."""
    if not samples:
        return 0.0
    ordered = sorted(samples, key=lambda x: float(x["time"]))
    areas = []
    for left, right in zip(ordered, ordered[1:]):
        rate0 = _finite_nonnegative(left["absorption"], "absorption") * (1 + _bounded(left["mental"])) * _bounded(left["coherence"])
        rate1 = _finite_nonnegative(right["absorption"], "absorption") * (1 + _bounded(right["mental"])) * _bounded(right["coherence"])
        dt = max(0.0, float(right["time"]) - float(left["time"]))
        areas.append((rate0 + rate1) * .5 * dt)
    return sum(areas)


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or not a:
        raise ValueError("Vectors must have the same non-zero length.")
    dot = sum(float(x) * float(y) for x, y in zip(a, b))
    na = math.sqrt(sum(float(x) ** 2 for x in a)); nb = math.sqrt(sum(float(y) ** 2 for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def _pearson(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or len(a) < 2:
        raise ValueError("Correlation requires two sequences of equal length with at least two values.")
    x = [float(value) for value in a]
    y = [float(value) for value in b]
    if any(not math.isfinite(value) for value in (*x, *y)):
        raise ValueError("Correlation inputs must be finite.")
    mean_x = math.fsum(x) / len(x)
    mean_y = math.fsum(y) / len(y)
    covariance = math.fsum((left - mean_x) * (right - mean_y) for left, right in zip(x, y))
    variance_x = math.fsum((value - mean_x) ** 2 for value in x)
    variance_y = math.fsum((value - mean_y) ** 2 for value in y)
    if variance_x <= 0 or variance_y <= 0:
        return 0.0
    return max(-1.0, min(1.0, covariance / math.sqrt(variance_x * variance_y)))


def genesis_confidence(depth: float, lam: float) -> float:
    return _bounded(1 - math.exp(-_finite_nonnegative(lam, "lambda") * _finite_nonnegative(depth, "depth")))


def genesis_blend(confidence: float, direct: float, archetype: float) -> float:
    c = _bounded(confidence)
    return c * float(direct) + (1 - c) * float(archetype)


def resurrection_score(dormancy_days: float, dormancy_type: str, weight_d: float, weight_c: float, similarity: float, weight_x: float, cross_chain_continuation: float) -> float:
    """L2.4: separate cross-chain weight w_x from continuation evidence g(C)."""
    if dormancy_type not in RESURRECTION_KAPPA:
        raise ValueError("Unknown dormancy type.")
    kappa = RESURRECTION_KAPPA[dormancy_type]
    return (
        _bounded(weight_d)
        * math.exp(-kappa * _finite_nonnegative(dormancy_days, "dormancy_days"))
        * _bounded(weight_c)
        * _bounded(similarity)
        * _bounded(weight_x)
        * _bounded(cross_chain_continuation)
    )


def resurrection_classification(
    similarity: float,
    hostile_signature: bool = False,
    confidence: float | None = None,
) -> dict[str, Any]:
    """Classify a resurrection candidate using proposed, explicit thresholds.

    The source lists the four outcome labels but does not publish numeric
    boundaries. These boundaries are a local research convention, not a
    verified identity judgment.
    """
    similarity = _bounded(similarity)
    confidence_value = None if confidence is None else _bounded(confidence)
    if hostile_signature:
        classification = "HOSTILE_TAKEOVER"
    elif confidence_value is not None and confidence_value < .25:
        classification = "ZOMBIE"
    elif similarity >= .75:
        classification = "GENUINE_CONTINUATION"
    elif similarity < .25:
        classification = "ZOMBIE"
    else:
        classification = "NEW_ENTITY_OLD_SHELL"
    return {
        "classification": classification,
        "similarity": similarity,
        "confidence": confidence_value,
        "classification_thresholds_proposed": True,
        "thresholds": {
            "genuine_continuation_similarity": .75,
            "new_entity_similarity": .25,
            "zombie_confidence": .25,
        },
        "identity_verified": False,
        "research_candidate": True,
    }


def genesis_archetype_valuation(
    similarities: Sequence[float],
    archetype_values: Sequence[float],
) -> dict[str, Any]:
    """L2.3 / Part 7: similarity-weighted archetype valuation.

    V_genesis = Σ sim(G, A_k) · V_k(stage=0) / Σ sim(G, A_k)
    """
    if not similarities or len(similarities) != len(archetype_values):
        raise ValueError("similarities and archetype_values must be non-empty and equal in length.")
    sims = []
    for value in similarities:
        number = float(value)
        if not math.isfinite(number) or not -1.0 <= number <= 1.0:
            raise ValueError("similarities must be finite cosine values in [-1, 1].")
        sims.append(number)
    values = [float(value) for value in archetype_values]
    if any(not math.isfinite(value) for value in values):
        raise ValueError("archetype_values must be finite numbers.")
    total = math.fsum(sims)
    if total <= 0:
        return {
            "value": None,
            "status": "unavailable_all_similarities_zero",
            "matched_count": len(sims),
            "research_candidate": True,
        }
    weights = [value / total for value in sims]
    return {
        "value": math.fsum(weight * value for weight, value in zip(weights, values)),
        "status": "research_candidate",
        "matched_count": len(sims),
        "normalized_weights": weights,
        "research_candidate": True,
        "note": "Archetype values are caller-supplied observations; this is not a market price or verified valuation.",
    }


def empirical_convergence_floor(errors: Sequence[float]) -> dict[str, float | int | None]:
    """Empirical MAE only; does not claim the PDF's asymptotic theorem."""
    clean = [abs(float(x)) for x in errors if math.isfinite(float(x))]
    return {"mean_absolute_error": sum(clean) / len(clean) if clean else None, "sample_count": len(clean), "theorem_proven": False}


def fork_resolution(
    cc_a: float,
    cc_b: float,
    inherited_depth: float,
    dominance_ratio: float = 1.5,
    confidence_discount: float = 1.0,
    materiality_floor: float = .25,
) -> dict[str, Any]:
    a, b = _bounded(cc_a), _bounded(cc_b)
    depth = _finite_nonnegative(inherited_depth, "inherited_depth")
    discount = _bounded(confidence_discount)
    floor = _bounded(materiality_floor)
    # "CC_A >> CC_B" needs both a ratio and a material share gap; a 1% vs 0%
    # split is not dominance. The floor is a documented local convention.
    dominance_a = a > b * dominance_ratio and (a - b) >= floor
    dominance_b = b > a * dominance_ratio and (b - a) >= floor
    signal_fields = {
        "signal_type": "FORK_DIVERGENCE",
        "fork_divergence_signal": "emitted_on_both_branches_local_candidate",
        "materiality_floor": floor,
    }
    if dominance_a:
        return {
            "branch_a_depth": depth,
            "branch_b_depth": depth * (1 - a) * discount,
            "confidence_discount": discount,
            "divergence_flag": False,
            **signal_fields,
        }
    if dominance_b:
        return {
            "branch_a_depth": depth * (1 - b) * discount,
            "branch_b_depth": depth,
            "confidence_discount": discount,
            "divergence_flag": False,
            **signal_fields,
        }
    return {
        "branch_a_depth": depth * .5 * discount,
        "branch_b_depth": depth * .5 * discount,
        "confidence_discount": discount,
        "divergence_flag": True,
        **signal_fields,
    }


def kl_divergence(observed: Sequence[float], expected: Sequence[float]) -> float:
    if len(observed) != len(expected) or not observed:
        raise ValueError("Distributions must have matching non-zero lengths.")
    p = [_finite_nonnegative(v, "observed probability") for v in observed]
    q = [_finite_nonnegative(v, "expected probability") for v in expected]
    p_total, q_total = math.fsum(p), math.fsum(q)
    if not math.isfinite(p_total) or not math.isfinite(q_total) or p_total <= 0 or q_total <= 0:
        raise ValueError("Distributions must have positive mass.")
    p = [value / p_total for value in p]
    q = [value / q_total for value in q]
    if any(observed_mass > 0 and expected_mass == 0 for observed_mass, expected_mass in zip(p, q)):
        raise ValueError("KL divergence is infinite when observed probability has zero expected support.")
    return math.fsum(observed_mass * math.log(observed_mass / expected_mass)
                     for observed_mass, expected_mass in zip(p, q) if observed_mass > 0)


def trajectory_anomaly(
    actual: Sequence[float],
    expected: Sequence[float],
    baseline_mean: float,
    baseline_stddev: float,
    sigma_threshold: float = 2.0,
) -> dict[str, Any]:
    """L2.7 candidate metric; no automatic invalidation or manipulation finding."""
    mean = _finite_nonnegative(baseline_mean, "baseline_mean")
    stddev = _finite_nonnegative(baseline_stddev, "baseline_stddev")
    sigma = float(sigma_threshold)
    if not math.isfinite(sigma) or sigma < 2.0:
        raise ValueError("sigma_threshold must be finite and at least 2.0.")
    threshold = mean + sigma * stddev
    if not math.isfinite(threshold):
        raise ValueError("The anomaly threshold must be finite.")
    try:
        divergence = kl_divergence(actual, expected)
        infinite = False
    except ValueError as exc:
        if "infinite when observed probability has zero expected support" not in str(exc):
            raise
        divergence = None
        infinite = True
    candidate = infinite or divergence > threshold
    return {
        "kl_divergence": divergence,
        "divergence_infinite": infinite,
        "baseline_mean": mean,
        "baseline_stddev": stddev,
        "sigma_threshold": sigma,
        "threshold": threshold,
        "anomaly_candidate": candidate,
        "genesis_invalidated": False,
        "manipulation_alert_raised": False,
        "genesis_confidence_locked": False,
        "human_review_required": candidate,
        "status": "research_candidate",
        "note": "A candidate metric only. Matched-archetype history, validated baselines, and review governance are not configured.",
    }


def mental_confidence(interval_width: float, baseline_width: float) -> float:
    base = _finite_nonnegative(baseline_width, "baseline_width")
    width = _finite_nonnegative(interval_width, "interval_width")
    return _bounded(1 - width / base) if base else 0.0


def anima_score(pattern_coherence_ratio: float, historical_accuracy: float, cross_source_agreement: float) -> dict[str, Any]:
    ha, ca = _bounded(historical_accuracy), _bounded(cross_source_agreement)
    score = _bounded(pattern_coherence_ratio) * ha * ca
    return {"score": score if ha >= .60 else 0.0, "flagged": ha < .70, "disabled": ha < .60, "probability_distribution_only": True}


def source_credibility_update(
    prior: float,
    elapsed_days: float,
    verification_events: Sequence[float],
    beta_update: float,
    alpha_decay: float = .99,
) -> float:
    """L3.4: decay prior credibility daily, then apply weighted event deltas."""
    if isinstance(verification_events, (str, bytes)):
        raise ValueError("verification_events must be a sequence of signed numeric deltas.")
    events = [float(event) for event in verification_events]
    if any(not math.isfinite(event) for event in events):
        raise ValueError("verification event deltas must be finite.")
    decay = _bounded(alpha_decay)
    beta = _finite_nonnegative(beta_update, "beta_update")
    elapsed = _finite_nonnegative(elapsed_days, "elapsed_days")
    decayed = _bounded(prior) * decay ** elapsed
    return _bounded(decayed + math.fsum(events) * beta)


def anima_reflexivity_adjustment(score: float, reflexivity: float, beta: float) -> float:
    return _bounded(score) * (1 - _bounded(beta) * _bounded(reflexivity))


def manifestation_gap(predicted_timestamp: float, observed_timestamp: float) -> float:
    """L3.5 signed timing error in seconds: predicted timestamp minus observed."""
    predicted = float(predicted_timestamp)
    observed = float(observed_timestamp)
    if not math.isfinite(predicted) or not math.isfinite(observed):
        raise ValueError("timestamps must be finite numbers")
    gap = predicted - observed
    if not math.isfinite(gap):
        raise ValueError("manifestation gap must be finite")
    return gap


def manifestation_gap_rolling(gaps: Sequence[float]) -> dict[str, Any]:
    """L3.5: rolling mean of signed manifestation gaps used to recalibrate timing."""
    if isinstance(gaps, (str, bytes)):
        raise ValueError("gaps must be a sequence of signed seconds.")
    values = [float(value) for value in gaps]
    if any(not math.isfinite(value) for value in values):
        raise ValueError("gaps must contain finite numbers.")
    mean = math.fsum(values) / len(values) if values else None
    return {
        "rolling_mean_seconds": mean,
        "sample_count": len(values),
        "bias": "early" if mean is not None and mean > 0 else "late" if mean is not None and mean < 0 else "none" if mean == 0 else "unavailable",
        "calibrated": False,
        "note": "A local rolling mean only; it is not a validated timing model.",
    }


def reflexivity_assessment(
    score: float,
    reflexivity: float,
    beta: float,
    theta_reflexivity: float = .5,
) -> dict[str, Any]:
    """L3.5: dampen ANIMA and raise the proposed reflexivity warning."""
    r = _bounded(reflexivity)
    theta = _bounded(theta_reflexivity)
    adjusted = anima_reflexivity_adjustment(score, r, beta)
    flagged = r > theta
    return {
        "adjusted_score": adjusted,
        "reflexivity": r,
        "beta": _bounded(beta),
        "theta_reflexivity": theta,
        "reflexivity_flag": flagged,
        "formula_adjustment_applied": r > 0,
        "warning": "This signal type may partially self-fulfil." if flagged else None,
        "research_candidate": True,
    }


def silence_signal(
    threshold: float,
    coherence: float,
    coherence_history: Sequence[float] | None = None,
    timestamps: Sequence[float] | None = None,
    limiting_plane: str | None = None,
) -> dict[str, Any]:
    """L5.4 structured silence: gap, limiting plane, coherence trend and ETA.

    The PDF requires the silence payload to carry the threshold gap, the
    limiting plane, the coherence trend and an estimated time to threshold.
    Trend and ETA require caller-supplied history; they remain ``unknown`` and
    ``null`` otherwise rather than being guessed.
    """
    theta = _bounded(threshold)
    current = _bounded(coherence)
    gap = theta - current
    trend = "unknown"
    slope = None
    eta_seconds = None
    eta_samples = None
    basis = "no_coherence_history"
    if coherence_history is not None:
        if isinstance(coherence_history, (str, bytes)):
            raise ValueError("coherence_history must be a sequence of finite values.")
        history = [float(value) for value in coherence_history]
        if any(not math.isfinite(value) for value in history):
            raise ValueError("coherence_history must contain finite values.")
        if len(history) >= 2:
            if timestamps is not None:
                if isinstance(timestamps, (str, bytes)):
                    raise ValueError("timestamps must be a sequence of finite values.")
                times = [float(value) for value in timestamps]
                if len(times) != len(history) or any(not math.isfinite(value) for value in times):
                    raise ValueError("timestamps must be finite and match coherence_history length.")
                if any(right <= left for left, right in zip(times, times[1:])):
                    raise ValueError("timestamps must be strictly increasing.")
                delta = times[-1] - times[-2]
                change = history[-1] - history[-2]
                slope = change / delta if delta else None
                basis = "last_two_observations_with_caller_timestamps"
                if slope is not None and slope > 0:
                    eta_seconds = gap / slope if gap > 0 else 0.0
            else:
                change = history[-1] - history[-2]
                slope = change
                basis = "last_two_observations_in_sample_steps"
                if slope > 0:
                    eta_samples = gap / slope if gap > 0 else 0.0
            if slope is not None:
                trend = "rising" if slope > 0 else "falling" if slope < 0 else "flat"
    if gap <= 0:
        eta_seconds = 0.0 if slope is None or slope > 0 else eta_seconds
        eta_samples = 0.0 if slope is None or slope > 0 else eta_samples
    return {
        "signal_type": "VALUATION" if current >= theta else "SILENCE",
        "threshold": theta,
        "coherence": current,
        "gap": gap,
        "limiting_plane": limiting_plane,
        "trend": trend,
        "slope": slope,
        "eta_seconds": eta_seconds,
        "eta_samples": eta_samples,
        "eta_basis": basis,
        "eta_within_current_trend": eta_seconds is not None or eta_samples is not None,
        "structured_silence": current < theta,
        "candidate_only": True,
        "note": "Trend and ETA are caller-history arithmetic, not a validated forecast.",
    }


def pattern_coherence_ratio(pattern_coherences: Sequence[float], theta_pcr: float) -> float:
    """L3.3: share of tracked patterns whose coherence exceeds θ_PCR."""
    if not pattern_coherences:
        raise ValueError("At least one tracked pattern coherence is required.")
    threshold = _bounded(theta_pcr)
    values = [_bounded(value) for value in pattern_coherences]
    return sum(value > threshold for value in values) / len(values)


def _correlation_diversity(correlation: float) -> float:
    value = float(correlation)
    if not math.isfinite(value) or not -1 <= value <= 1:
        raise ValueError("correlations_to_median values must be within [-1, 1].")
    return 1 - value


def _hhi(weights: Sequence[float]) -> float | None:
    total = math.fsum(weights)
    if not weights or total <= 0:
        return None
    return math.fsum((weight / total) ** 2 for weight in weights) * 10000


def validator_diversity(
    stake_shares: Sequence[float],
    correlations_to_median: Sequence[float] | None = None,
) -> dict[str, Any]:
    stakes = [_finite_nonnegative(value, "stake") for value in stake_shares]
    raw_hhi = _hhi(stakes)
    if correlations_to_median is None:
        return {
            "hhi": raw_hhi,
            "raw_stake_hhi": raw_hhi,
            "effective_stake": None,
            "diversity": None,
            "hhi_basis": "stake_only_proxy_correlations_unavailable",
            "effective_hhi_available": False,
        }
    if len(stakes) != len(correlations_to_median):
        raise ValueError("Each validator requires a matching correlation-to-median value.")
    effective = [stake * _correlation_diversity(correlation) for stake, correlation in zip(stakes, correlations_to_median)]
    effective_hhi = _hhi(effective)
    return {
        "hhi": effective_hhi,
        "raw_stake_hhi": raw_hhi,
        "effective_stake": math.fsum(effective),
        "diversity": _bounded(1 - effective_hhi / 10000) if effective_hhi is not None else None,
        "hhi_basis": "diversity_weighted_effective_stake",
        "effective_hhi_available": effective_hhi is not None,
    }


def diversity_weighted_consensus(predictions: Sequence[float], stake_shares: Sequence[float], correlations_to_median: Sequence[float], agreement_window: float = .05) -> dict[str, Any]:
    if not (len(predictions) == len(stake_shares) == len(correlations_to_median)) or not predictions:
        raise ValueError("Each validator requires prediction, stake and correlation evidence.")
    diversities = [_correlation_diversity(c) for c in correlations_to_median]
    weights = [_finite_nonnegative(s, "stake") * d for s, d in zip(stake_shares, diversities)]
    total = sum(weights)
    consensus = sum(float(p) * w for p, w in zip(predictions, weights)) / total if total else None
    agreements = sum(w for p, w in zip(predictions, weights) if consensus is not None and abs(float(p) - consensus) <= agreement_window)
    concentration = validator_diversity(stake_shares, correlations_to_median)
    return {"consensus": consensus, "agreement_ratio": agreements / total if total else 0.0, "validator_hhi": concentration["hhi"], "raw_stake_hhi": concentration["raw_stake_hhi"], "validator_hhi_basis": concentration["hhi_basis"], "validator_count": len(predictions), "verified_bft": False}


def diversity_weighted_bft(predictions: Sequence[float], stake_shares: Sequence[float], correlations_to_median: Sequence[float], reference_value: float, delta_base: float, volatility: float) -> dict[str, Any]:
    """Compute the stated weighted in-window stake share; does not run BFT."""
    if not (len(predictions) == len(stake_shares) == len(correlations_to_median)) or not predictions:
        raise ValueError("Each validator needs prediction, stake and correlation inputs.")
    window = _finite_nonnegative(delta_base, "delta_base") * (1 + _bounded(volatility))
    weights = [_finite_nonnegative(stake, "stake") * _correlation_diversity(corr) for stake, corr in zip(stake_shares, correlations_to_median)]
    total = sum(weights)
    agreed = sum(weight for value, weight in zip(predictions, weights) if abs(float(value) - float(reference_value)) <= window)
    concentration = validator_diversity(stake_shares, correlations_to_median)
    return {"consensus_score": agreed / total if total else 0.0, "dynamic_window": window, "effective_stake": total, "hhi": concentration["hhi"], "raw_stake_hhi": concentration["raw_stake_hhi"], "hhi_basis": concentration["hhi_basis"], "bft_live": False}


def validator_slash_amount(condition: str, stake: float, below_threshold_days: float = 0.0, uptime_shortfall_days: float = 0.0) -> dict[str, Any]:
    rates = {"COORDINATED_ATTACK_CONFIRMED": .50, "HARDWARE_SECURITY_FAILURE": .10, "SYBIL_CLUSTER_CONFIRMED": .25}
    stake_value = _finite_nonnegative(stake, "stake")
    if condition == "SUSTAINED_LOW_ACCURACY":
        days_below = _finite_nonnegative(below_threshold_days, "below_threshold_days")
        windows = math.ceil(days_below / 30) if days_below > 0 else 0
        rate = min(1.0, .03 * windows)
    elif condition == "UPTIME_FAILURE":
        rate = min(1.0, .001 * _finite_nonnegative(uptime_shortfall_days, "uptime_shortfall_days"))
    else:
        if condition not in rates:
            raise ValueError("Unknown proposed slash condition.")
        rate = rates[condition]
    return {"proposed_rate": rate, "proposed_amount": stake_value * rate, "challenge_window_hours": 72, "automatic_slashing_active": False}


def validator_reward(
    base_reward: float,
    accuracy_factor: float,
    diversity: float,
    uptime_factor: float,
    slashing_penalty: float = 0.0,
    gamma_diversity: float = .50,
) -> dict[str, Any]:
    """Part 9.3: base × accuracy × diversity bonus × uptime × (1 - penalty)."""
    base = _finite_nonnegative(base_reward, "base_reward")
    gamma = _finite_nonnegative(gamma_diversity, "gamma_diversity")
    diversity_number = float(diversity)
    if not math.isfinite(diversity_number) or not 0.0 <= diversity_number <= 2.0:
        raise ValueError("diversity (1 - correlation) must be finite and within [0, 2].")
    diversity_value = diversity_number
    diversity_factor = 1 + gamma * diversity_value
    reward = (
        base
        * _bounded(accuracy_factor)
        * diversity_factor
        * _bounded(uptime_factor)
        * (1 - _bounded(slashing_penalty))
    )
    return {
        "reward": reward,
        "diversity_factor": diversity_factor,
        "gamma_diversity": gamma,
        "settlement": False,
        "note": "Proposed validator arithmetic only; no staking or payment is active.",
    }


def dispute_outcome(
    slash_amount: float,
    challenge_bond: float,
    upheld: bool,
    challenger_reward_rate: float = .10,
) -> dict[str, Any]:
    """L4.9 steps 5-6: arithmetic for an upheld or rejected challenge."""
    if not isinstance(upheld, bool):
        raise ValueError("upheld must be a boolean.")
    slash = _finite_nonnegative(slash_amount, "slash_amount")
    bond = _finite_nonnegative(challenge_bond, "challenge_bond")
    rate = _bounded(challenger_reward_rate)
    if upheld:
        return {
            "upheld": True,
            "validator_slashed": 0.0,
            "slashing_reversed": True,
            "bond_returned": bond,
            "bond_forfeited": 0.0,
            "challenger_reward": slash * rate,
            "challenger_reward_funded": False,
            "challenger_reward_basis": "unfunded_local_convention_no_debit_in_calculator",
            "challenge_window_hours": 72,
            "review_panel": "3_independent_validators+1_human_oversight_council",
            "logged_in_akashic": False,
            "automatic_settlement_active": False,
        }
    return {
        "upheld": False,
        "validator_slashed": slash,
        "slashing_reversed": False,
        "bond_returned": 0.0,
        "bond_forfeited": bond,
        "challenger_reward": 0.0,
        "challenger_reward_funded": False,
        "challenge_window_hours": 72,
        "review_panel": "3_independent_validators+1_human_oversight_council",
        "logged_in_akashic": False,
        "automatic_settlement_active": False,
    }


def information_ledger(bh_generated: float, anima_absorbed: float, signal_emitted: float, information_lost: float) -> dict[str, Any]:
    values = [_finite_nonnegative(x, "information ledger component") for x in (bh_generated, anima_absorbed, signal_emitted, information_lost)]
    total = values[0] + values[1] - values[2] - values[3]
    return {"information_balance": total, "nonnegative": total >= 0, "conservation_verified": False}


def anima_probability_distribution(
    probabilities: Mapping[str, float],
    outcome_values: Mapping[str, float] | None = None,
    ci95: Sequence[float] | None = None,
    calibration: float | None = None,
) -> dict[str, Any]:
    """Build ANIMA's distribution-only output without claiming calibration."""
    if not probabilities:
        raise ValueError("At least one outcome probability is required.")
    values = {str(key): _finite_nonnegative(value, "probability") for key, value in probabilities.items()}
    total = math.fsum(values.values())
    if total <= 0:
        raise ValueError("Probability mass must be positive.")
    if abs(total - 1.0) > 1e-6:
        raise ValueError("Probabilities must sum to 1; inputs are not silently renormalized.")
    normalized = dict(values)
    mean = None
    std_dev = None
    interval = None
    mean_status = "unavailable_outcome_values_not_supplied"
    interval_status = "unavailable_outcome_values_not_supplied"
    if outcome_values is not None:
        numeric_values = {str(key): float(value) for key, value in outcome_values.items()}
        if set(numeric_values) != set(normalized):
            raise ValueError("outcome_values must provide one numeric value for each probability label.")
        if any(not math.isfinite(value) for value in numeric_values.values()):
            raise ValueError("outcome_values must be finite numbers.")
        mean = math.fsum(normalized[key] * numeric_values[key] for key in normalized)
        variance = math.fsum(
            normalized[key] * (numeric_values[key] - mean) ** 2
            for key in normalized
        )
        std_dev = math.sqrt(max(0.0, variance))
        ordered = sorted((numeric_values[key], mass) for key, mass in normalized.items())

        def quantile(probability: float) -> float:
            cumulative = 0.0
            for value, mass in ordered:
                cumulative = math.fsum((cumulative, mass))
                if cumulative + 1e-15 >= probability:
                    return value
            return ordered[-1][0]

        interval = [quantile(.025), quantile(.975)]
        mean_status = "computed_from_caller_supplied_numeric_outcomes"
        interval_status = "predictive_interval_unvalidated_not_empirical_confidence"
    if ci95 is not None:
        if len(ci95) != 2 or not all(math.isfinite(float(bound)) for bound in ci95) or float(ci95[0]) > float(ci95[1]):
            raise ValueError("ci95 must contain two finite bounds in ascending order.")
        interval = [float(ci95[0]), float(ci95[1])]
        interval_status = "caller_supplied_unvalidated"
    calibration_value = None if calibration is None else _bounded(calibration)
    missing_fields = [
        field for field, value in (("mean", mean), ("std_dev", std_dev), ("ci95", interval), ("calibration", calibration_value))
        if value is None
    ]
    return {
        "type": "PROBABILITY_DISTRIBUTION",
        "probabilities": normalized,
        "sum": 1.0,
        "mean": mean,
        "std_dev": std_dev,
        "ci95": interval,
        "calibration": calibration_value,
        "calibrated": False,
        "full_signal_ready": False,
        "missing_required_fields": missing_fields,
        "metadata_status": {
            "mean": mean_status,
            "std_dev": mean_status,
            "ci95": interval_status,
            "calibration": "caller_supplied_unvalidated" if calibration_value is not None else "unavailable_no_rolling_outcomes",
        },
    }


def dynamic_threshold(volatility: float, minimum: float = .55, maximum: float = .92) -> float:
    low, high = _bounded(minimum), _bounded(maximum)
    if low > high:
        raise ValueError("minimum threshold cannot exceed maximum")
    return low + _bounded(volatility) * (high - low)


def observer_adjustment(score: float, observer_effect: float) -> float:
    return _bounded(score) * (1 - _bounded(observer_effect))


def moat_value(factors: Mapping[str, float], elapsed_years: float) -> dict[str, Any]:
    required = ("depth", "quality", "regulatory", "cross_chain", "falsification", "network")
    if any(key not in factors for key in required):
        raise ValueError("All six moat factors are required.")
    moat = math.prod(_bounded(factors[key]) for key in required)
    exponent = moat * _finite_nonnegative(elapsed_years, "elapsed_years")
    return {"moat_factor": moat, "elapsed_years": elapsed_years, "multiplier": math.exp(min(exponent, 12)), "capped_for_numeric_safety": exponent > 12, "empirically_validated": False}


def master_equation(
    planes: Mapping[str, float],
    weights: Mapping[str, float] | None = None,
    weights_profile: str = "balanced",
    asset_type: str | None = None,
    threshold: float = .55,
    threshold_volatility: float | None = None,
    signal_value: float | None = None,
    ci95: Sequence[float] | None = None,
    moat_factors: Mapping[str, float] | None = None,
    elapsed_years: float | None = None,
    entity_id: str = "",
    provenance: Sequence[str] = (),
    depth: float | None = None,
    observer_effect: float | None = None,
    genesis_conf: float | None = None,
    ttl_seconds: int = 300,
    validator_stakes: Sequence[float] = (),
    timestamp: float | None = None,
    plane_timestamps: Mapping[str, float] | None = None,
    temporal_ttl_min_seconds: float | None = None,
    derivation_entropy: float | None = None,
    bootstrap_phase: bool | None = None,
    reflexivity_flag: bool | None = None,
    security_generation: int | None = None,
    validator_correlations_to_median: Sequence[float] | None = None,
    coherence_history: Sequence[float] | None = None,
) -> dict[str, Any]:
    """L5.4. Calculate a research candidate without inventing signal metadata."""
    now = float(timestamp if timestamp is not None else time.time())
    if not math.isfinite(now):
        raise ValueError("timestamp must be finite")
    if weights is not None:
        selected = dict(weights)
        profile_name = "custom"
    elif asset_type is not None:
        if asset_type not in ASSET_WEIGHTS:
            raise ValueError("Unknown asset_type weight profile.")
        selected = dict(ASSET_WEIGHTS[asset_type])
        profile_name = asset_type
    else:
        if weights_profile not in WEIGHT_PROFILES:
            raise ValueError("Unknown weights_profile.")
        selected = dict(WEIGHT_PROFILES[weights_profile])
        profile_name = weights_profile
    if any(key not in selected for key in PLANE_NAMES):
        raise ValueError("Exactly five plane weights that sum to 1 are required.")
    selected = {key: _finite_nonnegative(selected[key], f"{key} weight") for key in PLANE_NAMES}
    if abs(sum(selected.values()) - 1) > 1e-8:
        raise ValueError("Exactly five plane weights that sum to 1 are required.")

    missing = [key for key in PLANE_NAMES if planes.get(key) is None]
    normalized = {key: _bounded(planes[key]) for key in PLANE_NAMES if key in planes and planes[key] is not None}
    observer_value = None if observer_effect is None else _bounded(observer_effect)
    scores = {
        key: observer_adjustment(value, observer_value)
        if key == "mental" and observer_value is not None
        else value
        for key, value in normalized.items()
    }
    threshold_value = dynamic_threshold(threshold_volatility) if threshold_volatility is not None else _bounded(threshold)
    ttl_value = int(_finite_nonnegative(ttl_seconds, "ttl_seconds"))
    if ttl_value < 1:
        raise ValueError("ttl_seconds must be positive")
    signal_input = None if signal_value is None else float(signal_value)
    if signal_input is not None and not math.isfinite(signal_input):
        raise ValueError("signal_value must be finite")
    interval = None
    if ci95 is not None:
        if len(ci95) != 2 or not all(math.isfinite(float(v)) for v in ci95) or float(ci95[0]) > float(ci95[1]):
            raise ValueError("ci95 must contain two finite bounds in ascending order.")
        interval = [float(ci95[0]), float(ci95[1])]
    depth_value = None if depth is None else _finite_nonnegative(depth, "depth")
    genesis_value = None if genesis_conf is None else _bounded(genesis_conf)
    entropy_value = None if derivation_entropy is None else _finite_nonnegative(derivation_entropy, "derivation_entropy")
    if bootstrap_phase is not None and not isinstance(bootstrap_phase, bool):
        raise ValueError("bootstrap_phase must be a boolean when supplied")
    if reflexivity_flag is not None and not isinstance(reflexivity_flag, bool):
        raise ValueError("reflexivity_flag must be a boolean when supplied")
    generation_value = None
    if security_generation is not None:
        if isinstance(security_generation, bool) or not isinstance(security_generation, int) or not 0 <= security_generation <= 0xFFFFFFFF:
            raise ValueError("security_generation must be a uint32 when supplied")
        generation_value = security_generation

    tc_value = None
    tc_status = "unavailable_plane_timestamps_not_supplied"
    if plane_timestamps is not None:
        missing_timestamps = [key for key in PLANE_NAMES if plane_timestamps.get(key) is None]
        if missing_timestamps:
            tc_status = "unavailable_missing_plane_timestamps"
        elif temporal_ttl_min_seconds is None:
            tc_status = "unavailable_temporal_ttl_not_supplied"
        else:
            tc = temporal_coherence(
                [float(plane_timestamps[key]) for key in PLANE_NAMES],
                now,
                temporal_ttl_min_seconds,
            )
            tc_value = tc["value"]
            tc_status = "computed_from_caller_supplied_timestamps"

    metadata_status = {
        "confidence_interval": "caller_supplied_unvalidated" if interval is not None else "unavailable_not_supplied",
        "temporal_coherence": tc_status,
        "derivation_entropy": "caller_supplied_unvalidated" if entropy_value is not None else "unavailable_not_supplied",
        "akashic_depth": "caller_supplied_unvalidated" if depth_value is not None else "unavailable_no_history_store",
        "observer_effect": "caller_supplied_unvalidated" if observer_value is not None else "unavailable_not_measured",
        "bootstrap_phase": "caller_supplied_unvalidated" if bootstrap_phase is not None else "unavailable_not_initialized",
        "conf_genesis": "caller_supplied_unvalidated" if genesis_value is not None else "unavailable_no_genesis_history",
        "reflexivity_flag": "caller_supplied_unvalidated" if reflexivity_flag is not None else "unavailable_no_rolling_history",
        "security_generation": "caller_supplied_unvalidated" if generation_value is not None else "unavailable_no_key_lifecycle",
        "validator_set": "caller_supplied_unvalidated" if validator_stakes else "unavailable_no_validator_network",
        "validator_hhi": "caller_supplied_unvalidated" if validator_stakes and validator_correlations_to_median is not None else "unavailable_correlations_not_supplied",
        "coherence_trend": "caller_supplied_unvalidated" if coherence_history is not None else "unavailable_no_coherence_history",
        "clock": "local_system_clock_unverified",
    }
    if missing:
        return {
            "status": "incomplete_research_candidate",
            "ready": False,
            "threshold_met": False,
            "reason": "missing_planes",
            "missing_planes": missing,
            "coherence": None,
            "threshold": threshold_value,
            "margin": None,
            "limiting_plane": missing[0],
            "plane_breakdown": {**scores, **{key: None for key in missing}, "limiting_plane": missing[0]},
            "signal_type": None,
            "signal_value": None,
            "confidence_interval": interval,
            "metadata_status": metadata_status,
            "provenance": list(provenance),
            "candidate_only": True,
            "full_signal_ready": False,
        }

    coherence = math.fsum(selected[key] * scores[key] for key in PLANE_NAMES)
    limiting = min(scores, key=scores.get)
    threshold_met = coherence >= threshold_value
    signal_type = SignalType.VALUATION.value if threshold_met else SignalType.SILENCE.value
    emitted_candidate_value = signal_input if threshold_met else None
    stake_meta = validator_diversity(validator_stakes, validator_correlations_to_median) if validator_stakes else None
    payload = {
        "type": signal_type,
        "entity": entity_id,
        "value": emitted_candidate_value,
        "coherence": coherence,
        "time": now,
        "provenance": list(provenance),
    }
    dual = complementary_strands(canonical_json(payload).decode("utf-8"))
    moat = moat_value(moat_factors, elapsed_years) if moat_factors is not None and elapsed_years is not None else None
    compounded_value = (
        signal_input * moat["multiplier"]
        if threshold_met and signal_input is not None and moat is not None
        else 0.0 if not threshold_met else None
    )
    return {
        "status": "research_candidate",
        "ready": False,
        "threshold_met": threshold_met,
        "candidate_only": True,
        "full_signal_ready": False,
        "signal_id": hashlib.sha3_256(canonical_json(payload)).hexdigest(),
        "signal_type": signal_type,
        "entity_id": entity_id,
        "signal_value": emitted_candidate_value,
        "confidence_interval": interval,
        "coherence": coherence,
        "threshold": threshold_value,
        "margin": coherence - threshold_value,
        "compounded_value": compounded_value,
        "moat": moat,
        "weights_profile": profile_name,
        "plane_breakdown": {**scores, "limiting_plane": limiting},
        "temporal_coherence": tc_value,
        "entropy": entropy_value,
        "akashic_depth": depth_value,
        "observer_effect": observer_value,
        "bootstrap_phase": bootstrap_phase,
        "conf_genesis": genesis_value,
        "reflexivity_flag": reflexivity_flag,
        "candidate_integrity_digest": {"sense": dual["sense"], "antisense": dual["antisense"]},
        "genomic_signature": dual["sense"] + dual["antisense"],
        "integrity_only": True,
        "immune_clearance": False,
        "security_generation": generation_value,
        "provenance": list(provenance),
        "validator_count": len(validator_stakes),
        "validator_hhi": stake_meta["hhi"] if stake_meta and validator_correlations_to_median is not None else None,
        "validator_stake_hhi": stake_meta["raw_stake_hhi"] if stake_meta else None,
        "validator_hhi_basis": stake_meta["hhi_basis"] if stake_meta else "unavailable_no_validator_network",
        "timestamp": int(now),
        "ttl": ttl_value,
        "biological_time": biological_time(now),
        "metadata_status": metadata_status,
        "silence": None if threshold_met else silence_signal(
            threshold_value,
            coherence,
            coherence_history=coherence_history,
            limiting_plane=limiting,
        ),
        "silence_detail": None if threshold_met else silence_signal(
            threshold_value,
            coherence,
            coherence_history=coherence_history,
            limiting_plane=limiting,
        ),
        "security_note": "Research candidate only. This is not an emitted TRIONSignal, cryptographic signature, validated confidence interval, validator quorum, or verified oracle output.",
    }


def biological_time(timestamp: float) -> dict[str, float]:
    t = float(timestamp)
    return {"circadian_phase": (t % 86400) / 86400, "ultradian_phase": (t % 5400) / 5400, "lunar_phase": (t % 2551442) / 2551442, "seasonal_phase": (t % 31557600) / 31557600}


def biological_capital(flow: float, resilience: float, uniqueness: float, interdependence: float) -> float:
    values = [_finite_nonnegative(x, "biological capital component") for x in (flow, resilience, uniqueness, interdependence)]
    return math.prod(values)


def biological_capital_inputs(
    net_primary_productivity: float,
    biomass_density: float,
    recovery_speed: float,
    disturbance_magnitude: float,
    endemic_species_count: float,
    comparable_ecosystem_baseline: float,
    keystone_connectivity: float,
) -> dict[str, Any]:
    """L6.1 component formulas feeding BC = Flow × Resilience × Uniqueness × Interdependence."""
    flow = _finite_nonnegative(net_primary_productivity, "net_primary_productivity") * _finite_nonnegative(biomass_density, "biomass_density")
    disturbance = _finite_nonnegative(disturbance_magnitude, "disturbance_magnitude")
    resilience = None if disturbance == 0 else _finite_nonnegative(recovery_speed, "recovery_speed") / disturbance
    uniqueness = _finite_nonnegative(endemic_species_count, "endemic_species_count") / (_finite_nonnegative(comparable_ecosystem_baseline, "comparable_ecosystem_baseline") + 1)
    interdependence = _bounded(keystone_connectivity)
    if resilience is None:
        return {
            "flow": flow,
            "resilience": None,
            "uniqueness": uniqueness,
            "interdependence": interdependence,
            "biological_capital": None,
            "status": "unavailable_disturbance_magnitude_zero",
        }
    return {
        "flow": flow,
        "resilience": resilience,
        "uniqueness": uniqueness,
        "interdependence": interdependence,
        "biological_capital": biological_capital(flow, resilience, uniqueness, interdependence),
        "status": "research_candidate",
        "note": "Components are caller-supplied ecological observations, not an IUCN assessment.",
    }


def ecosystem_health_signal(
    current_biological_capital: float,
    baseline_biological_capital: float,
    theta_bc_warning: float = .10,
) -> dict[str, Any]:
    """L6.1: decline from a regional baseline can trigger ECOSYSTEM_HEALTH."""
    current = _finite_nonnegative(current_biological_capital, "current_biological_capital")
    baseline = _finite_nonnegative(baseline_biological_capital, "baseline_biological_capital")
    theta = _bounded(theta_bc_warning)
    if baseline == 0:
        return {
            "relative_decline": None,
            "theta_bc_warning": theta,
            "signal_type": None,
            "status": "unavailable_baseline_zero",
        }
    decline = (baseline - current) / baseline
    return {
        "relative_decline": decline,
        "theta_bc_warning": theta,
        "signal_type": "ECOSYSTEM_HEALTH" if decline > theta else None,
        "triggered": decline > theta,
        "research_candidate": True,
    }


def security_bootstrap(depth: float, lam_boot: float, classical_security: float, living_security: float) -> dict[str, float]:
    weight = math.exp(-_finite_nonnegative(lam_boot, "lambda_boot") * _finite_nonnegative(depth, "depth"))
    return {"bootstrap_weight": weight, "combined_security_score": weight * _bounded(classical_security) + (1 - weight) * _bounded(living_security)}


def hhi_response_tier(hhi: float | None) -> dict[str, Any]:
    if hhi is None:
        return {"hhi": None, "tier": "UNAVAILABLE", "action": "effective_stake_required"}
    score = float(hhi)
    if not math.isfinite(score) or not 0 <= score <= 10000:
        raise ValueError("HHI must be finite and within [0, 10000].")
    if score < 1500: return {"hhi": score, "tier": "HEALTHY", "action": "none"}
    if score <= 2500: return {"hhi": score, "tier": "WARNING", "action": "incentive_underrepresented_architectures"}
    if score <= 4000: return {"hhi": score, "tier": "DANGER", "action": "proposed_cluster_weight_cap_15_percent"}
    return {"hhi": score, "tier": "CRITICAL", "action": "proposed_pause_requires_governance"}


def geographic_validator_status(continent_shares: Sequence[float], region_shares: Sequence[float], jurisdiction_shares: Sequence[float]) -> dict[str, Any]:
    continent_count = len([v for v in continent_shares if float(v) > 0])
    max_region = max(map(float, region_shares), default=1.0)
    max_jurisdiction = max(map(float, jurisdiction_shares), default=1.0)
    return {"continent_count": continent_count, "max_region_share": max_region, "max_jurisdiction_share": max_jurisdiction, "meets_spec_targets": continent_count >= 4 and max_region < .40 and max_jurisdiction < .30, "enforcement_active": False}


def source_weighted_agreement(
    credibilities: Sequence[float],
    agreements: Sequence[float],
    reviewed_sources: Sequence[bool] | None = None,
) -> dict[str, Any]:
    if len(credibilities) != len(agreements) or not credibilities:
        raise ValueError("Each source must have a credibility and agreement value.")
    reviewed = list(reviewed_sources) if reviewed_sources is not None else [False] * len(credibilities)
    if len(reviewed) != len(credibilities) or any(not isinstance(value, bool) for value in reviewed):
        raise ValueError("reviewed_sources must contain one boolean per source.")
    weights = [_bounded(value) for value in credibilities]
    flagged = [index for index, weight in enumerate(weights) if weight < .30]
    excluded = [index for index, (weight, has_review) in enumerate(zip(weights, reviewed)) if weight < .30 and not has_review]
    included = [index for index in range(len(weights)) if index not in excluded]
    total = math.fsum(weights[index] for index in included)
    agreement = (
        math.fsum(weights[index] * _bounded(agreements[index]) for index in included) / total
        if total else None
    )
    return {
        "agreement": agreement,
        "included_source_indices": included,
        "flagged_source_indices": flagged,
        "excluded_until_reviewed_indices": excluded,
        "low_credibility_excluded_indices": [index for index in excluded if weights[index] < .10],
        "review_status": "caller_supplied" if reviewed_sources is not None else "not_configured",
        "research_candidate": True,
    }


def predictive_completeness_limit(irreducible_entropy: float, future_entropy: float) -> float:
    future = _finite_nonnegative(future_entropy, "future_entropy")
    if future == 0:
        return 0.0
    return min(1.0, max(0.0, 1 - _finite_nonnegative(irreducible_entropy, "irreducible_entropy") / future))


def intelligence_maintenance(current_accuracy: float, baseline_accuracy: float) -> float:
    base = _finite_nonnegative(baseline_accuracy, "baseline_accuracy")
    current = _finite_nonnegative(current_accuracy, "current_accuracy")
    return current / base if base else 0.0


def intelligence_maintenance_status(
    current_accuracy: float,
    baseline_accuracy: float,
    threshold: float = .80,
    degraded_hours: float = 0.0,
) -> dict[str, Any]:
    """L3.7: compare component accuracy and list the proposed recovery actions."""
    ratio = intelligence_maintenance(current_accuracy, baseline_accuracy)
    threshold_value = _finite_nonnegative(threshold, "threshold")
    hours = _finite_nonnegative(degraded_hours, "degraded_hours")
    triggered = ratio < threshold_value
    return {
        "ratio": ratio,
        "threshold": threshold_value,
        "triggered": triggered,
        "degraded_hours": hours,
        "response_due_hours": 24 if triggered else None,
        "within_24_hour_target": (hours <= 24) if triggered else None,
        "recommended_actions": [
            "automated_retraining_on_current_akashic_data",
            "parameter_recalibration",
            "replacement_component_candidate",
        ] if triggered else [],
        "automatic_action_taken": False,
        "research_candidate": True,
    }


def natural_liquidity(depth_entropy: float, origin: float, consistency: float, stress_resilience: float) -> float:
    return math.prod(_bounded(v) for v in (depth_entropy, origin, consistency, stress_resilience))


def liquidity_origin(top_five_share: float, lp_beo_count: float) -> float:
    denom = _finite_nonnegative(lp_beo_count, "lp_beo_count") / 5
    sybil_ratio = _bounded(_finite_nonnegative(top_five_share, "top_five_share") / denom) if denom else 1.0
    return 1 - sybil_ratio


def liquidity_health(score: float, healthy_threshold: float = .70, signal_threshold: float = .30) -> dict[str, Any]:
    """L7.1: the source's healthy and LIQUIDITY_HEALTH boundaries."""
    value = _bounded(score)
    healthy = _bounded(healthy_threshold)
    signal = _bounded(signal_threshold)
    if healthy <= signal:
        raise ValueError("healthy_threshold must exceed signal_threshold")
    status = "HEALTHY" if value > healthy else "LIQUIDITY_HEALTH_SIGNAL" if value < signal else "NEUTRAL"
    return {
        "score": value,
        "status": status,
        "healthy": value > healthy,
        "signal_emitted": value < signal,
        "signal_type": "LIQUIDITY_HEALTH" if value < signal else None,
        "healthy_threshold": healthy,
        "signal_threshold": signal,
        "research_candidate": True,
    }


def liquidity_consistency(current_depth_entropy: Sequence[float], baseline_depth_entropy: Sequence[float]) -> dict[str, Any]:
    """L7.1 LC: correlation between current and 90-day baseline depth entropy."""
    if isinstance(current_depth_entropy, (str, bytes)) or isinstance(baseline_depth_entropy, (str, bytes)):
        raise ValueError("liquidity consistency requires two numeric sequences.")
    current = [float(value) for value in current_depth_entropy]
    baseline = [float(value) for value in baseline_depth_entropy]
    if len(current) != len(baseline) or len(current) < 2:
        raise ValueError("liquidity consistency requires equal-length sequences with at least two values.")
    if any(not math.isfinite(value) for value in (*current, *baseline)):
        raise ValueError("liquidity consistency values must be finite.")
    correlation = _pearson(current, baseline)
    return {
        "correlation": correlation,
        "value": _bounded(correlation),
        "negative_correlation_clamped_for_product": correlation < 0,
        "research_candidate": True,
    }


def liquidity_stress_resilience(stress_depth_entropy: float, normal_depth_entropy: float) -> dict[str, Any]:
    """L7.1 LS: depth entropy during stress divided by normal conditions."""
    stress = _finite_nonnegative(stress_depth_entropy, "stress_depth_entropy")
    normal = _finite_nonnegative(normal_depth_entropy, "normal_depth_entropy")
    if normal == 0:
        return {
            "value": None,
            "status": "unavailable_normal_conditions_zero",
            "research_candidate": True,
        }
    return {
        "value": _bounded(stress / normal),
        "raw_ratio": stress / normal,
        "status": "computed_from_caller_supplied_entropy",
        "research_candidate": True,
    }


def value_creation_ratio(value_flowing_to_purpose: float, value_extracted_as_mev: float, fees: float) -> dict[str, Any]:
    """L7.2 VC: purpose value divided by MEV plus fees."""
    numerator = _finite_nonnegative(value_flowing_to_purpose, "value_flowing_to_purpose")
    denominator = _finite_nonnegative(value_extracted_as_mev, "value_extracted_as_mev") + _finite_nonnegative(fees, "fees")
    if denominator == 0:
        return {
            "ratio": None,
            "normalized": 0.0 if numerator == 0 else None,
            "status": "unavailable_zero_extraction_and_fees",
            "note": "The source states EP is normalized against a 90-day baseline when available.",
        }
    ratio = numerator / denominator
    return {
        "ratio": ratio,
        "normalized": _bounded(ratio),
        "status": "computed_from_caller_supplied_values",
        "note": "Normalization is a local clamp; the source expects a 90-day baseline.",
    }


def protocol_activity_entropy(interaction_counts: Sequence[float]) -> float:
    """L7.2 PA: normalized entropy of the interaction-type distribution."""
    return shannon_entropy(interaction_counts)


def deployer_commitment(
    active_core_contributor_count: float,
    median_commit_tenure: float,
    total_contributor_count: float,
    baseline_value: float | None = None,
) -> dict[str, Any]:
    """L7.2 DC: core contributors × median tenure / all contributors."""
    active = _finite_nonnegative(active_core_contributor_count, "active_core_contributor_count")
    tenure = _finite_nonnegative(median_commit_tenure, "median_commit_tenure")
    total = _finite_nonnegative(total_contributor_count, "total_contributor_count")
    if total == 0:
        return {
            "value": 0.0,
            "normalized": 0.0,
            "status": "unavailable_zero_total_contributors",
            "research_candidate": True,
        }
    value = active * tenure / total
    if baseline_value is not None:
        baseline = _finite_nonnegative(baseline_value, "baseline_value")
        if baseline == 0:
            raise ValueError("baseline_value must be positive when supplied.")
        normalized = _bounded(value / baseline)
    else:
        normalized = None
    return {
        "value": value,
        "normalized": normalized,
        "baseline_value": baseline_value,
        "status": "normalized_against_caller_baseline" if normalized is not None else "raw_value_no_90_day_baseline",
        "research_candidate": True,
    }


def energy_participation(value_creation_ratio: float, activity_entropy: float, deployer_commitment: float) -> float:
    return math.prod(_bounded(v) for v in (value_creation_ratio, activity_entropy, deployer_commitment))


def sovereign_behavioral_assessment(
    metrics: Mapping[str, float],
    ci95: Sequence[float] | None = None,
    cultural_context_vector: Sequence[float] | None = None,
    data_sources: Sequence[str] = (),
) -> dict[str, Any]:
    """Compute proposed SBA arithmetic and carry its dignity metadata."""
    weights = {"economic": .30, "institutional": .25, "social": .20, "governance": .15, "cross_capital": .10}
    missing = [key for key in weights if metrics.get(key) is None]
    interval = None
    if ci95 is not None:
        if len(ci95) != 2:
            raise ValueError("ci95 must contain two finite bounds in ascending order.")
        bounds = [float(bound) for bound in ci95]
        if any(not math.isfinite(bound) or bound < 0 or bound > 1 for bound in bounds) or bounds[0] > bounds[1]:
            raise ValueError("ci95 must contain two finite bounds in ascending order within [0,1].")
        interval = bounds
    context_vector = None
    if cultural_context_vector is not None:
        if isinstance(cultural_context_vector, (str, bytes)):
            raise ValueError("cultural_context_vector must be a sequence of finite values.")
        context_vector = [float(value) for value in cultural_context_vector]
        if not context_vector or any(not math.isfinite(value) for value in context_vector):
            raise ValueError("cultural_context_vector must contain finite values when supplied.")
    if isinstance(data_sources, (str, bytes)):
        raise ValueError("data_sources must be a sequence of source labels.")
    sources = [str(value).strip() for value in data_sources]
    if any(not value for value in sources):
        raise ValueError("data_sources cannot contain empty source labels.")
    metadata_status = {
        "ci95": "caller_supplied_unvalidated" if interval is not None else "unavailable_no_calibration",
        "cultural_context_vector": "caller_supplied_unverified" if context_vector is not None else "unavailable_not_supplied",
        "appeal_mechanism": "not_configured",
        "data_sources": "caller_supplied_unverified" if sources else "unavailable_not_supplied",
    }
    dignity_metadata = {
        "ci95": interval,
        "uncertainty_bounds": interval,
        "cultural_context_vector": context_vector,
        "appeal_mechanism": {"available": False, "status": "not_configured"},
        "data_sources": sources,
        "metadata_status": metadata_status,
        "full_signal_ready": False,
    }
    if missing:
        return {
            "status": "incomplete_research_candidate",
            "score": None,
            "missing_components": missing,
            "appeal_required": True,
            "decision_use": False,
            **dignity_metadata,
        }
    return {
        "status": "research_candidate",
        "score": math.fsum(weights[key] * _bounded(metrics[key]) for key in weights),
        "weights": weights,
        "appeal_required": True,
        "decision_use": False,
        **dignity_metadata,
        "dignity_note": "This caller-supplied arithmetic is not a validated national assessment and cannot drive ranking, sanctions, lending, or governance decisions.",
    }


def economic_behavioral_signal(
    cross_border_capital_flow_counts: Sequence[float],
    trade_balance_trend: float,
    stablecoin_adoption: float,
) -> dict[str, Any]:
    """L8.1 E: H(capital flow) × normalized trade trend × stablecoin adoption."""
    flow_entropy = shannon_entropy(cross_border_capital_flow_counts)
    trend = _bounded(trade_balance_trend)
    adoption = _bounded(stablecoin_adoption)
    return {
        "flow_entropy": flow_entropy,
        "trade_balance_trend": trend,
        "stablecoin_adoption": adoption,
        "value": flow_entropy * trend * adoption,
        "trend_input_status": "caller_supplied_normalized",
        "research_candidate": True,
    }


def institutional_quality_signal(stated_policy: Sequence[float], onchain_enforcement: Sequence[float]) -> dict[str, Any]:
    """L8.1 I: correlation between stated policy and on-chain enforcement."""
    if isinstance(stated_policy, (str, bytes)) or isinstance(onchain_enforcement, (str, bytes)):
        raise ValueError("institutional quality requires two numeric sequences.")
    stated = [float(value) for value in stated_policy]
    enforced = [float(value) for value in onchain_enforcement]
    if len(stated) != len(enforced) or len(stated) < 2:
        raise ValueError("institutional quality requires equal-length sequences with at least two values.")
    if any(not math.isfinite(value) for value in (*stated, *enforced)):
        raise ValueError("institutional quality values must be finite.")
    correlation = _pearson(stated, enforced)
    return {
        "correlation": correlation,
        "value": _bounded(correlation),
        "negative_correlation_clamped_for_weighted_score": correlation < 0,
        "research_candidate": True,
    }


def social_stability_signal(natural_liquidity_score: float, energy_participation_score: float, citizen_wallet_activity: float) -> float:
    """L8.1 S: NL × EP × citizen wallet activity."""
    return math.prod(_bounded(value) for value in (natural_liquidity_score, energy_participation_score, citizen_wallet_activity))


def governance_behavioral_signal(government_wallet_behavioral_consistency: float) -> dict[str, Any]:
    """L8.1 G: 90-day rolling government-wallet behavioral consistency."""
    value = _bounded(government_wallet_behavioral_consistency)
    return {
        "value": value,
        "window": "90_day_rolling_caller_supplied",
        "research_candidate": True,
    }


def cross_chain_capital_confidence(foreign_capital_inflow: float, foreign_capital_outflow: float) -> dict[str, Any]:
    """L8.1 C: inflow / (inflow + outflow)."""
    inflow = _finite_nonnegative(foreign_capital_inflow, "foreign_capital_inflow")
    outflow = _finite_nonnegative(foreign_capital_outflow, "foreign_capital_outflow")
    total = inflow + outflow
    if total == 0:
        return {
            "value": None,
            "status": "unavailable_zero_flow",
            "research_candidate": True,
        }
    return {
        "value": _bounded(inflow / total),
        "raw_ratio": inflow / total,
        "status": "computed_from_caller_supplied_flows",
        "research_candidate": True,
    }


def territory_viability(viable_habitat_area: float, minimum_viable_population_habitat_requirement: float) -> float:
    """L9.1: viable habitat area divided by the minimum requirement."""
    requirement = _finite_nonnegative(minimum_viable_population_habitat_requirement, "minimum_viable_population_habitat_requirement")
    if requirement == 0:
        raise ValueError("minimum_viable_population_habitat_requirement must be positive.")
    return _finite_nonnegative(viable_habitat_area, "viable_habitat_area") / requirement


def food_security(prey_biomass_density: float, species_metabolic_requirement: float) -> float:
    """L9.1: prey biomass density divided by the species' metabolic requirement."""
    requirement = _finite_nonnegative(species_metabolic_requirement, "species_metabolic_requirement")
    if requirement == 0:
        raise ValueError("species_metabolic_requirement must be positive.")
    return _finite_nonnegative(prey_biomass_density, "prey_biomass_density") / requirement


def reproduction_rate(current_reproduction_rate: float, historical_baseline_reproduction_rate: float) -> float:
    """L9.1: current reproduction divided by the historical baseline."""
    baseline = _finite_nonnegative(historical_baseline_reproduction_rate, "historical_baseline_reproduction_rate")
    if baseline == 0:
        raise ValueError("historical_baseline_reproduction_rate must be positive.")
    return _finite_nonnegative(current_reproduction_rate, "current_reproduction_rate") / baseline


def threat_pressure(threats: Mapping[str, Sequence[float]] | Sequence[Mapping[str, float]]) -> float:
    """L9.1: sum of severity × proximity across named threats."""
    if isinstance(threats, Mapping):
        items = [(name, value) for name, value in threats.items()]
    else:
        items = [(str(item.get("name", "threat")), (item.get("severity", 0.0), item.get("proximity", 0.0))) for item in threats]
    total = 0.0
    for name, pair in items:
        if isinstance(pair, (str, bytes)) or len(pair) != 2:
            raise ValueError(f"Threat {name!r} requires severity and proximity.")
        severity, proximity = (float(value) for value in pair)
        if not math.isfinite(severity) or not math.isfinite(proximity) or severity < 0 or proximity < 0:
            raise ValueError("Threat severity and proximity must be finite and non-negative.")
        total += severity * proximity
    return total


def cross_species_liquidity(territory_viability: float, food_security: float, reproduction_ratio: float, threat_pressure: float) -> float:
    numerator = _finite_nonnegative(territory_viability, "territory_viability") * _finite_nonnegative(food_security, "food_security") * _finite_nonnegative(reproduction_ratio, "reproduction_ratio")
    return _bounded(numerator / (1 + _finite_nonnegative(threat_pressure, "threat_pressure")))


def initialization_valid(
    validator_count: int,
    continent_count: int,
    akashic_depth: float,
    d_minimum: float,
    chains_indexed: int,
    security_bootstrapped: bool,
    love_score: float,
) -> dict[str, Any]:
    """Part 14.1: the source's pre-signal initialization gate."""
    for label, value in (
        ("validator_count", validator_count),
        ("continent_count", continent_count),
        ("chains_indexed", chains_indexed),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{label} must be a non-negative integer.")
    depth = _finite_nonnegative(akashic_depth, "akashic_depth")
    minimum = _finite_nonnegative(d_minimum, "d_minimum")
    love = _finite_nonnegative(love_score, "love_score")
    if not isinstance(security_bootstrapped, bool):
        raise ValueError("security_bootstrapped must be a boolean.")
    checks = {
        "validators_at_least_100": validator_count >= 100,
        "continents_at_least_4": continent_count >= 4,
        "akashic_depth_at_least_minimum": depth >= minimum,
        "chains_indexed_at_least_3": chains_indexed >= 3,
        "security_bootstrapped": security_bootstrapped,
        "love_positive": love > 0,
    }
    init_valid = all(checks.values())
    return {
        "init_valid": init_valid,
        "checks": checks,
        "blocking_conditions": [name for name, passed in checks.items() if not passed],
        "signal_emission_allowed": init_valid,
        "network_live": False,
        "note": "This is a local gate calculation. No validator network, chain index, Love system account, or signal emitter is deployed.",
    }


def anti_weaponization_enforced(
    no_single_entity_controls_signal_weights: bool,
    no_single_entity_controls_validator_selection: bool,
    public_good_charter_pct: float,
    sovereignty_dignity_protocol_active: bool,
    right_to_invisibility_enforced: bool,
    gratitude: float,
) -> dict[str, Any]:
    """Part 14.2: AWA gate. ``public_good_charter_pct`` is a fraction of value."""
    booleans = {
        "no_single_entity_controls_signal_weights": no_single_entity_controls_signal_weights,
        "no_single_entity_controls_validator_selection": no_single_entity_controls_validator_selection,
        "sovereignty_dignity_protocol_active": sovereignty_dignity_protocol_active,
        "right_to_invisibility_enforced": right_to_invisibility_enforced,
    }
    if any(not isinstance(value, bool) for value in booleans.values()):
        raise ValueError("AWA control checks must be booleans.")
    charter = _bounded(public_good_charter_pct)
    gratitude_value = _finite_nonnegative(gratitude, "gratitude")
    checks = {
        **booleans,
        "public_good_charter_at_least_15_percent": charter >= .15,
        "gratitude_at_least_1": gratitude_value >= 1,
    }
    enforced = all(checks.values())
    return {
        "awa_enforced": enforced,
        "checks": checks,
        "signal_emission_frozen": not enforced,
        "cannot_be_overridden_by_single_entity": True,
        "charter_fraction": charter,
        "gratitude": gratitude_value,
        "note": "The gate is arithmetic only; no governance contracts, multisig, oversight council, or freeze switch is deployed.",
    }


def gratitude_ratio(
    value_given_to_life: float,
    value_received_from_life: float,
    sustained_days: float = 0.0,
    sustained_threshold_days: float = 30.0,
) -> dict[str, Any]:
    """Part 14.3: Value_given / Value_received, with an explicit undefined case."""
    given = _finite_nonnegative(value_given_to_life, "value_given_to_life")
    received = _finite_nonnegative(value_received_from_life, "value_received_from_life")
    sustained = _finite_nonnegative(sustained_days, "sustained_days")
    threshold = _finite_nonnegative(sustained_threshold_days, "sustained_threshold_days")
    if received == 0:
        ratio = None
        meets = None
        status = "undefined_zero_received" if given > 0 else "unavailable_zero_over_zero"
    else:
        ratio = given / received
        meets = ratio >= 1
        status = "computed_from_caller_supplied_values"
    emergency = ratio is not None and ratio < 1 and sustained >= threshold
    return {
        "ratio": ratio,
        "meets_requirement": meets,
        "status": status,
        "sustained_days": sustained,
        "sustained_threshold_days": threshold,
        "governance_emergency": emergency,
        "threshold_source": "local convention; the source does not publish a numeric sustained-period length",
        "research_candidate": True,
    }


def unknown_unknown_budget(
    revenue: float,
    requested_spend: float | None = None,
    governance_approval_pct: float = 0.0,
    time_lock_days: float = 0.0,
    multisig_custody: bool = False,
) -> dict[str, Any]:
    """Part 14.4: reserve 10% of revenue behind a 75% vote, 30-day lock and multisig."""
    revenue_value = _finite_nonnegative(revenue, "revenue")
    budget = .10 * revenue_value
    approval = _bounded(governance_approval_pct)
    lock = _finite_nonnegative(time_lock_days, "time_lock_days")
    if not isinstance(multisig_custody, bool):
        raise ValueError("multisig_custody must be a boolean.")
    requested = None if requested_spend is None else _finite_nonnegative(requested_spend, "requested_spend")
    checks = {
        "within_reserved_budget": requested is not None and requested <= budget,
        "governance_approval_above_75_percent": approval > .75,
        "time_lock_at_least_30_days": lock >= 30,
        "multisig_custody": multisig_custody,
    }
    spendable = requested is not None and all(checks.values())
    return {
        "revenue": revenue_value,
        "reserved_budget": budget,
        "reserved_fraction": .10,
        "requested_spend": requested,
        "checks": checks,
        "spendable": spendable,
        "reason": None if spendable else "reserved_for_unforeseen_threats" if requested is None else "spend_conditions_not_met",
        "note": "No funds are held or moved; this is only the proposed reserve arithmetic.",
    }


@dataclass
class FormulaReadiness:
    formula_id: str
    status: str
    implemented: bool
    limitation: str


FORMULA_READINESS = [
    FormulaReadiness("L0.1-L0.6", "implemented", True, "Deterministic calculations only; hashes are not signatures or proof of identity."),
    FormulaReadiness("L1.1-L1.4", "implemented", True, "Requires explicitly supplied normalized EVM/sensor observations."),
    FormulaReadiness("L2.1-L2.7", "partial", True, "Trajectory anomaly requires caller-supplied matched-archetype history and baselines; convergence theorem remains unproven."),
    FormulaReadiness("L3.1-L3.7", "partial", True, "Input calculators only; no calibrated AI, off-chain crawler, or forecasting model."),
    FormulaReadiness("L4.1-L4.9", "partial", True, "Consensus and slash arithmetic are research outputs; no live validators, dispute council, BFT, HSM, or PQC key lifecycle."),
    FormulaReadiness("L5.1-L5.4", "implemented", True, "Requires all five externally supplied planes; emits only an unverified candidate."),
    FormulaReadiness("L6.1-L6.2", "partial", True, "Uses supplied ecosystem metrics and a clock; not biological monitoring."),
    FormulaReadiness("L7.1-L7.2", "partial", True, "Uses caller-supplied normalized liquidity and contributor observations; the optional EVM indexer stores raw allowlisted logs but does not derive these metrics."),
    FormulaReadiness("L8.1", "guarded", True, "Calculator is appeal-marked and non-decisional; country scoring is disabled by default."),
    FormulaReadiness("L9.1-L9.2", "partial", True, "Cross-species calculator is illustrative; no sensor/source integrations or immutable store."),
    FormulaReadiness("Part 14.1-14.4", "implemented", True, "Initialization, anti-weaponization, Gratitude, and unknown-unknown reserve arithmetic only; no live governance, multisig, time-lock, or freeze switch exists."),
]


def formula_catalog() -> dict[str, Any]:
    operations = []
    for name, operation in sorted(CALCULATORS.items()):
        parameters = inspect.signature(operation).parameters.values()
        operations.append({
            "name": name,
            "required_inputs": [parameter.name for parameter in parameters if parameter.default is inspect.Parameter.empty],
            "optional_inputs": [parameter.name for parameter in parameters if parameter.default is not inspect.Parameter.empty],
        })
    return {"specification": "TRION_PROTOCOL_Complete.html.pdf", "formula_count_claimed_by_source": 57, "callable_operation_count": len(CALCULATORS), "formula_count_note": "The source claims 57 formulas but does not provide an itemized registry that maps one-to-one to code operations. The callable operation count is not proof of one-to-one coverage.", "operations": operations, "signal_types": [item.value for item in SignalType], "weight_profiles": sorted(WEIGHT_PROFILES), "asset_profiles": sorted(ASSET_WEIGHTS), "layers": [asdict(item) for item in FORMULA_READINESS], "proofs_claimed_by_source": 4, "proofs_independently_verified": 0, "deployment_state": "local research prototype; not a live oracle or financial service"}


CALCULATORS = {
    "behavioral_hash": behavioral_hash, "normalized_magnitude": normalized_magnitude,
    "genomic_key_evolution": genomic_key_evolution, "complementary_strands": complementary_strands,
    "combined_security_score": combined_security_score,
    "entity_resolution_confidence": entity_resolution_confidence, "resonance_communicates": resonance_communicates,
    "information_conservation": information_conservation, "signal_selection": signal_selection,
    "evolutionary_fitness": evolutionary_fitness, "shannon_entropy": shannon_entropy,
    "physical_richness": physical_richness, "manipulation_fingerprints": manipulation_fingerprints,
    "adjusted_physical": adjusted_physical, "temporal_coherence": temporal_coherence,
    "transduction_integrity": transduction_integrity, "akashic_depth": akashic_depth,
    "cosine_similarity": cosine_similarity, "genesis_confidence": genesis_confidence,
    "genesis_blend": genesis_blend, "genesis_archetype_valuation": genesis_archetype_valuation,
    "resurrection_score": resurrection_score, "resurrection_classification": resurrection_classification,
    "empirical_convergence_floor": empirical_convergence_floor, "fork_resolution": fork_resolution,
    "kl_divergence": kl_divergence, "trajectory_anomaly": trajectory_anomaly,
    "mental_confidence": mental_confidence,
    "anima_score": anima_score, "pattern_coherence_ratio": pattern_coherence_ratio, "source_credibility_update": source_credibility_update,
    "source_weighted_agreement": source_weighted_agreement, "anima_reflexivity_adjustment": anima_reflexivity_adjustment,
    "reflexivity_assessment": reflexivity_assessment,
    "manifestation_gap": manifestation_gap, "manifestation_gap_rolling": manifestation_gap_rolling,
    "predictive_completeness_limit": predictive_completeness_limit, "intelligence_maintenance": intelligence_maintenance,
    "intelligence_maintenance_status": intelligence_maintenance_status,
    "validator_diversity": validator_diversity, "diversity_weighted_consensus": diversity_weighted_consensus,
    "diversity_weighted_bft": diversity_weighted_bft, "validator_slash_amount": validator_slash_amount,
    "validator_reward": validator_reward, "dispute_outcome": dispute_outcome,
    "observer_adjustment": observer_adjustment,
    "anima_probability_distribution": anima_probability_distribution, "information_ledger": information_ledger,
    "hhi_response_tier": hhi_response_tier, "geographic_validator_status": geographic_validator_status,
    "security_bootstrap": security_bootstrap, "dynamic_threshold": dynamic_threshold,
    "master_equation": master_equation, "silence_signal": silence_signal,
    "biological_time": biological_time,
    "biological_capital": biological_capital, "biological_capital_inputs": biological_capital_inputs,
    "ecosystem_health_signal": ecosystem_health_signal,
    "natural_liquidity": natural_liquidity, "liquidity_origin": liquidity_origin,
    "oracle_price_deviation": oracle_price_deviation, "cyclic_flow_ratio": cyclic_flow_ratio,
    "mev_extraction_rate": mev_extraction_rate, "sybil_lp_ratio": sybil_lp_ratio,
    "liquidity_health": liquidity_health, "liquidity_consistency": liquidity_consistency,
    "liquidity_stress_resilience": liquidity_stress_resilience,
    "value_creation_ratio": value_creation_ratio, "protocol_activity_entropy": protocol_activity_entropy,
    "deployer_commitment": deployer_commitment,
    "energy_participation": energy_participation,
    "economic_behavioral_signal": economic_behavioral_signal,
    "institutional_quality_signal": institutional_quality_signal,
    "social_stability_signal": social_stability_signal,
    "governance_behavioral_signal": governance_behavioral_signal,
    "cross_chain_capital_confidence": cross_chain_capital_confidence,
    "sovereign_behavioral_assessment": sovereign_behavioral_assessment,
    "territory_viability": territory_viability, "food_security": food_security,
    "reproduction_rate": reproduction_rate, "threat_pressure": threat_pressure,
    "cross_species_liquidity": cross_species_liquidity, "moat_value": moat_value,
    "initialization_valid": initialization_valid,
    "anti_weaponization_enforced": anti_weaponization_enforced,
    "gratitude_ratio": gratitude_ratio, "unknown_unknown_budget": unknown_unknown_budget,
}
