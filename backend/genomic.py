"""Genomic Key evolution and Living Security assessments.

Implements the specified causal-history key chain:

    GK(entity, t) = Hash_DNA(GK(t-1) || BE(t) || TM(t) || CV(t))

The key is a public SHA3-256 digest chain, not a secret signing key. It lets a
verifier confirm that a claimed key depends on every supplied behavioral event,
temporal marker, and context vector. The protocol's stronger claims about
"ontological" quantum resistance are not established by this code.
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from typing import Any

from . import akashic, protocol
from .beo import require_beo_id

MAX_COMPONENT_BYTES = 64 * 1024
GENESIS_SALT = b"trion-genomic-genesis|"


class GenomicError(ValueError):
    """Raised when a Genomic Key operation is malformed."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _component_bytes(value: Any, label: str) -> bytes:
    if isinstance(value, str):
        encoded = value.encode("utf-8")
    elif isinstance(value, (dict, list)):
        try:
            encoded = akashic.canonical_json_bytes(value)
        except akashic.AkashicError as exc:
            raise GenomicError(f"{label} is not canonical JSON.") from exc
    else:
        raise GenomicError(f"{label} must be text, an object, or an array.")
    if len(encoded) > MAX_COMPONENT_BYTES:
        raise GenomicError(f"{label} exceeds the 64 KB component limit.")
    return encoded


def _genesis_key(beo_id: str) -> str:
    return akashic.sha3_hex(GENESIS_SALT + beo_id.encode("utf-8"))


def _derive_key(previous: str, behavioral_event: bytes, temporal_marker: bytes, context_vector: bytes) -> str:
    payload = b"|".join((previous.encode("utf-8"), behavioral_event, temporal_marker, context_vector))
    return akashic.sha3_hex(payload)


def latest_key(connection, beo_id: str) -> dict[str, Any] | None:
    require_beo_id(beo_id)
    row = connection.execute(
        "SELECT * FROM genomic_keys WHERE beo_id=? ORDER BY generation DESC LIMIT 1",
        (beo_id,),
    ).fetchone()
    if not row:
        return None
    data = dict(row)
    data["components"] = json.loads(data.pop("components_json") or "{}")
    return data


def evolve_key(
    connection,
    beo_id: str,
    *,
    behavioral_event: Any,
    temporal_marker: Any,
    context_vector: Any,
    signature: str | None = None,
) -> dict[str, Any]:
    """Append the next Genomic Key generation for a BEO."""
    require_beo_id(beo_id)
    event_bytes = _component_bytes(behavioral_event, "behavioral_event")
    time_bytes = _component_bytes(temporal_marker, "temporal_marker")
    context_bytes = _component_bytes(context_vector, "context_vector")
    latest = latest_key(connection, beo_id)
    generation = int(latest["generation"]) + 1 if latest else 1
    previous = latest["key_digest"] if latest else _genesis_key(beo_id)
    key_digest = _derive_key(previous, event_bytes, time_bytes, context_bytes)
    components = {
        "behavioral_event": behavioral_event if isinstance(behavioral_event, (str, dict, list)) else None,
        "temporal_marker": temporal_marker if isinstance(temporal_marker, (str, dict, list)) else None,
        "context_vector": context_vector if isinstance(context_vector, (str, dict, list)) else None,
    }
    components_bytes = akashic.canonical_json_bytes(components)
    record = {
        "beo_id": beo_id,
        "generation": generation,
        "key_digest": key_digest,
        "previous_digest": previous,
        "components_digest": akashic.sha3_hex(components_bytes),
        "components_json": components_bytes.decode("utf-8"),
        "signature": signature,
        "created_at": utc_now(),
    }
    connection.execute(
        "INSERT INTO genomic_keys(beo_id,generation,key_digest,previous_digest,components_digest,components_json,signature,created_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (
            record["beo_id"],
            record["generation"],
            record["key_digest"],
            record["previous_digest"],
            record["components_digest"],
            record["components_json"],
            record["signature"],
            record["created_at"],
        ),
    )
    return record


def key_history(connection, beo_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
    require_beo_id(beo_id)
    rows = connection.execute(
        "SELECT generation,key_digest,previous_digest,components_digest,created_at,signature "
        "FROM genomic_keys WHERE beo_id=? ORDER BY generation DESC LIMIT ?",
        (beo_id, max(1, min(int(limit), 100))),
    ).fetchall()
    return [dict(row) for row in rows]


def verify_key_chain(connection, beo_id: str) -> dict[str, Any]:
    """Recompute every key generation from stored components."""
    require_beo_id(beo_id)
    rows = connection.execute(
        "SELECT * FROM genomic_keys WHERE beo_id=? ORDER BY generation ASC",
        (beo_id,),
    ).fetchall()
    if not rows:
        return {"valid": True, "generations": 0, "reason": "no_keys"}
    expected_previous = _genesis_key(beo_id)
    expected_generation = 1
    for row in rows:
        if int(row["generation"]) != expected_generation:
            return {"valid": False, "generations": expected_generation - 1, "reason": "generation_gap"}
        if row["previous_digest"] != expected_previous:
            return {"valid": False, "generations": expected_generation - 1, "reason": "previous_digest"}
        components = json.loads(row["components_json"] or "{}")
        try:
            event_bytes = _component_bytes(components["behavioral_event"], "behavioral_event")
            time_bytes = _component_bytes(components["temporal_marker"], "temporal_marker")
            context_bytes = _component_bytes(components["context_vector"], "context_vector")
        except (KeyError, GenomicError):
            return {"valid": False, "generations": expected_generation - 1, "reason": "components"}
        recomputed = _derive_key(row["previous_digest"], event_bytes, time_bytes, context_bytes)
        if recomputed != row["key_digest"]:
            return {"valid": False, "generations": expected_generation - 1, "reason": "key_digest"}
        expected_previous = row["key_digest"]
        expected_generation += 1
    return {
        "valid": True,
        "generations": len(rows),
        "head": expected_previous,
        "note": "Chain consistency only; this is not a signature or a quantum-resistance proof.",
    }


def assess_security(
    connection,
    beo_id: str,
    *,
    living_security: float,
    pqc_assessment: float,
    conventional_crypto: float,
) -> dict[str, Any]:
    """Record an explicit LSS / PQC / conventional-crypto assessment."""
    require_beo_id(beo_id)
    latest = latest_key(connection, beo_id)
    generation = int(latest["generation"]) if latest else 0
    try:
        combined = protocol.combined_security_score(living_security, pqc_assessment, conventional_crypto)
    except (TypeError, ValueError) as exc:
        raise GenomicError("Security assessments must be numbers in [0, 1].") from exc
    inputs_digest = akashic.payload_digest(
        {
            "beo_id": beo_id,
            "generation": generation,
            "living_security": living_security,
            "pqc_assessment": pqc_assessment,
            "conventional_crypto": conventional_crypto,
        }
    )
    record = {
        "id": "sec_" + secrets.token_hex(12),
        "beo_id": beo_id,
        "generation": generation,
        "living_security": float(living_security),
        "pqc_assessment": float(pqc_assessment),
        "conventional_crypto": float(conventional_crypto),
        "combined_score": combined["score"],
        "inputs_digest": inputs_digest,
        "created_at": utc_now(),
        "caveat": combined.get("note") or "Caller-supplied assessment; not a security proof.",
    }
    connection.execute(
        "INSERT INTO security_assessments("
        "id,beo_id,generation,living_security,pqc_assessment,conventional_crypto,"
        "combined_score,inputs_digest,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (
            record["id"],
            record["beo_id"],
            record["generation"],
            record["living_security"],
            record["pqc_assessment"],
            record["conventional_crypto"],
            record["combined_score"],
            record["inputs_digest"],
            record["created_at"],
        ),
    )
    return record


def latest_security(connection, beo_id: str) -> dict[str, Any] | None:
    require_beo_id(beo_id)
    row = connection.execute(
        "SELECT * FROM security_assessments WHERE beo_id=? ORDER BY created_at DESC LIMIT 1",
        (beo_id,),
    ).fetchone()
    return dict(row) if row else None
