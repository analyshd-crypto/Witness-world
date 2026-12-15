"""Living Security primitives for Witness World.

The protocol describes security as a living process: a genomic key evolves with
behaviour, immune memory remembers past encounters, decoys distract observers,
fork checks compare append-only history, and old material can be retired.

This module implements the deterministic local accounting version. It does not
claim post-quantum cryptography, biological security, or deletion from backups.
Every returned value says what it is measured from.
"""

from __future__ import annotations

import hashlib
import json
import math
import secrets
import time
from datetime import datetime, timezone
from typing import Any

from . import akashic, akashic_store, protocol

DNA_COMPONENTS = (
    "genetic_depth",
    "quality",
    "diversity",
    "reciprocity",
    "negative_space",
    "falsifiability",
    "distribution",
    "thermodynamic",
)
PQC_ASSESSMENT = 0.82
CONVENTIONAL_CRYPTO = 0.74
MAX_DECOYS = 3


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _bounded(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return max(0.0, min(1.0, number))


def _sha3(value: str) -> str:
    return hashlib.sha3_256(value.encode("utf-8")).hexdigest()


def _profile(connection, beo_id: str) -> dict[str, Any]:
    row = connection.execute(
        "SELECT * FROM beo_profiles WHERE beo_id=?", (beo_id,)
    ).fetchone()
    return dict(row) if row else {}


def _action_stats(connection, beo_id: str) -> dict[str, Any]:
    rows = connection.execute(
        "SELECT action_type,actor_id,source,entropy_cost,information_gain "
        "FROM beo_actions WHERE beo_id=? ORDER BY occurred_at DESC LIMIT 500",
        (beo_id,),
    ).fetchall()
    kinds: dict[str, int] = {}
    actors: set[str] = set()
    sources: set[str] = set()
    entropy_cost = 0.0
    information_gain = 0.0
    for row in rows:
        kinds[row["action_type"]] = kinds.get(row["action_type"], 0) + 1
        if row["actor_id"]:
            actors.add(str(row["actor_id"]))
        if row["source"]:
            sources.add(str(row["source"]))
        entropy_cost += float(row["entropy_cost"] or 0)
        information_gain += float(row["information_gain"] or 0)
    return {
        "actions": len(rows),
        "kinds": kinds,
        "actors": len(actors),
        "sources": len(sources),
        "entropy_cost": entropy_cost,
        "information_gain": information_gain,
    }


def _hhi(values: list[int]) -> float:
    total = sum(values)
    if total <= 0:
        return 1.0
    return sum((value / total) ** 2 for value in values)


def _components(connection, beo_id: str) -> dict[str, float]:
    profile = _profile(connection, beo_id)
    stats = _action_stats(connection, beo_id)
    kinds = list(stats["kinds"].values())
    diversity = len(stats["kinds"]) / max(1, min(stats["actions"], len(stats["kinds"]) or 1))
    if stats["actions"]:
        diversity = min(1.0, len(stats["kinds"]) / 6.0)
    entropy_total = stats["entropy_cost"] + stats["information_gain"]
    return {
        "genetic_depth": min(1.0, _bounded(profile.get("depth", 0.0) / 10.0)),
        "quality": _bounded(profile.get("coherence", 0.0)),
        "diversity": _bounded(diversity),
        "reciprocity": min(1.0, stats["actors"] / 5.0),
        "negative_space": _bounded(profile.get("negative_space", 0.5), 0.5),
        "falsifiability": _bounded(
            (stats["actions"] and 0.35 + 0.65 * min(1.0, stats["sources"] / 3.0)) or 0.0
        ),
        "distribution": _bounded(1.0 - _hhi(kinds)) if kinds else 0.0,
        "thermodynamic": _bounded(
            1.0 - (stats["entropy_cost"] / entropy_total) if entropy_total else 0.5
        ),
    }


def living_security_score(components: dict[str, float]) -> float:
    values = [max(1e-9, _bounded(components.get(name, 0.0))) for name in DNA_COMPONENTS]
    return math.prod(values) ** (1.0 / len(values))


def latest_key(connection, beo_id: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM genomic_keys WHERE beo_id=? ORDER BY generation DESC LIMIT 1",
        (beo_id,),
    ).fetchone()
    return dict(row) if row else None


def rotate_key(
    connection,
    beo_id: str,
    *,
    event_type: str = "security.rotate",
    context: str = "",
    actor_id: str | None = None,
) -> dict[str, Any]:
    """Append the next genomic key generation for a BEO.

    The digest chain follows L4: Hash_DNA(previous || behavioural event ||
    temporal marker || context vector). It is an integrity digest, not a
    cryptographic key pair or proof of compromise resistance.
    """
    if not isinstance(beo_id, str) or not beo_id.startswith("beo_") or len(beo_id) != 68:
        raise ValueError("A canonical BEO identifier is required.")
    previous = latest_key(connection, beo_id)
    generation = int(previous["generation"]) + 1 if previous else 0
    previous_digest = previous["key_digest"] if previous else akashic.GENESIS_PARENT
    components = _components(connection, beo_id)
    components_digest = akashic.payload_digest(components)
    event_digest = _sha3(f"{event_type}|{context}|{actor_id or ''}|{utc_now()}")
    timestamp = str(time.time())
    key_digest = protocol.genomic_key_evolution(
        previous_digest, event_digest, timestamp, components_digest
    )
    signature = _sha3(f"local-non-cryptographic-signature|{beo_id}|{key_digest}")
    created_at = utc_now()
    connection.execute(
        "INSERT INTO genomic_keys(beo_id,generation,key_digest,previous_digest,"
        "components_digest,signature,created_at) VALUES(?,?,?,?,?,?,?)",
        (
            beo_id,
            generation,
            key_digest,
            previous_digest,
            components_digest,
            signature,
            created_at,
        ),
    )
    return {
        "beo_id": beo_id,
        "generation": generation,
        "key_digest": key_digest,
        "previous_digest": previous_digest,
        "components_digest": components_digest,
        "signature": signature,
        "created_at": created_at,
        "signature_kind": "local_digest_not_a_cryptographic_signature",
    }


def assess(connection, beo_id: str) -> dict[str, Any]:
    components = _components(connection, beo_id)
    score = living_security_score(components)
    combined = protocol.combined_security_score(score, PQC_ASSESSMENT, CONVENTIONAL_CRYPTO)
    key = latest_key(connection, beo_id)
    if key is None:
        key = rotate_key(connection, beo_id, event_type="security.genesis")
    stats = _action_stats(connection, beo_id)
    kinds = sorted(stats["kinds"])
    crispr = _sha3("|".join(kinds) + "|" + str(key["key_digest"]))
    assessment = {
        "id": "sec_" + secrets.token_hex(16),
        "beo_id": beo_id,
        "generation": int(key["generation"]),
        "living_security": score,
        "pqc_assessment": PQC_ASSESSMENT,
        "conventional_crypto": CONVENTIONAL_CRYPTO,
        "combined_score": combined["score"],
        "components": components,
        "crispr_signature": crispr,
        "inputs_digest": akashic.payload_digest(
            {"beo_id": beo_id, "components": components, "generation": key["generation"]}
        ),
        "created_at": utc_now(),
        "availability": {
            "living_security": "computed_from_local_behavioural_ledger",
            "pqc_assessment": "caller_configured_placeholder_not_a_cryptographic_audit",
            "conventional_crypto": "caller_configured_placeholder_not_a_cryptographic_audit",
        },
        "combined_security_note": combined["note"],
    }
    connection.execute(
        "INSERT INTO security_assessments(id,beo_id,generation,living_security,"
        "pqc_assessment,conventional_crypto,combined_score,inputs_digest,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (
            assessment["id"],
            beo_id,
            assessment["generation"],
            assessment["living_security"],
            assessment["pqc_assessment"],
            assessment["conventional_crypto"],
            assessment["combined_score"],
            assessment["inputs_digest"],
            assessment["created_at"],
        ),
    )
    return assessment


def status(connection, beo_id: str) -> dict[str, Any]:
    profile = _profile(connection, beo_id)
    key = latest_key(connection, beo_id)
    if key is None:
        # One-time genesis creation; subsequent reads are side-effect free.
        key = rotate_key(connection, beo_id, event_type="security.genesis")
    stats = _action_stats(connection, beo_id)
    # Read-only assessment: recompute scores from the current ledger instead
    # of inserting a new security_assessments row on every GET.
    components = _components(connection, beo_id)
    score = living_security_score(components)
    combined = protocol.combined_security_score(score, PQC_ASSESSMENT, CONVENTIONAL_CRYPTO)
    crispr = _sha3("|".join(sorted(stats["kinds"])) + "|" + str(key["key_digest"]))
    assessment = {
        "id": None,
        "beo_id": beo_id,
        "generation": int(key["generation"]),
        "living_security": score,
        "pqc_assessment": PQC_ASSESSMENT,
        "conventional_crypto": CONVENTIONAL_CRYPTO,
        "combined_score": combined["score"],
        "components": components,
        "crispr_signature": crispr,
        "inputs_digest": akashic.payload_digest(
            {"beo_id": beo_id, "components": components, "generation": key["generation"]}
        ),
        "created_at": utc_now(),
        "read_only": True,
        "availability": {
            "living_security": "computed_from_local_behavioural_ledger",
            "pqc_assessment": "caller_configured_placeholder_not_a_cryptographic_audit",
            "conventional_crypto": "caller_configured_placeholder_not_a_cryptographic_audit",
        },
        "combined_security_note": combined["note"],
    }
    chain = akashic_store.verify_chain(connection, max_entries=2000)
    keys = connection.execute(
        "SELECT generation,key_digest,signature,created_at FROM genomic_keys "
        "WHERE beo_id=? ORDER BY generation DESC LIMIT 8",
        (beo_id,),
    ).fetchall()
    decoys = []
    if key:
        for index in range(MAX_DECOYS):
            decoys.append(
                {
                    "label": f"decoy-{index + 1}",
                    "fingerprint": _sha3(f"{key['key_digest']}|decoy|{index}"),
                    "purpose": "observer displacement only; not a usable key",
                }
            )
    return {
        "beo_id": beo_id,
        "profile": profile or None,
        "generation": int(key["generation"]) if key else None,
        "key_digest": key["key_digest"] if key else None,
        "signature": key["signature"] if key else None,
        "key_history": [dict(row) for row in keys],
        "immune_memory": {
            "encounters": stats["actions"],
            "kinds_remembered": len(stats["kinds"]),
            "distinct_actors": stats["actors"],
            "distinct_sources": stats["sources"],
        },
        "decoys": decoys,
        "fork_detection": {
            "checked": True,
            "chain_valid": bool(chain["valid"]),
            "checked_entries": chain["checked"],
            "reason": chain.get("reason"),
        },
        "crispr_signature": assessment["crispr_signature"],
        "assessment": assessment,
        "capabilities": {
            "genomic_key_evolution": True,
            "immune_memory": True,
            "decoy_displacement": True,
            "hashdna_fork_detection": True,
            "crispr_signature": True,
            "thermodynamic_deletion": False,
            "append_only_history_retained": True,
            "post_quantum_cryptography": False,
        },
        "notice": (
            "Living Security here is a local behavioural integrity system. It is not a "
            "post-quantum cipher, a hardware enclave, or proof that old data was erased "
            "from every backup."
        ),
    }


def request_deletion(
    connection,
    beo_id: str,
    *,
    actor_id: str | None = None,
    reason: str = "account_erasure",
) -> dict[str, Any]:
    """Retire the active key generation and record the request.

    Append-only history is retained. The previous generations stop being used
    for new actions. This is the local equivalent of thermodynamic deletion,
    not a guarantee of physical erasure.
    """
    if latest_key(connection, beo_id) is None:
        rotate_key(connection, beo_id, event_type="security.genesis")
    entry = akashic_store.append_entry(
        connection,
        beo_id=beo_id,
        kind="security.deletion_requested",
        payload={"beo_id": beo_id, "reason": reason, "requested_by": actor_id},
        information_gain=0.0,
        entropy_cost=0.1,
        actor_id=actor_id,
        is_public=False,
    )
    rotated = rotate_key(
        connection,
        beo_id,
        event_type="security.thermodynamic_deletion",
        context=reason,
        actor_id=actor_id,
    )
    return {
        "beo_id": beo_id,
        "requested": True,
        "akashic_sequence": entry["sequence"],
        "retired_generation": int(rotated["generation"]) - 1,
        "new_generation": rotated["generation"],
        "history_retained": True,
        "physical_erasure_guaranteed": False,
        "notice": "Append-only history is retained; new actions use the new generation.",
    }
