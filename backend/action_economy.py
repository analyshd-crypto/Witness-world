"""Witness World action economy and Behavioral Entity Object scoring.

A witnessed action is the unit of the action economy. Each action contributes
information gain, pays an entropy cost, and updates a BEO's behavioural
signature. The engine deliberately uses only local, auditable inputs; its
outputs are research records, never identity verification or a claim of
real-world truth.

The nine features are the protocol's behavioural planes adapted to witnessed
work:

frequency, diversity, persistence, reciprocity, novelty, consistency,
context richness, evidence quality, and negative space.
"""

from __future__ import annotations

import json
import math
import re
import secrets
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from . import akashic, akashic_store, beo, living_security, protocol, rust_integrity

PROTOCOL_VERSION = "action-economy-v1"
FEATURE_NAMES = (
    "frequency",
    "diversity",
    "persistence",
    "reciprocity",
    "novelty",
    "consistency",
    "context_richness",
    "evidence_quality",
    "negative_space",
)
ARCHETYPE_NAMES = (
    "Steward",
    "Builder",
    "Witness",
    "Weaver",
    "Teacher",
    "Guardian",
    "Healer",
    "Explorer",
)
def _load_archetype_vectors() -> dict[str, list[float]]:
    path = Path(__file__).with_name("archetype_vectors.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    vectors = data.get("vectors", {})
    return {
        str(name): [float(value) for value in vector]
        for name, vector in vectors.items()
        if isinstance(vector, list) and len(vector) == len(FEATURE_NAMES)
    }


ARCHETYPE_VECTORS = _load_archetype_vectors()
GENESIS_LAMBDA = 0.02


def archetype_matches(
    features: Mapping[str, Any], top: int = 3
) -> list[dict[str, Any]]:
    """L2.2 cosine similarity of a measured 9-feature vector vs the library."""
    if not ARCHETYPE_VECTORS:
        return []
    vector = [float(features[name]) for name in FEATURE_NAMES]
    scored = [
        {
            "archetype": name,
            "similarity": round(protocol.cosine_similarity(vector, prototype), 6),
        }
        for name, prototype in ARCHETYPE_VECTORS.items()
    ]
    scored.sort(key=lambda item: (-item["similarity"], item["archetype"]))
    return scored[: max(1, min(int(top), len(scored)))]


def _behavioral_hash_for_action(
    connection,
    *,
    beo_id: str,
    action_type: str,
    measured: Mapping[str, Any],
    information_gain: float,
    creation_id: str | None,
    source: str,
    happened_at: str,
) -> tuple[dict[str, Any], dict[str, str]]:
    """L0.1 BH for one witnessed action, committed to its feature vector."""
    max_gain_row = connection.execute(
        "SELECT COALESCE(MAX(information_gain),0) AS mg FROM beo_actions WHERE beo_id=?",
        (beo_id,),
    ).fetchone()
    baseline = max(5.0, float(max_gain_row["mg"] or 0.0))
    head = connection.execute(
        "SELECT chain_hash FROM akashic_entries ORDER BY sequence DESC LIMIT 1"
    ).fetchone()
    event = {
        "entity_id": beo_id,
        "event_type": "WITNESS" if action_type == "witness" else "CREATE",
        "magnitude_normalized": protocol.normalized_magnitude(information_gain, baseline),
        "context": {
            "action_type": action_type,
            "creation_id": creation_id,
            "source": source,
            "features": dict(measured),
            "origin": "APP",
        },
        "timestamp": happened_at,
        "chain_id": "witness-world-v1",
        "block_hash": head["chain_hash"] if head else "GENESIS",
    }
    return event, protocol.behavioral_hash(event)


def _local_manipulation_observations(
    connection,
    beo_id: str,
    *,
    actor_id: str | None,
    now: datetime,
) -> dict[str, Any]:
    """L1.2 app-layer observations from the local ledger (honest subset).

    Only FAKE_VOLUME_PROTOCOL can trigger from local action data today:
    low source entropy plus a >10x spike versus the BEO's own daily average.
    Other fingerprint inputs stay zero (unavailable locally) rather than
    being invented.
    """
    prior = _prior_actions(connection, beo_id, limit=240)
    actors = {str(row["actor_id"]) for row in prior if row.get("actor_id")}
    if actor_id:
        actors.add(str(actor_id))
    source_counts: dict[str, int] = {}
    for row in prior:
        source = str(row.get("source") or "")
        if source:
            source_counts[source] = source_counts.get(source, 0) + 1
    cutoff = now.timestamp() - 86400.0
    recent = 0
    for row in prior:
        try:
            if _parse_time(str(row["occurred_at"])).timestamp() >= cutoff:
                recent += 1
        except (TypeError, ValueError):
            continue
    times = []
    for row in prior:
        try:
            times.append(_parse_time(str(row["occurred_at"])))
        except (TypeError, ValueError):
            continue
    span_days = max(1.0, (max(times) - min(times)).total_seconds() / 86400.0) if len(times) >= 2 else 1.0
    baseline_daily = max(1.0, len(prior) / span_days)
    return {
        "counterparty_count": len(actors),
        "volume_source_entropy": protocol.shannon_entropy(list(source_counts.values())) if source_counts else 0.0,
        "volume_entropy_baseline": 1.0,
        "volume_spike_ratio": recent / baseline_daily if baseline_daily else 0.0,
        "volume_entropy_threshold": 0.5,
    }


TRAJECTORY_MIN_PRIOR = 3
TRAJECTORY_REVIEW_KIND = "review.trajectory_anomaly"


def _trajectory_lock_state(connection, beo_id: str) -> dict[str, Any]:
    """Replay action payloads and owner reviews to get the current lock state."""
    rows = connection.execute(
        "SELECT sequence,kind,payload_json,occurred_at,actor_id,chain_hash FROM akashic_entries "
        "WHERE beo_id=? AND (kind LIKE 'action.%' OR kind=?) ORDER BY sequence ASC",
        (beo_id, TRAJECTORY_REVIEW_KIND),
    ).fetchall()
    locked = False
    lock_info: dict[str, Any] | None = None
    lock_conf: float | None = None
    latest_review: dict[str, Any] | None = None
    reviews: list[dict[str, Any]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        if row["kind"] == TRAJECTORY_REVIEW_KIND:
            decision = payload.get("decision")
            review = {
                "review_id": payload.get("review_id"),
                "decision": decision,
                "note": payload.get("note") or "",
                "reviewed_at": payload.get("reviewed_at") or row["occurred_at"],
                "actor_id": payload.get("actor_id"),
                "akashic_sequence": int(row["sequence"]),
                "akashic_chain_hash": row["chain_hash"],
                "payload_digest": payload.get("payload_digest"),
            }
            reviews.append(review)
            latest_review = review
            if locked and decision == "clear":
                locked = False
                lock_info = None
                lock_conf = None
            elif locked and decision == "maintain":
                locked = True
            continue
        trajectory = payload.get("trajectory_anomaly")
        if isinstance(trajectory, dict) and (
            trajectory.get("genesis_confidence_locked") or payload.get("conf_genesis_locked")
        ):
            locked = True
            stored = payload.get("conf_genesis")
            if isinstance(stored, (int, float)) and not isinstance(stored, bool) and math.isfinite(float(stored)):
                lock_conf = float(stored)
            lock_info = {
                "action_id": payload.get("action_id"),
                "action_type": payload.get("action_type"),
                "akashic_sequence": int(row["sequence"]),
                "kl_divergence": trajectory.get("kl_divergence"),
                "threshold": trajectory.get("threshold"),
                "matched_archetype": trajectory.get("matched_archetype"),
                "locked_at": row["occurred_at"],
            }
    return {
        "locked": locked,
        "lock": lock_info if locked else None,
        "lock_conf_genesis": lock_conf if locked else None,
        "latest_review": latest_review,
        "reviews": reviews,
    }


def trajectory_state(connection, beo_id: str) -> dict[str, Any]:
    """Return the current trajectory review lock and its review history."""
    canonical_beo_id(beo_id)
    entity = connection.execute(
        "SELECT beo_id FROM entities WHERE beo_id=? LIMIT 1", (beo_id,)
    ).fetchone()
    ledger_count = connection.execute(
        "SELECT COUNT(*) AS count FROM akashic_entries WHERE beo_id=?", (beo_id,)
    ).fetchone()["count"]
    if entity is None and not ledger_count:
        raise ValueError("No BEO entity exists for this identifier.")
    state = _trajectory_lock_state(connection, beo_id)
    stats = _profile_stats(connection, beo_id)
    if state["locked"] and state["lock_conf_genesis"] is not None:
        conf_genesis = float(state["lock_conf_genesis"])
    else:
        conf_genesis = protocol.genesis_confidence(stats["depth"], GENESIS_LAMBDA)
    return {
        "beo_id": beo_id,
        "conf_genesis": conf_genesis,
        "conf_genesis_locked": bool(state["locked"]),
        "lock": state["lock"],
        "latest_review": state["latest_review"],
        "reviews": state["reviews"],
        "notice": (
            "The lock is a local review flag on conf_genesis growth. Clearing it requires an "
            "owner review record and never changes the stored action or divergence values."
        ),
    }


def review_trajectory_lock(
    connection,
    beo_id: str,
    *,
    actor_id: str | None,
    decision: str,
    note: str = "",
) -> dict[str, Any]:
    """Append an owner review that clears or maintains the trajectory lock."""
    canonical_beo_id(beo_id)
    if decision not in {"clear", "maintain"}:
        raise ValueError("Decision must be 'clear' or 'maintain'.")
    if not isinstance(note, str):
        raise ValueError("note must be text.")
    entity = connection.execute(
        "SELECT beo_id FROM entities WHERE beo_id=? LIMIT 1", (beo_id,)
    ).fetchone()
    ledger_count = connection.execute(
        "SELECT COUNT(*) AS count FROM akashic_entries WHERE beo_id=?", (beo_id,)
    ).fetchone()["count"]
    if entity is None and not ledger_count:
        raise ValueError("No BEO entity exists for this identifier.")
    state = _trajectory_lock_state(connection, beo_id)
    if not state["locked"]:
        raise ValueError("There is no active trajectory anomaly lock to review.")
    review_id = "rev_" + secrets.token_hex(16)
    reviewed_at = utc_now()
    lock = state["lock"] or {}
    payload = {
        "review_id": review_id,
        "beo_id": beo_id,
        "decision": decision,
        "note": note.strip()[:500],
        "reviewed_at": reviewed_at,
        "actor_id": actor_id,
        "lock_action_id": lock.get("action_id"),
        "lock_akashic_sequence": lock.get("akashic_sequence"),
        "lock_conf_genesis": state["lock_conf_genesis"],
    }
    payload["payload_digest"] = akashic.payload_digest(payload)
    entry = akashic_store.append_entry(
        connection,
        beo_id=beo_id,
        kind=TRAJECTORY_REVIEW_KIND,
        payload=payload,
        information_gain=0.0,
        entropy_cost=0.0,
        actor_id=actor_id,
        is_public=True,
        occurred_at=reviewed_at,
    )
    stats = _profile_stats(connection, beo_id)
    locked_after = decision == "maintain"
    if locked_after and state["lock_conf_genesis"] is not None:
        conf_genesis = float(state["lock_conf_genesis"])
    else:
        conf_genesis = protocol.genesis_confidence(stats["depth"], GENESIS_LAMBDA)
    review = {
        "review_id": review_id,
        "decision": decision,
        "note": payload["note"],
        "reviewed_at": reviewed_at,
        "actor_id": actor_id,
        "akashic_sequence": int(entry["sequence"]),
        "akashic_chain_hash": entry["chain_hash"],
        "payload_digest": payload["payload_digest"],
    }
    return {
        "review_id": review_id,
        "beo_id": beo_id,
        "decision": decision,
        "lock_cleared": decision == "clear",
        "conf_genesis_locked": locked_after,
        "conf_genesis": conf_genesis,
        "reviewed_at": reviewed_at,
        "akashic_sequence": int(entry["sequence"]),
        "akashic_chain_hash": entry["chain_hash"],
        "payload_digest": payload["payload_digest"],
        "review": review,
        "notice": (
            "Local owner review record. 'clear' releases the conf_genesis review lock; "
            "'maintain' keeps it. Stored action records are not changed."
        ),
    }


def _physical_richness(features: Mapping[str, float]) -> float:
    """L1.1 in the Rust core when available; identical Python fallback."""
    try:
        return rust_integrity.physical_richness(features)
    except (rust_integrity.RustIntegrityUnavailable, ValueError, TypeError):
        return protocol.physical_richness(features)


def _prior_action_payloads(connection, beo_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Return recorded action payloads for a BEO, oldest first."""
    rows = connection.execute(
        "SELECT payload_json FROM akashic_entries WHERE beo_id=? AND kind LIKE 'action.%' "
        "ORDER BY sequence DESC LIMIT ?",
        (beo_id, int(limit)),
    ).fetchall()
    payloads: list[dict[str, Any]] = []
    for row in reversed(rows):
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(payload, dict):
            payloads.append(payload)
    return payloads


def _trajectory_anomaly(
    connection,
    beo_id: str,
    measured: Mapping[str, Any],
    matches: list[dict[str, Any]],
) -> dict[str, Any]:
    """L2.7 local adaptation: action feature distribution vs matched archetype.

    The baseline is the BEO's own prior divergence history. Without at least
    three prior observations no candidate is raised. A candidate sets a local
    review lock only; it never invalidates a signal or finds misconduct.
    """
    if not matches or not ARCHETYPE_VECTORS:
        return {
            "status": "unavailable_no_archetype_match",
            "kl_divergence": None,
            "anomaly_candidate": None,
            "genesis_confidence_locked": False,
            "human_review_required": False,
            "availability": "unavailable_no_archetype_prototype",
        }
    archetype = str(matches[0]["archetype"])
    expected = ARCHETYPE_VECTORS.get(archetype)
    if expected is None:
        return {
            "status": "unavailable_no_archetype_prototype",
            "kl_divergence": None,
            "anomaly_candidate": None,
            "genesis_confidence_locked": False,
            "human_review_required": False,
            "availability": "unavailable_no_archetype_prototype",
        }
    actual = [float(measured[name]) for name in FEATURE_NAMES]
    divergence: float | None = None
    try:
        divergence = round(protocol.kl_divergence(actual, expected), 6)
    except ValueError:
        divergence = None
    prior: list[float] = []
    prior_locked = bool(_trajectory_lock_state(connection, beo_id)["locked"])
    for payload in _prior_action_payloads(connection, beo_id):
        previous = payload.get("trajectory_anomaly")
        if not isinstance(previous, dict):
            continue
        value = previous.get("kl_divergence")
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
            prior.append(float(value))
    common = {
        "formula": "L2.7",
        "matched_archetype": archetype,
        "kl_divergence": divergence,
        "baseline_observations": len(prior),
        "anomaly_candidate": None,
        "genesis_confidence_locked": prior_locked,
        "human_review_required": False,
        "status": "insufficient_history",
        "availability": "local_action_vector_vs_archetype_prototype_no_validated_baseline",
        "notice": (
            "A local research metric comparing the action feature distribution with the "
            "matched archetype prototype. It is not a misconduct finding."
        ),
    }
    if len(prior) < TRAJECTORY_MIN_PRIOR:
        return common
    baseline_mean = statistics.fmean(prior)
    baseline_stddev = statistics.pstdev(prior)
    try:
        assessment = protocol.trajectory_anomaly(
            actual, expected, baseline_mean, baseline_stddev, 2.0
        )
    except ValueError:
        common["status"] = "unavailable_divergence_undefined"
        return common
    candidate = bool(assessment["anomaly_candidate"])
    locked = bool(prior_locked or candidate)
    return {
        **common,
        "kl_divergence": assessment["kl_divergence"],
        "baseline_mean": round(assessment["baseline_mean"], 6),
        "baseline_stddev": round(assessment["baseline_stddev"], 6),
        "sigma_threshold": assessment["sigma_threshold"],
        "threshold": round(float(assessment["threshold"]), 6),
        "anomaly_candidate": candidate,
        "genesis_confidence_locked": locked,
        "human_review_required": candidate,
        "status": "research_candidate",
        "availability": "computed_from_local_action_history_vs_archetype_prototype",
    }


def _information_conservation_for_action(
    connection,
    beo_id: str,
    information_gain: float,
    entropy_cost: float,
) -> dict[str, Any]:
    """L0.4 local accounting: carry the previous balance into this action."""
    previous_total = 0.0
    prior = _prior_action_payloads(connection, beo_id, limit=1)
    if prior:
        conservation = prior[-1].get("information_conservation")
        if isinstance(conservation, dict):
            carried = conservation.get("carried_total")
            if isinstance(carried, (int, float)) and not isinstance(carried, bool) and math.isfinite(float(carried)):
                previous_total = max(0.0, float(carried))
    result = protocol.information_conservation(previous_total, information_gain, entropy_cost)
    balance = float(result["total"])
    return {
        "formula": "L0.4",
        "previous_total": round(previous_total, 6),
        "consumed": round(float(information_gain), 6),
        "transformed": round(float(entropy_cost), 6),
        "balance_total": round(balance, 6),
        "carried_total": round(max(0.0, balance), 6),
        "nonnegative": bool(result["nonnegative"]),
        "transformed_nonnegative": bool(result["transformed_nonnegative"]),
        "constraint_satisfied": bool(result["constraint_satisfied"]),
        "basis": "local_action_information_gain_minus_entropy_cost_accounting",
        "notice": (
            "Local accounting units only. This arithmetic does not establish a physical "
            "conservation law or prove that information cannot be lost."
        ),
    }


ACTION_TYPES: dict[str, dict[str, Any]] = {
    "observe": {"label": "Observe", "gain": 0.72, "cost": 0.14, "love": 0.45},
    "document": {"label": "Document", "gain": 1.05, "cost": 0.22, "love": 0.50},
    "build": {"label": "Build", "gain": 1.35, "cost": 0.38, "love": 0.48},
    "repair": {"label": "Repair", "gain": 1.28, "cost": 0.30, "love": 0.62},
    "restore": {"label": "Restore", "gain": 1.24, "cost": 0.28, "love": 0.70},
    "share": {"label": "Share", "gain": 0.78, "cost": 0.12, "love": 0.58},
    "teach": {"label": "Teach", "gain": 1.12, "cost": 0.24, "love": 0.72},
    "care": {"label": "Care", "gain": 1.02, "cost": 0.18, "love": 0.82},
    "verify": {"label": "Verify", "gain": 1.18, "cost": 0.26, "love": 0.52},
    "connect": {"label": "Connect", "gain": 0.82, "cost": 0.10, "love": 0.66},
    "witness": {"label": "Witness", "gain": 0.64, "cost": 0.08, "love": 0.60},
    "governance": {"label": "Governance", "gain": 1.08, "cost": 0.30, "love": 0.55},
}
ACTION_ARCHETYPE_AFFINITY = {
    "observe": "Witness",
    "document": "Teacher",
    "build": "Builder",
    "repair": "Builder",
    "restore": "Steward",
    "share": "Weaver",
    "teach": "Teacher",
    "care": "Healer",
    "verify": "Guardian",
    "connect": "Weaver",
    "witness": "Witness",
    "governance": "Guardian",
}
SIGNAL_THRESHOLD = 0.55
SOURCE_LABELS = {"web", "ussd", "android", "api", "system"}
FUNDING_POLICY_VERSION = "witness-world-funding-policy-v1"
# The blueprint names a depth threshold without a number. Ten local depth
# units is a documented local policy default, not a protocol constant.
FUNDING_DEPTH_THRESHOLD = 10.0
FUNDING_COHERENCE_THRESHOLD = 0.75
FUNDING_NEGATIVE_SPACE_LIMIT = 0.20
FUNDING_LOVE_THRESHOLD = 0.50
# The blueprint uses source archetype names that predate this build's eight
# local archetypes. These aliases make the mapping explicit and auditable.
SOURCE_ARCHETYPE_ALIASES = {
    "CREATOR": "Weaver",
    "INNOVATOR": "Explorer",
    "CULTIVATOR": "Steward",
    "BUILDER": "Builder",
}
ELIGIBLE_LOCAL_ARCHETYPES = tuple(SOURCE_ARCHETYPE_ALIASES.values())


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _bounded(value: Any, label: str = "value") -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a number in [0, 1].")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a number in [0, 1].") from exc
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise ValueError(f"{label} must be a number in [0, 1].")
    return number


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def canonical_beo_id(value: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 68
        or not value.startswith("beo_")
        or any(character not in "0123456789abcdef" for character in value[4:])
    ):
        raise ValueError("A canonical BEO identifier is required.")
    return value


def _clean_text(value: str, label: str, *, minimum: int = 1, maximum: int = 5000) -> str:
    cleaned = " ".join(str(value or "").strip().split())
    if len(cleaned) < minimum:
        raise ValueError(f"{label} must contain at least {minimum} characters.")
    if len(cleaned) > maximum:
        raise ValueError(f"{label} must contain at most {maximum} characters.")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", cleaned):
        raise ValueError(f"{label} contains control characters.")
    return cleaned


def _prior_actions(connection, beo_id: str, limit: int = 240) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT action_type,occurred_at,actor_id,source,information_gain,entropy_cost,"
        "depth_delta,coherence,love_score,negative_space FROM beo_actions "
        "WHERE beo_id=? ORDER BY occurred_at DESC LIMIT ?",
        (beo_id, int(limit)),
    ).fetchall()
    return [dict(row) for row in rows]


def _creation_evidence_count(connection, creation_id: str | None) -> int:
    if not creation_id:
        return 0
    row = connection.execute(
        "SELECT COUNT(*) AS count FROM creation_evidence WHERE creation_id=?",
        (creation_id,),
    ).fetchone()
    return int(row["count"]) if row else 0


def compute_features(
    connection,
    beo_id: str,
    action_type: str,
    *,
    title: str,
    detail: str,
    actor_id: str | None,
    creation_id: str | None,
    source: str,
    evidence_uri: str | None = None,
    overrides: Mapping[str, Any] | None = None,
    occurred_at: str | None = None,
) -> dict[str, float]:
    """Measure the nine action-economy features from the local ledger."""
    now = _parse_time(occurred_at or utc_now())
    prior = _prior_actions(connection, beo_id)
    prior_count = len(prior)
    kinds = {str(row["action_type"]) for row in prior}
    actors = {str(row["actor_id"]) for row in prior if row["actor_id"]}
    if actor_id:
        actors.add(str(actor_id))
    sources = {str(row["source"]) for row in prior if row["source"]}
    sources.add(source)
    times = []
    for row in prior:
        try:
            times.append(_parse_time(row["occurred_at"]))
        except (TypeError, ValueError):
            continue
    times.append(now)
    times.sort()
    span_days = max(0.0, (times[-1] - times[0]).total_seconds() / 86400.0)
    gaps = [
        max(0.0, (right - left).total_seconds() / 86400.0)
        for left, right in zip(times, times[1:])
    ]
    if len(gaps) >= 2 and statistics.mean(gaps) > 0:
        consistency = 1.0 / (1.0 + statistics.pstdev(gaps) / statistics.mean(gaps))
    else:
        consistency = 0.5
    recent_cutoff = now.timestamp() - 86400.0
    recent_actions = 0
    for row in prior:
        try:
            if _parse_time(row["occurred_at"]).timestamp() >= recent_cutoff:
                recent_actions += 1
        except (TypeError, ValueError):
            continue
    evidence_count = _creation_evidence_count(connection, creation_id)
    filled = [
        bool(title),
        len(detail) >= 24,
        bool(creation_id),
        bool(evidence_uri),
        source in SOURCE_LABELS,
    ]
    kind_count = sum(1 for row in prior if row["action_type"] == action_type)
    values = {
        "frequency": min(1.0, 0.25 + (prior_count + 1) / 16.0),
        "diversity": min(1.0, len(kinds | {action_type}) / 6.0),
        "persistence": min(1.0, (span_days + 1.0) / 30.0),
        "reciprocity": min(1.0, len(actors) / 5.0) if actors else 0.1,
        "novelty": 1.0 if action_type not in kinds else 0.3 + 0.5 / (1.0 + kind_count),
        "consistency": min(1.0, consistency),
        "context_richness": min(1.0, 0.2 + 0.16 * sum(filled)),
        "evidence_quality": min(
            1.0,
            0.22
            + min(0.42, len(detail) / 1200.0)
            + (0.18 if evidence_uri else 0.0)
            + (0.18 if evidence_count else 0.0),
        ),
        # Source negative space means an expected pattern is absent. Before a
        # BEO has any history there is no expectation to violate; after history
        # exists, recent inactivity increases the absence score. Lower is
        # better, matching the blueprint's negative_space_score < 0.20 gate.
        "negative_space": 0.0 if not prior else max(
            0.0, 1.0 - min(1.0, (recent_actions + 1) / 15.0)
        ),
    }
    if overrides:
        for name, value in overrides.items():
            if name not in FEATURE_NAMES:
                raise ValueError(f"Unknown behavioural feature: {name}")
            values[name] = _bounded(value, name)
    return {name: round(values[name], 6) for name in FEATURE_NAMES}


def _coherence(features: Mapping[str, float]) -> float:
    values = [
        max(1e-6, 1.0 - _bounded(features["negative_space"], "negative_space"))
        if name == "negative_space"
        else max(1e-6, _bounded(features[name], name))
        for name in FEATURE_NAMES
    ]
    return math.prod(values) ** (1.0 / len(values))


def _love_score(features: Mapping[str, float], action_type: str) -> float:
    # Absence is subtractive: a structured absence lowers the prosocial score.
    presence = 1.0 - features["negative_space"]
    score = (
        0.30 * features["reciprocity"]
        + 0.25 * presence
        + 0.20 * features["context_richness"]
        + 0.15 * features["consistency"]
        + 0.10 * features["diversity"]
    )
    if action_type in {"care", "teach", "repair", "restore", "witness", "connect"}:
        score = 0.8 * score + 0.2
    # Wire the per-action-type love prior from ACTION_TYPES into the score.
    base_love = float(ACTION_TYPES.get(action_type, {}).get("love", 0.5))
    score = 0.85 * score + 0.15 * base_love
    return round(min(1.0, max(0.0, score)), 6)


def _archetype(features: Mapping[str, float], action_type: str, coherence: float, love: float) -> str:
    presence = 1.0 - features["negative_space"]
    scores = {
        "Steward": 0.34 * presence + 0.24 * features["persistence"] + 0.22 * love + 0.20 * coherence,
        "Builder": 0.34 * features["persistence"] + 0.24 * features["evidence_quality"] + 0.22 * coherence + 0.20 * features["frequency"],
        "Witness": 0.34 * features["consistency"] + 0.24 * features["evidence_quality"] + 0.22 * coherence + 0.20 * features["novelty"],
        "Weaver": 0.34 * features["reciprocity"] + 0.26 * features["diversity"] + 0.22 * love + 0.18 * coherence,
        "Teacher": 0.34 * features["context_richness"] + 0.26 * features["evidence_quality"] + 0.22 * coherence + 0.18 * features["persistence"],
        "Guardian": 0.32 * features["evidence_quality"] + 0.28 * features["consistency"] + 0.22 * coherence + 0.18 * presence,
        "Healer": 0.40 * love + 0.24 * presence + 0.18 * coherence + 0.18 * features["context_richness"],
        "Explorer": 0.34 * features["novelty"] + 0.26 * features["diversity"] + 0.22 * coherence + 0.18 * features["frequency"],
    }
    affinity = ACTION_ARCHETYPE_AFFINITY.get(action_type)
    if affinity:
        scores[affinity] += 0.18
    return max(scores, key=scores.get)


def cohesion(features: Mapping[str, float]) -> float:
    """A small helper used by archetype scoring without inventing a new score."""
    return math.fsum(
        1.0 - _bounded(features[name], name)
        if name == "negative_space"
        else _bounded(features[name], name)
        for name in FEATURE_NAMES
    ) / len(FEATURE_NAMES)


def _brt_phase(timestamp: datetime) -> str:
    hour = (timestamp.timestamp() % 86400) / 3600.0
    if hour < 5:
        return "NIGHT"
    if hour < 8:
        return "DAWN"
    if hour < 12:
        return "MORNING"
    if hour < 15:
        return "MIDDAY"
    if hour < 18:
        return "AFTERNOON"
    if hour < 21:
        return "DUSK"
    return "NIGHT"


def _signal_type(coherence: float, depth: float, love: float) -> str:
    if coherence >= SIGNAL_THRESHOLD and depth >= 1.0 and love >= 0.45:
        return "TRION_SIGNAL"
    if coherence >= SIGNAL_THRESHOLD:
        return "PARTIAL_SIGNAL"
    return "SILENCE"


def _profile_stats(connection, beo_id: str) -> dict[str, Any]:
    row = connection.execute(
        "SELECT COUNT(*) AS actions, COALESCE(SUM(depth_delta),0) AS depth, "
        "COALESCE(AVG(coherence),0) AS coherence, COALESCE(AVG(love_score),0) AS love, "
        "COALESCE(AVG(negative_space),0) AS negative_space, MAX(occurred_at) AS last_action_at "
        "FROM beo_actions WHERE beo_id=?",
        (beo_id,),
    ).fetchone()
    return {
        "action_count": int(row["actions"] or 0),
        "depth": float(row["depth"] or 0.0),
        "coherence": float(row["coherence"] or 0.0),
        "love_score": float(row["love"] or 0.0),
        "negative_space": float(row["negative_space"] or 0.0),
        "last_action_at": row["last_action_at"],
    }


def _source_archetype(archetype: str | None) -> str | None:
    for source_name, local_name in SOURCE_ARCHETYPE_ALIASES.items():
        if archetype == local_name:
            return source_name
    return None


def behavioral_hashes_for(connection, beo_id: str, limit: int = 100) -> list[dict[str, Any]]:
    """Return L0.1 Behavioral Hashes stored in Akashic payloads, reverified.

    Hashes live inside the append-only Akashic entries (single source of
    truth); this reads them back and recomputes each dual-strand digest so
    callers get a tamper check, not just stored values.
    """
    canonical_beo_id(beo_id)
    limit = max(1, min(int(limit), 200))
    rows = connection.execute(
        "SELECT sequence,kind,payload_json,chain_hash,occurred_at FROM akashic_entries "
        "WHERE beo_id=? AND (kind LIKE 'action.%' OR kind='investment.recorded') "
        "ORDER BY sequence ASC LIMIT ?",
        (beo_id, limit),
    ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            continue
        signature = payload.get("behavioral_hash")
        event = payload.get("behavioral_hash_event")
        if not isinstance(signature, dict) or not isinstance(event, dict):
            continue
        try:
            verified = bool(protocol.verify_behavioral_hash(event, signature))
        except (ValueError, TypeError):
            verified = False
        result.append(
            {
                "sequence": int(row["sequence"]),
                "kind": row["kind"],
                "occurred_at": row["occurred_at"],
                "chain_hash": row["chain_hash"],
                "event_type": event.get("event_type"),
                "sense": signature.get("sense"),
                "antisense": signature.get("antisense"),
                "payload_hash": signature.get("payload_hash"),
                "verified": verified,
            }
        )
    return result


def _eligibility_from_values(
    beo_id: str,
    *,
    depth: Any,
    coherence: Any,
    love_score: Any,
    negative_space: Any,
    archetype: str | None,
    visibility: str,
    has_profile: bool,
    master_snapshot_coherence: Any = None,
    depth_threshold: float = FUNDING_DEPTH_THRESHOLD,
    coherence_threshold: float = FUNDING_COHERENCE_THRESHOLD,
    negative_space_limit: float = FUNDING_NEGATIVE_SPACE_LIMIT,
    love_threshold: float = FUNDING_LOVE_THRESHOLD,
) -> dict[str, Any]:
    """Evaluate the blueprint's funding and auto-connect gate.

    The returned label is a local policy candidate only. It is not a
    certification, identity verification, or a claim that the entity is a
    ``TRION_VERIFIED_CREATOR``.
    """
    values = {
        "depth": float(depth or 0.0),
        "coherence": float(coherence or 0.0),
        "love_score": float(love_score or 0.0),
        "negative_space": float(negative_space or 0.0),
    }
    checks = {
        "profile_present": bool(has_profile),
        "public_entity": visibility == "public",
        "depth_above_threshold": values["depth"] > depth_threshold,
        "coherence_above_threshold": values["coherence"] > coherence_threshold,
        "negative_space_below_limit": values["negative_space"] < negative_space_limit,
        "love_above_threshold": values["love_score"] > love_threshold,
        "archetype_in_blueprint_set": archetype in ELIGIBLE_LOCAL_ARCHETYPES,
    }
    eligible = all(checks.values())
    return {
        "beo_id": beo_id,
        "policy_version": FUNDING_POLICY_VERSION,
        "eligible": eligible,
        "checks": checks,
        "values": {
            **values,
            "archetype": archetype,
            "source_archetype": _source_archetype(archetype),
            "coherence_basis": "local_action_coherence_average",
            "master_snapshot_coherence": (
                float(master_snapshot_coherence) if master_snapshot_coherence is not None else None
            ),
        },
        "thresholds": {
            "depth": depth_threshold,
            "coherence": coherence_threshold,
            "negative_space": negative_space_limit,
            "love_score": love_threshold,
        },
        "threshold_operators": {
            "depth": ">",
            "coherence": ">",
            "negative_space": "<",
            "love_score": ">",
        },
        "source_archetypes": dict(SOURCE_ARCHETYPE_ALIASES),
        "certification_label": "LOCAL_POLICY_CANDIDATE" if eligible else None,
        "certification_status": "local_policy_only_not_identity_verified",
        "auto_connect_candidate": eligible,
        "auto_fund_candidate": eligible,
        "funding_share_pct": None,
        "funding_share_basis": "unavailable_no_projected_value",
        "notice": (
            "Eligibility is a deterministic comparison over local records. It does not verify "
            "identity, credentials, real-world impact, or creator status."
        ),
    }


def funding_eligibility(
    connection,
    beo_id: str,
    *,
    depth_threshold: float = FUNDING_DEPTH_THRESHOLD,
    coherence_threshold: float = FUNDING_COHERENCE_THRESHOLD,
    negative_space_limit: float = FUNDING_NEGATIVE_SPACE_LIMIT,
    love_threshold: float = FUNDING_LOVE_THRESHOLD,
) -> dict[str, Any]:
    canonical_beo_id(beo_id)
    thresholds = {
        "depth_threshold": float(depth_threshold),
        "coherence_threshold": float(coherence_threshold),
        "negative_space_limit": float(negative_space_limit),
        "love_threshold": float(love_threshold),
    }
    if any(not math.isfinite(value) or value < 0 for value in thresholds.values()):
        raise ValueError("Eligibility thresholds must be finite and non-negative.")
    if any(not 0.0 <= thresholds[name] <= 1.0 for name in ("coherence_threshold", "negative_space_limit", "love_threshold")):
        raise ValueError("Coherence, negative-space and Love thresholds must be in [0, 1].")
    entity = connection.execute(
        "SELECT beo_id,visibility FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
        (beo_id,),
    ).fetchone()
    profile = connection.execute(
        "SELECT depth,coherence,love_score,negative_space,archetype FROM beo_profiles WHERE beo_id=?",
        (beo_id,),
    ).fetchone()
    snapshot_coherence = None
    try:
        snapshot = beo.latest_snapshot(connection, beo_id)
        snapshot_coherence = snapshot.get("coherence") if snapshot else None
    except (ValueError, KeyError):
        snapshot_coherence = None
    return _eligibility_from_values(
        beo_id,
        depth=profile["depth"] if profile else None,
        coherence=profile["coherence"] if profile else None,
        love_score=profile["love_score"] if profile else None,
        negative_space=profile["negative_space"] if profile else None,
        archetype=profile["archetype"] if profile else None,
        visibility=entity["visibility"] if entity else "missing",
        has_profile=profile is not None,
        master_snapshot_coherence=snapshot_coherence,
        depth_threshold=float(depth_threshold),
        coherence_threshold=float(coherence_threshold),
        negative_space_limit=float(negative_space_limit),
        love_threshold=float(love_threshold),
    )


def _entity_kind_values(kind: str) -> list[str]:
    """Canonical kind plus legacy stored spellings that must also match."""
    canonical = beo.canonical_entity_kind(kind)
    values = [canonical]
    if canonical == "AI Agent":
        values.append("AI agent")
    return values


def _entropy_proxy(features_json: Any) -> tuple[float, float, float]:
    """Return (entropy, novelty, diversity) from a stored action feature JSON.

    Entropy here is a local profile proxy: the mean of the latest action's
    novelty and diversity features. It is not a sensor measurement.
    """
    try:
        features = json.loads(features_json or "{}")
    except (TypeError, ValueError):
        features = {}
    if not isinstance(features, dict):
        features = {}

    def _clamped(name: str) -> float:
        try:
            value = float(features.get(name) or 0.0)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, value)) if math.isfinite(value) else 0.0

    novelty = _clamped("novelty")
    diversity = _clamped("diversity")
    return round((novelty + diversity) / 2.0, 6), novelty, diversity


def _match_score(source: Mapping[str, Any], candidate: Mapping[str, Any]) -> tuple[float, dict[str, float]]:
    """APP-7 co-creator match score (build prompt §4.8), exact weights.

    Match = 0.30·DomainOverlap + 0.20·ArchetypeComplementarity
          + 0.20·min(C_a, C_b) + 0.15·Resonance(L0.3)
          + 0.15·GeographyLanguagePracticality
    Domains come from public creations; resonance is L0.3 shared-frequency.
    """
    source_domains = {str(d).casefold() for d in (source.get("domains") or []) if str(d).strip()}
    candidate_domains = {str(d).casefold() for d in (candidate.get("domains") or []) if str(d).strip()}
    shared = source_domains & candidate_domains
    union = source_domains | candidate_domains
    domain_overlap = len(shared) / len(union) if union else 0.0
    resonance = 1.0 if shared else 0.0
    source_archetype = source.get("archetype")
    candidate_archetype = candidate.get("archetype")
    if source_archetype and source_archetype == candidate_archetype:
        archetype_complementarity = 1.0
    elif source_archetype and candidate_archetype:
        archetype_complementarity = 0.72
    else:
        archetype_complementarity = 0.40
    min_coherence = min(
        max(0.0, min(1.0, float(source.get("coherence") or 0.0))),
        max(0.0, min(1.0, float(candidate.get("coherence") or 0.0))),
    )
    source_location = str(source.get("location") or "").strip()
    candidate_location = str(candidate.get("location") or "").strip()
    if source_location and candidate_location:
        geography = 1.0 if source_location.casefold() == candidate_location.casefold() else 0.6
    else:
        geography = 0.35
    components = {
        "domain_overlap": domain_overlap,
        "archetype_complementarity": archetype_complementarity,
        "min_coherence": min_coherence,
        "resonance": resonance,
        "geography_practicality": geography,
    }
    score = (
        0.30 * domain_overlap
        + 0.20 * archetype_complementarity
        + 0.20 * min_coherence
        + 0.15 * resonance
        + 0.15 * geography
    )
    return round(min(1.0, max(0.0, score)), 6), components


def connection_matches(
    connection,
    beo_id: str,
    *,
    limit: int = 8,
    entity_kind: str | None = None,
    archetype: str | None = None,
    domain: str | None = None,
) -> list[dict[str, Any]]:
    """Suggest public co-creators, buyers, partners and investors.

    These are local candidate suggestions with provenance. The function does
    not contact anyone, create a contract, verify a counterparty, or move
    value. Optional archetype/domain/entity-kind filters implement the
    capability query described in the Action economy document (for example,
    find BEOs with a proven history in a domain).
    """
    canonical_beo_id(beo_id)
    limit = max(1, min(int(limit), 25))
    kind_values = _entity_kind_values(entity_kind) if entity_kind else []
    if archetype is not None and archetype not in ARCHETYPE_NAMES:
        raise ValueError("Unknown archetype.")
    domain_value = _clean_text(domain, "Domain", maximum=60) if domain and str(domain).strip() else None
    source_row = connection.execute(
        "SELECT e.beo_id,e.display_name,e.entity_kind,e.visibility,p.depth,p.coherence,"
        "p.love_score,p.negative_space,p.archetype,p.signal_type,p.action_count,"
        "(SELECT features_json FROM beo_actions ba WHERE ba.beo_id=e.beo_id "
        "ORDER BY occurred_at DESC LIMIT 1) AS latest_features_json "
        "FROM entities e LEFT JOIN beo_profiles p ON p.beo_id=e.beo_id "
        "WHERE e.beo_id=? ORDER BY e.is_profile DESC, e.created_at ASC LIMIT 1",
        (beo_id,),
    ).fetchone()
    if source_row is None:
        raise ValueError("The BEO does not exist.")
    source = dict(source_row)
    source["entropy"], source["novelty"], source["diversity"] = _entropy_proxy(
        source.pop("latest_features_json", None)
    )
    source_eligibility = funding_eligibility(connection, beo_id)
    clauses = ["e.visibility='public'", "e.beo_id<>?"]
    parameters: list[Any] = [beo_id]
    if kind_values:
        clauses.append(f"e.entity_kind IN ({','.join('?' * len(kind_values))})")
        parameters.extend(kind_values)
    if archetype:
        clauses.append("p.archetype=?")
        parameters.append(archetype)
    if domain_value:
        clauses.append(
            "EXISTS (SELECT 1 FROM creations dc WHERE dc.beo_id=e.beo_id "
            "AND lower(dc.domain)=lower(?) AND dc.visibility='public')"
        )
        parameters.append(domain_value)
    rows = connection.execute(
        "SELECT e.beo_id,e.display_name,e.entity_kind,e.location,e.visibility,"
        "p.depth,p.coherence,p.love_score,p.negative_space,p.archetype,p.signal_type,p.action_count,"
        "(SELECT features_json FROM beo_actions ba WHERE ba.beo_id=e.beo_id "
        "ORDER BY occurred_at DESC LIMIT 1) AS latest_features_json "
        "FROM entities e JOIN beo_profiles p ON p.beo_id=e.beo_id "
        f"WHERE {' AND '.join(clauses)} ORDER BY e.created_at DESC LIMIT 200",
        parameters,
    ).fetchall()
    domain_ids = [beo_id] + [row["beo_id"] for row in rows]
    domains_by_beo: dict[str, list[str]] = {}
    if domain_ids:
        placeholders = ",".join("?" * len(domain_ids))
        for domain_row in connection.execute(
            f"SELECT beo_id,domain FROM creations WHERE visibility='public' AND beo_id IN ({placeholders})",
            domain_ids,
        ).fetchall():
            domains_by_beo.setdefault(domain_row["beo_id"], []).append(str(domain_row["domain"]))
    source["domains"] = sorted({d.casefold() for d in domains_by_beo.get(beo_id, [])})
    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for row in rows:
        candidate = dict(row)
        if candidate["beo_id"] in seen:
            continue
        seen.add(candidate["beo_id"])
        candidate["entropy"], candidate["novelty"], candidate["diversity"] = _entropy_proxy(
            candidate.pop("latest_features_json", None)
        )
        candidate["domains"] = sorted(
            {d.casefold() for d in domains_by_beo.get(candidate["beo_id"], [])}
        )
        score, components = _match_score(source, candidate)
        candidate_eligibility = _eligibility_from_values(
            candidate["beo_id"],
            depth=candidate.get("depth"),
            coherence=candidate.get("coherence"),
            love_score=candidate.get("love_score"),
            negative_space=candidate.get("negative_space"),
            archetype=candidate.get("archetype"),
            visibility=candidate.get("visibility", "public"),
            has_profile=True,
        )
        if source_eligibility["eligible"]:
            if candidate_eligibility["eligible"]:
                roles = ["partner_candidate", "buyer_candidate", "investor_candidate"]
            else:
                roles = ["partner_candidate", "co_creator_candidate"]
        else:
            roles = ["co_creator_candidate"]
            if float(candidate.get("depth") or 0.0) > float(source.get("depth") or 0.0):
                roles.append("mentor_candidate")
        reasons = [
            "shared_domain" if components["domain_overlap"] >= 0.50 else "domain_gap",
            "archetype_complementarity" if components["archetype_complementarity"] >= 0.72 else "archetype_difference",
            "coherence_floor_met" if components["min_coherence"] >= 0.70 else "coherence_below_floor",
            "resonant_frequency" if components["resonance"] >= 1.0 else "no_shared_frequency",
            "practical_geography" if components["geography_practicality"] >= 0.60 else "geography_unknown",
        ]
        candidates.append({
            "beo_id": candidate["beo_id"],
            "display_name": candidate.get("display_name"),
            "entity_kind": candidate.get("entity_kind"),
            "location": candidate.get("location"),
            "archetype": candidate.get("archetype"),
            "signal_type": candidate.get("signal_type"),
            "depth": float(candidate.get("depth") or 0.0),
            "coherence": float(candidate.get("coherence") or 0.0),
            "love_score": float(candidate.get("love_score") or 0.0),
            "entropy": float(candidate.get("entropy") or 0.0),
            "novelty": float(candidate.get("novelty") or 0.0),
            "diversity": float(candidate.get("diversity") or 0.0),
            "domains": candidate.get("domains") or [],
            "score": score,
            "components": components,
            "suggested_roles": roles,
            "reasons": reasons,
            "candidate_funding_eligibility": candidate_eligibility["eligible"],
            "local_candidate_only": True,
        })
    candidates.sort(key=lambda item: (-item["score"], item["beo_id"]))
    return candidates[:limit]


def automatic_policy(connection, beo_id: str) -> dict[str, Any]:
    """Return the blueprint's automatic policy as local, non-executed proposals."""
    eligibility = funding_eligibility(connection, beo_id)
    matches = connection_matches(connection, beo_id, limit=5)
    proposals: list[dict[str, Any]] = []
    if eligibility["eligible"]:
        proposals.extend(
            [
                {
                    "action": "auto_connect",
                    "status": "candidates_available",
                    "targets": [item["beo_id"] for item in matches],
                    "execution": "not_executed_no_outbound_contact",
                },
                {
                    "action": "auto_certify",
                    "status": "local_policy_candidate",
                    "label": "LOCAL_POLICY_CANDIDATE",
                    "claim": "not_identity_verified",
                    "execution": "label_only",
                },
                {
                    "action": "auto_fund",
                    "status": "eligible_for_creator_funding_bucket",
                    "share_pct": None,
                    "share_basis": "unavailable_no_projected_value",
                    "execution": "requires_love_protocol_allocation_and_projected_value",
                },
            ]
        )
    return {
        "beo_id": beo_id,
        "policy_version": FUNDING_POLICY_VERSION,
        "eligibility": eligibility,
        "proposals": proposals,
        "matches": matches,
        "execution_enabled": False,
        "notice": (
            "Auto-connect, auto-certify and auto-fund are deterministic policy proposals in this "
            "build. No outbound contact, identity certification, payment, or transfer occurs."
        ),
    }


def _moat(
    connection,
    beo_id: str,
    *,
    depth: float,
    coherence: float,
    evidence_quality: float,
    extra_actor: str | None = None,
    extra_source: str | None = None,
) -> dict[str, Any]:
    stats = _action_stats(connection, beo_id)
    elapsed_years = max(1.0 / 365.0, stats["span_days"] / 365.0)
    actors = max(stats["actors"], 1 if extra_actor else 0)
    sources = max(stats["sources"], 1 if extra_source else 0)
    factors = {
        "depth": min(1.0, depth / 25.0),
        "quality": max(0.0, min(1.0, coherence)),
        "regulatory": 0.62,
        "cross_chain": min(1.0, sources / 3.0),
        "falsification": max(0.0, min(1.0, evidence_quality)),
        "network": min(1.0, actors / 8.0),
    }
    result = protocol.moat_value(factors, elapsed_years)
    result["factors"] = factors
    result["factor_basis"] = {
        "depth": "local_depth_units_normalized_capped_at_25",
        "quality": "local_action_coherence_average",
        "regulatory": "unmeasured_local_assumption_0.62_not_a_spec_measurement",
        "cross_chain": "local_distinct_sources_capped_at_3",
        "falsification": "evidence_quality_proxy",
        "network": "local_distinct_actors_capped_at_8",
    }
    result["notice"] = (
        "Moat values are a deterministic research calculation over local records with "
        "documented local normalizations; the regulatory factor is an unmeasured local "
        "assumption. They are not a market valuation or a guarantee of durability."
    )
    return result


def _action_stats(connection, beo_id: str) -> dict[str, Any]:
    rows = connection.execute(
        "SELECT actor_id,source,occurred_at FROM beo_actions WHERE beo_id=? "
        "ORDER BY occurred_at ASC LIMIT 1000",
        (beo_id,),
    ).fetchall()
    actors = {str(row["actor_id"]) for row in rows if row["actor_id"]}
    sources = {str(row["source"]) for row in rows if row["source"]}
    span_days = 0.0
    if rows:
        try:
            span_days = max(
                0.0,
                (_parse_time(rows[-1]["occurred_at"]) - _parse_time(rows[0]["occurred_at"])).total_seconds()
                / 86400.0,
            )
        except (TypeError, ValueError):
            span_days = 0.0
    return {
        "actions": len(rows),
        "actors": len(actors),
        "sources": len(sources),
        "span_days": span_days,
    }


def _upsert_profile(
    connection,
    beo_id: str,
    *,
    depth: float,
    coherence: float,
    love: float,
    negative_space: float,
    archetype: str,
    signal_type: str,
    brt_phase: str,
    moat_factor: float,
    moat_multiplier: float,
    action_count: int,
    last_action_at: str,
) -> None:
    current = connection.execute(
        "SELECT sequence,funded_units FROM beo_profiles WHERE beo_id=?", (beo_id,)
    ).fetchone()
    sequence = (int(current["sequence"]) if current else 0) + 1
    funded = int(current["funded_units"]) if current else 0
    connection.execute(
        "INSERT INTO beo_profiles(beo_id,sequence,depth,coherence,love_score,negative_space,"
        "archetype,signal_type,brt_phase,moat_factor,moat_multiplier,action_count,funded_units,"
        "last_action_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(beo_id) DO UPDATE SET sequence=excluded.sequence,depth=excluded.depth,"
        "coherence=excluded.coherence,love_score=excluded.love_score,"
        "negative_space=excluded.negative_space,archetype=excluded.archetype,"
        "signal_type=excluded.signal_type,brt_phase=excluded.brt_phase,"
        "moat_factor=excluded.moat_factor,moat_multiplier=excluded.moat_multiplier,"
        "action_count=excluded.action_count,funded_units=excluded.funded_units,"
        "last_action_at=excluded.last_action_at,updated_at=excluded.updated_at",
        (
            beo_id,
            sequence,
            depth,
            coherence,
            love,
            negative_space,
            archetype,
            signal_type,
            brt_phase,
            moat_factor,
            moat_multiplier,
            action_count,
            funded,
            last_action_at,
            utc_now(),
        ),
    )
    # Keep creation rows' denormalized depth/coherence in sync so creation
    # endpoints stop returning permanent NULLs for active BEOs.
    connection.execute(
        "UPDATE creations SET depth=?,coherence=? WHERE beo_id=?",
        (depth, coherence, beo_id),
    )


def rotate_genesis_snapshot(
    connection,
    beo_id: str,
    at: str | None = None,
) -> dict[str, Any]:
    """Seed the genomic key for a BEO that has no behavioural action yet."""
    canonical_beo_id(beo_id)
    key = living_security.latest_key(connection, beo_id)
    if key is None:
        key = living_security.rotate_key(
            connection,
            beo_id,
            event_type="security.genesis",
            actor_id=None,
        )
    try:
        beo.compute_snapshot(connection, beo_id, threshold=SIGNAL_THRESHOLD)
    except (ValueError, KeyError):
        pass
    return key


def record_action(
    connection,
    *,
    beo_id: str,
    action_type: str,
    title: str,
    detail: str = "",
    actor_id: str | None = None,
    creation_id: str | None = None,
    source: str = "web",
    evidence_uri: str | None = None,
    features: Mapping[str, Any] | None = None,
    is_public: bool = True,
    occurred_at: str | None = None,
) -> dict[str, Any]:
    """Append a witnessed action and return its BEO state.

    The action row, Akashic entry, genomic key generation, BEO snapshot, and
    moat snapshot are written in one transaction by the caller's connection.
    """
    canonical_beo_id(beo_id)
    if action_type not in ACTION_TYPES:
        raise ValueError("Unknown action type.")
    if source not in SOURCE_LABELS:
        raise ValueError("Unknown action source.")
    title = _clean_text(title, "Action title", minimum=3, maximum=140)
    detail = _clean_text(detail, "Action detail", minimum=0, maximum=5000) if detail else ""
    if creation_id:
        creation = connection.execute(
            "SELECT id,beo_id,entity_id,title,author_id FROM creations WHERE id=?",
            (creation_id,),
        ).fetchone()
        if creation is None:
            raise ValueError("The linked creation does not exist.")
        if creation["beo_id"] != beo_id:
            # A creation can be witnessed by another BEO, but the action still
            # belongs to the acting BEO. Keep the link only when it is coherent.
            creation_id = None
    entity = connection.execute(
        "SELECT beo_id FROM entities WHERE beo_id=? LIMIT 1", (beo_id,)
    ).fetchone()
    ledger_count = connection.execute(
        "SELECT COUNT(*) AS count FROM akashic_entries WHERE beo_id=?", (beo_id,)
    ).fetchone()["count"]
    if entity is None and not ledger_count:
        raise ValueError("No BEO entity exists for this identifier.")
    happened_at = occurred_at or utc_now()
    now = _parse_time(happened_at)
    measured = compute_features(
        connection,
        beo_id,
        action_type,
        title=title,
        detail=detail,
        actor_id=actor_id,
        creation_id=creation_id,
        source=source,
        evidence_uri=evidence_uri,
        overrides=features,
        occurred_at=happened_at,
    )
    coherence = round(_coherence(measured), 6)
    love = _love_score(measured, action_type)
    meta = ACTION_TYPES[action_type]
    information_gain = round(
        max(
            0.0,
            min(
                5.0,
                meta["gain"]
                * (0.6 + 0.6 * coherence)
                * (0.7 + 0.5 * measured["evidence_quality"]),
            ),
        ),
        6,
    )
    entropy_cost = round(
        max(
            0.0,
            min(
                5.0,
                meta["cost"] * (1.2 - 0.5 * measured["negative_space"]),
            ),
        ),
        6,
    )
    depth_delta = round(max(0.0, information_gain - entropy_cost), 6)

    key = living_security.latest_key(connection, beo_id)
    if key is None:
        key = living_security.rotate_key(
            connection, beo_id, event_type="security.genesis", actor_id=actor_id
        )
    key = living_security.rotate_key(
        connection,
        beo_id,
        event_type=f"action.{action_type}",
        context=f"{title}|{creation_id or ''}",
        actor_id=actor_id,
    )
    action_id = "act_" + secrets.token_hex(16)
    archetype = _archetype(measured, action_type, coherence, love)
    signal_type = _signal_type(coherence, depth_delta, love)
    brt_phase = _brt_phase(now)
    bh_event, behavioral_hash = _behavioral_hash_for_action(
        connection,
        beo_id=beo_id,
        action_type=action_type,
        measured=measured,
        information_gain=information_gain,
        creation_id=creation_id,
        source=source,
        happened_at=happened_at,
    )
    feature_vector = [measured[name] for name in FEATURE_NAMES]
    matches = archetype_matches(measured)
    depth_before = _profile_stats(connection, beo_id)["depth"]
    trajectory = _trajectory_anomaly(connection, beo_id, measured, matches)
    conf_genesis_locked = bool(trajectory["genesis_confidence_locked"])
    if conf_genesis_locked:
        lock_state = _trajectory_lock_state(connection, beo_id)
        frozen = lock_state.get("lock_conf_genesis")
        if isinstance(frozen, (int, float)) and not isinstance(frozen, bool) and math.isfinite(float(frozen)):
            conf_genesis = float(frozen)
        else:
            conf_genesis = protocol.genesis_confidence(depth_before, GENESIS_LAMBDA)
    else:
        conf_genesis = protocol.genesis_confidence(depth_before + depth_delta, GENESIS_LAMBDA)
    conservation = _information_conservation_for_action(
        connection, beo_id, information_gain, entropy_cost
    )
    # L1.1/L1.2 + L0.5, computed before the Akashic payload is sealed.
    richness_features = {
        name: (1.0 - float(value) if name == "negative_space" else float(value))
        for name, value in measured.items()
    }
    physical_richness = _physical_richness(richness_features)
    manipulation = protocol.manipulation_fingerprints(
        _local_manipulation_observations(
            connection, beo_id, actor_id=actor_id, now=now
        )
    )
    physical_adjusted = protocol.adjusted_physical(
        physical_richness, float(manipulation["score"])
    )
    selection = protocol.signal_selection(information_gain, entropy_cost, 1.0)
    payload = {
        "action_id": action_id,
        "beo_id": beo_id,
        "action_type": action_type,
        "title": title,
        "detail_digest": akashic.payload_digest({"detail": detail}) if detail else None,
        "creation_id": creation_id,
        "features": measured,
        "coherence": coherence,
        "love_score": love,
        "information_gain": information_gain,
        "entropy_cost": entropy_cost,
        "depth_delta": depth_delta,
        "signal_type": signal_type,
        "archetype": archetype,
        "source": source,
        "evidence_uri": evidence_uri,
        "genomic_generation": key["generation"],
        "behavioral_hash": behavioral_hash,
        "behavioral_hash_event": bh_event,
        "feature_vector": feature_vector,
        "archetype_matches": matches,
        "conf_genesis": conf_genesis,
        "physical_richness": physical_richness,
        "physical_adjusted": physical_adjusted,
        "manipulation_score": float(manipulation["score"]),
        "manipulation_alerts": manipulation["alerts"],
        "signal_selected": bool(selection["selected"]),
        "selection_ratio": selection["ratio"],
        "trajectory_anomaly": trajectory,
        "conf_genesis_locked": conf_genesis_locked,
        "information_conservation": conservation,
    }
    entry = akashic_store.append_entry(
        connection,
        beo_id=beo_id,
        kind=f"action.{action_type}",
        payload=payload,
        information_gain=information_gain,
        entropy_cost=entropy_cost,
        actor_id=actor_id,
        is_public=bool(is_public),
        occurred_at=happened_at,
    )
    stats = _profile_stats(connection, beo_id)
    moat = _moat(
        connection,
        beo_id,
        depth=stats["depth"] + depth_delta,
        coherence=coherence,
        evidence_quality=measured["evidence_quality"],
        extra_actor=actor_id,
        extra_source=source,
    )
    connection.execute(
        "INSERT INTO beo_actions(id,beo_id,actor_id,creation_id,action_type,title,detail,"
        "source,features_json,information_gain,entropy_cost,depth_delta,love_score,"
        "negative_space,coherence,signal_type,archetype,brt_phase,moat_json,"
        "genomic_signature,occurred_at,is_public,akashic_sequence) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            action_id,
            beo_id,
            actor_id,
            creation_id,
            action_type,
            title,
            detail,
            source,
            json.dumps(measured, sort_keys=True, separators=(",", ":")),
            information_gain,
            entropy_cost,
            depth_delta,
            love,
            measured["negative_space"],
            coherence,
            signal_type,
            archetype,
            brt_phase,
            json.dumps(
                {"factor": moat["moat_factor"], "multiplier": moat["multiplier"], "factors": moat["factors"]},
                sort_keys=True,
                separators=(",", ":"),
            ),
            key["key_digest"],
            happened_at,
            bool(is_public),
            entry["sequence"],
        ),
    )
    stats = _profile_stats(connection, beo_id)
    cumulative_signal = _signal_type(stats["coherence"], stats["depth"], stats["love_score"])
    _upsert_profile(
        connection,
        beo_id,
        depth=stats["depth"],
        coherence=stats["coherence"],
        love=stats["love_score"],
        negative_space=stats["negative_space"],
        archetype=archetype,
        signal_type=cumulative_signal,
        brt_phase=brt_phase,
        moat_factor=float(moat["moat_factor"]),
        moat_multiplier=float(moat["multiplier"]),
        action_count=stats["action_count"],
        last_action_at=stats["last_action_at"] or happened_at,
    )
    connection.execute(
        "INSERT INTO moat_snapshots(id,beo_id,moat_factor,multiplier,factors_json,"
        "elapsed_years,depth,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (
            "moat_" + secrets.token_hex(16),
            beo_id,
            float(moat["moat_factor"]),
            float(moat["multiplier"]),
            json.dumps(moat["factors"], sort_keys=True, separators=(",", ":")),
            float(moat["elapsed_years"]),
            stats["depth"],
            happened_at,
        ),
    )
    snapshot = None
    try:
        # Plane proxies are labelled local stand-ins until the validator
        # panel (Sigma), annotation network (K), and ANIMA estimators land:
        # mental=context richness, spiritual=presence, conscious=consistency,
        # anima=reciprocity. Physical is the real L1.1/L1.2 computation.
        snapshot = beo.compute_snapshot(
            connection,
            beo_id,
            planes={
                "physical": physical_adjusted,
                "mental": measured["context_richness"],
                "spiritual": 1.0 - measured["negative_space"],
                "conscious": measured["consistency"],
                "anima": measured["reciprocity"],
            },
            love_score=love,
            negative_space=measured["negative_space"],
            archetype=archetype,
            threshold=SIGNAL_THRESHOLD,
            timestamp=now.timestamp(),
        )
    except (ValueError, KeyError):
        snapshot = None
    return {
        "id": action_id,
        "beo_id": beo_id,
        "action_type": action_type,
        "action_label": meta["label"],
        "title": title,
        "detail": detail,
        "source": source,
        "creation_id": creation_id,
        "evidence_uri": evidence_uri,
        "features": measured,
        "coherence": coherence,
        "love_score": love,
        "negative_space": measured["negative_space"],
        "information_gain": information_gain,
        "entropy_cost": entropy_cost,
        "depth_delta": depth_delta,
        "signal_type": signal_type,
        "archetype": archetype,
        "brt_phase": brt_phase,
        "genomic_signature": key["key_digest"],
        "genomic_generation": key["generation"],
        "moat": moat,
        "akashic_sequence": entry["sequence"],
        "akashic_chain_hash": entry["chain_hash"],
        "occurred_at": happened_at,
        "is_public": bool(is_public),
        "snapshot": snapshot,
        "snapshot_status": "computed" if snapshot is not None else "unavailable_compute_failed",
        "behavioral_hash": behavioral_hash,
        "behavioral_hash_event": bh_event,
        "feature_vector": feature_vector,
        "archetype_matches": matches,
        "conf_genesis": conf_genesis,
        "physical_richness": physical_richness,
        "physical_adjusted": physical_adjusted,
        "manipulation_score": float(manipulation["score"]),
        "manipulation_alerts": manipulation["alerts"],
        "signal_selected": bool(selection["selected"]),
        "selection_ratio": selection["ratio"],
        "trajectory_anomaly": trajectory,
        "conf_genesis_locked": conf_genesis_locked,
        "information_conservation": conservation,
        "availability": {
            "coherence": "computed_from_local_action_features",
            "love_score": "computed_from_local_reciprocity_and_negative_space",
            "depth": "cumulative_information_gain_minus_entropy_cost",
            "scope": "local_record_only",
        },
        "notice": (
            "A witness action records attention and context. It is not an endorsement, "
            "identity claim, or scientifically validated measurement."
        ),
    }


def list_feed(
    connection,
    *,
    limit: int = 40,
    before_sequence: int | None = None,
    action_type: str | None = None,
    archetype: str | None = None,
    min_depth: float | None = None,
    min_coherence: float | None = None,
    domain: str | None = None,
    entity_kind: str | None = None,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    # beo_actions.is_public is BOOLEAN on PostgreSQL and INTEGER on SQLite;
    # a bound parameter works on both, a literal `=1` does not.
    clauses = ["a.is_public=?"]
    parameters: list[Any] = [True]
    if before_sequence is not None:
        clauses.append("a.akashic_sequence<?")
        parameters.append(int(before_sequence))
    if action_type:
        if action_type not in ACTION_TYPES:
            raise ValueError("Unknown action type.")
        clauses.append("a.action_type=?")
        parameters.append(action_type)
    if archetype:
        if archetype not in ARCHETYPE_NAMES:
            raise ValueError("Unknown archetype.")
        clauses.append("a.archetype=?")
        parameters.append(archetype)
    if min_depth is not None:
        depth_value = float(min_depth)
        if not math.isfinite(depth_value) or depth_value < 0:
            raise ValueError("min_depth must be a finite non-negative number.")
        clauses.append("p.depth>=?")
        parameters.append(depth_value)
    if min_coherence is not None:
        coherence_value = float(min_coherence)
        if not math.isfinite(coherence_value) or not 0.0 <= coherence_value <= 1.0:
            raise ValueError("min_coherence must be a number in [0, 1].")
        clauses.append("p.coherence>=?")
        parameters.append(coherence_value)
    if domain:
        domain_value = _clean_text(domain, "Domain", maximum=60)
        clauses.append("lower(c.domain)=lower(?)")
        parameters.append(domain_value)
    if entity_kind:
        kind_values = _entity_kind_values(entity_kind)
        clauses.append(
            "EXISTS (SELECT 1 FROM entities ek WHERE ek.beo_id=a.beo_id "
            f"AND ek.entity_kind IN ({','.join('?' * len(kind_values))}))"
        )
        parameters.extend(kind_values)
    rows = connection.execute(
        "SELECT a.*, p.depth AS profile_depth, p.coherence AS profile_coherence, "
        "p.love_score AS profile_love_score, p.negative_space AS profile_negative_space, "
        "p.archetype AS profile_archetype, p.signal_type AS profile_signal_type, "
        "p.brt_phase AS profile_brt_phase, "
        "c.domain AS domain, c.witnesses AS creation_witnesses, "
        "(SELECT display_name FROM entities e WHERE e.beo_id=a.beo_id ORDER BY is_profile DESC, created_at ASC LIMIT 1) AS display_name, "
        "(SELECT entity_kind FROM entities e WHERE e.beo_id=a.beo_id ORDER BY is_profile DESC, created_at ASC LIMIT 1) AS entity_kind, "
        "(SELECT location FROM entities e WHERE e.beo_id=a.beo_id ORDER BY is_profile DESC, created_at ASC LIMIT 1) AS location, "
        "(SELECT visibility FROM entities e WHERE e.beo_id=a.beo_id ORDER BY is_profile DESC, created_at ASC LIMIT 1) AS entity_visibility, "
        "(SELECT COUNT(*) FROM beo_investments inv WHERE inv.beo_id=a.beo_id) AS investment_count, "
        "(SELECT COUNT(DISTINCT investor_id) FROM beo_investments inv WHERE inv.beo_id=a.beo_id) AS investor_count, "
        "(SELECT COALESCE(SUM(amount_units),0) FROM beo_investments inv WHERE inv.beo_id=a.beo_id) AS investment_units "
        "FROM beo_actions a LEFT JOIN beo_profiles p ON p.beo_id=a.beo_id "
        "LEFT JOIN creations c ON c.id=a.creation_id "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY a.occurred_at DESC LIMIT ?",
        (*parameters, limit),
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["features"] = json.loads(item.pop("features_json") or "{}")
        item["moat"] = json.loads(item.pop("moat_json") or "{}")
        item["is_public"] = bool(item["is_public"])
        item["funding_eligibility"] = _eligibility_from_values(
            item["beo_id"],
            depth=item.get("profile_depth"),
            coherence=item.get("profile_coherence"),
            love_score=item.get("profile_love_score"),
            negative_space=item.get("profile_negative_space"),
            archetype=item.get("profile_archetype"),
            visibility=item.get("entity_visibility") or "missing",
            has_profile=item.get("profile_depth") is not None,
        )
        item["local_funding_candidate"] = bool(item["funding_eligibility"]["eligible"])
        result.append(item)
    return result


def profile_summary(connection, beo_id: str, viewer_user_id: str | None = None) -> dict[str, Any]:
    canonical_beo_id(beo_id)
    entity = connection.execute(
        "SELECT id,beo_id,display_name,entity_kind,location,visibility,owner_id,created_at "
        "FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
        (beo_id,),
    ).fetchone()
    is_owner_view = bool(
        entity is not None
        and viewer_user_id is not None
        and entity["owner_id"] == viewer_user_id
    )
    if entity is not None and entity["visibility"] != "public" and not is_owner_view:
        raise PermissionError("BEO profile not found.")
    profile = connection.execute(
        "SELECT * FROM beo_profiles WHERE beo_id=?", (beo_id,)
    ).fetchone()
    latest_sql = (
        "SELECT id,action_type,title,archetype,signal_type,brt_phase,coherence,love_score,"
        "negative_space,genomic_signature,occurred_at,creation_id,source,features_json,"
        "information_gain,entropy_cost,depth_delta,is_public FROM beo_actions "
        "WHERE beo_id=?"
    )
    latest_params: list[Any] = [beo_id]
    if not is_owner_view:
        latest_sql += " AND is_public=?"
        latest_params.append(True)
    latest_sql += " ORDER BY occurred_at DESC LIMIT 1"
    latest_action_row = connection.execute(latest_sql, latest_params).fetchone()
    latest_action = dict(latest_action_row) if latest_action_row else None
    if latest_action is not None:
        latest_action["features"] = json.loads(latest_action.pop("features_json") or "{}")
        latest_action["is_public"] = bool(latest_action["is_public"])
    snapshot = beo.latest_snapshot(connection, beo_id)
    ledger = akashic_store.entry_counts(connection, beo_id)
    stats = _profile_stats(connection, beo_id)
    profile_matches = (
        archetype_matches(latest_action["features"]) if latest_action else []
    )
    latest_payload = (_prior_action_payloads(connection, beo_id, limit=1) or [{}])[-1]
    latest_trajectory = latest_payload.get("trajectory_anomaly")
    lock_state = _trajectory_lock_state(connection, beo_id)
    conf_genesis_locked = bool(lock_state["locked"])
    if conf_genesis_locked and lock_state.get("lock_conf_genesis") is not None:
        profile_conf_genesis = float(lock_state["lock_conf_genesis"])
    else:
        profile_conf_genesis = protocol.genesis_confidence(stats["depth"], GENESIS_LAMBDA)
    profile_data = dict(profile) if profile else None
    grow = {
        "trajectory_anomaly": latest_trajectory,
        "trajectory_lock": lock_state.get("lock"),
        "trajectory_review": lock_state.get("latest_review"),
        "trajectory_reviews": lock_state.get("reviews", [])[-10:],
        "conf_genesis_locked": conf_genesis_locked,
        "information_conservation": latest_payload.get("information_conservation"),
        "entropy": snapshot.get("entropy") if snapshot else None,
        "negative_space": stats["negative_space"],
        "brt_phase": (
            (profile_data.get("brt_phase") if profile_data else None)
            or (latest_action.get("brt_phase") if latest_action else None)
            or (snapshot.get("brt_phase") if snapshot else None)
        ),
        "signal_type": (
            (profile_data.get("signal_type") if profile_data else None)
            or (latest_action.get("signal_type") if latest_action else None)
            or (snapshot.get("signal_type") if snapshot else None)
        ),
        "genomic_signature": (
            (latest_action.get("genomic_signature") if latest_action else None)
            or (snapshot.get("genomic_signature") if snapshot else None)
        ),
        "provenance_digest": snapshot.get("provenance_digest") if snapshot else None,
        "reflexivity_flag": snapshot.get("reflexivity_flag") if snapshot else None,
        "reflexivity_availability": (
            snapshot.get("availability", {}).get("reflexivity_flag") if snapshot else None
        ),
        "funded_units": int(profile_data.get("funded_units") or 0) if profile_data else 0,
        "latest_features": latest_action.get("features") if latest_action else {},
        "entropy_basis": "latest_snapshot_action_distribution; latest_features carry novelty/diversity",
    }
    entity_data = dict(entity) if entity else None
    if entity_data is not None:
        entity_data.pop("owner_id", None)
    return {
        "beo_id": beo_id,
        "entity": entity_data,
        "display_name": entity["display_name"] if entity else None,
        "profile": profile_data,
        "latest_action": latest_action,
        "snapshot": snapshot,
        "ledger": ledger,
        "stats": stats,
        "grow": grow,
        "archetype_matches": profile_matches,
        "conf_genesis": profile_conf_genesis,
        "funding_eligibility": funding_eligibility(connection, beo_id),
        "automatic_policy": automatic_policy(connection, beo_id),
        "notice": (
            "BEO values are locally computed behavioural records. They are not identity "
            "verification, credit scores, or proof of real-world contribution."
        ),
    }


def directory(
    connection,
    *,
    limit: int = 40,
    entity_kind: str | None = None,
    archetype: str | None = None,
    min_depth: float | None = None,
    min_coherence: float | None = None,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    clauses = ["e.visibility='public'"]
    parameters: list[Any] = []
    if entity_kind:
        kind_values = _entity_kind_values(entity_kind)
        clauses.append(f"e.entity_kind IN ({','.join('?' * len(kind_values))})")
        parameters.extend(kind_values)
    if archetype:
        if archetype not in ARCHETYPE_NAMES:
            raise ValueError("Unknown archetype.")
        clauses.append("p.archetype=?")
        parameters.append(archetype)
    if min_depth is not None:
        depth_value = float(min_depth)
        if not math.isfinite(depth_value) or depth_value < 0:
            raise ValueError("min_depth must be a finite non-negative number.")
        clauses.append("p.depth>=?")
        parameters.append(depth_value)
    if min_coherence is not None:
        coherence_value = float(min_coherence)
        if not math.isfinite(coherence_value) or not 0.0 <= coherence_value <= 1.0:
            raise ValueError("min_coherence must be a number in [0, 1].")
        clauses.append("p.coherence>=?")
        parameters.append(coherence_value)
    rows = connection.execute(
        "SELECT DISTINCT e.beo_id,e.display_name,e.entity_kind,e.location,e.created_at,"
        "p.depth,p.coherence,p.love_score,p.negative_space,p.archetype,p.signal_type,p.action_count "
        "FROM entities e LEFT JOIN beo_profiles p ON p.beo_id=e.beo_id "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY e.created_at DESC LIMIT ?",
        (*parameters, limit),
    ).fetchall()
    result = []
    seen_beo_ids: set[str] = set()
    for row in rows:
        item = dict(row)
        if item["beo_id"] in seen_beo_ids:
            continue
        seen_beo_ids.add(item["beo_id"])
        item["funding_eligibility"] = _eligibility_from_values(
            item["beo_id"],
            depth=item.get("depth"),
            coherence=item.get("coherence"),
            love_score=item.get("love_score"),
            negative_space=item.get("negative_space"),
            archetype=item.get("archetype"),
            visibility="public",
            has_profile=item.get("archetype") is not None,
        )
        result.append(item)
    return result
