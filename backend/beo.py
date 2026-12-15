"""Behavioral Entity Object (BEO) registry and snapshot engine.

A BEO is the protocol's stable record for any witnessed entity: a person, a
collective, a plant, an animal, an ecosystem, a machine, a nation, an
institution, or an AI agent. The snapshot
engine only reports values it can derive from the append-only ledger or from
explicitly supplied assessments. Every unmeasured field is returned as null
with an availability status rather than a fabricated score.
"""

from __future__ import annotations

import json
import math
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from . import akashic, akashic_store, protocol
from .database import IS_TIMESCALE, db

ENTITY_KINDS = ("Person", "Collective", "Ecosystem", "Machine", "Nation", "Institution", "AI Agent", "Plant", "Animal", "Object", "Place", "Other")


def canonical_entity_kind(value: str) -> str:
    """Normalize an entity-kind label to the registry spelling.

    Accepts case/whitespace variants and the legacy creation-form spelling
    ``AI agent`` so stored rows remain matchable under one vocabulary.
    """
    if not isinstance(value, str):
        raise BeoError("Unknown entity kind.")
    cleaned = " ".join(value.strip().split())
    for kind in ENTITY_KINDS:
        if kind.casefold() == cleaned.casefold():
            return kind
    if cleaned.casefold() in {"ai agent", "ai_agent", "aiagent"}:
        return "AI Agent"
    raise BeoError("Unknown entity kind.")
ASSESSMENT_KIND = "assessment.beo"
MAX_NAME_LENGTH = 120
MAX_ENTITIES_PER_OWNER = 25


class BeoError(ValueError):
    """Raised when a BEO request violates the registry rules."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _valid_beo_id(value: str) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 68
        and value.startswith("beo_")
        and all(character in "0123456789abcdef" for character in value[4:])
    )


def require_beo_id(value: str) -> str:
    if not _valid_beo_id(value):
        raise BeoError("A canonical BEO identifier is required.")
    return value


def _clean_name(value: str) -> str:
    if not isinstance(value, str):
        raise BeoError("The entity name must be text.")
    cleaned = " ".join(value.strip().split())
    if not 2 <= len(cleaned) <= MAX_NAME_LENGTH:
        raise BeoError(f"The entity name must be between 2 and {MAX_NAME_LENGTH} characters.")
    if re.search(r"[\x00-\x1f\x7f]", cleaned):
        raise BeoError("The entity name contains control characters.")
    return cleaned


def canonical_beo_id(display_name: str, entity_kind: str) -> str:
    kind = canonical_entity_kind(entity_kind)
    return akashic.beo_id_for(f"{kind} {_clean_name(display_name)}")


def phone_beo_id(display_name: str, entity_kind: str, phone_digest: str) -> str:
    """Phone-backed identities include a phone digest so equal names do not collide."""
    if not re.fullmatch(r"[0-9a-f]{64}", phone_digest or ""):
        raise BeoError("A phone digest is required for phone-backed identities.")
    kind = canonical_entity_kind(entity_kind)
    return akashic.beo_id_for(f"{kind} {_clean_name(display_name)} phone:{phone_digest}")


def create_entity(
    connection,
    *,
    display_name: str,
    entity_kind: str,
    owner_user_id: str | None = None,
    visibility: str = "public",
    location: str = "",
    beo_id: str | None = None,
    is_profile: bool = False,
) -> dict[str, Any]:
    """Create or reuse a BEO entity row.

    Creating the same public name/kind twice returns the existing row. A phone
    BEO must pass its explicit ``beo_id`` so a phone digest disambiguates it.
    """
    name = _clean_name(display_name)
    entity_kind = canonical_entity_kind(entity_kind)
    if visibility not in {"public", "unlisted", "private"}:
        raise BeoError("Visibility must be public, unlisted, or private.")
    resolved_beo = require_beo_id(beo_id) if beo_id else canonical_beo_id(name, entity_kind)
    existing = connection.execute(
        "SELECT * FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
        (resolved_beo,),
    ).fetchone()
    if existing:
        row = dict(existing)
        if owner_user_id and not row.get("owner_id"):
            connection.execute(
                "UPDATE entities SET owner_id=?,visibility=? WHERE id=?",
                (owner_user_id, visibility, row["id"]),
            )
            row["owner_id"] = owner_user_id
            row["visibility"] = visibility
        return _serialize_entity(row)
    if owner_user_id:
        owned = connection.execute(
            "SELECT COUNT(*) AS count FROM entities WHERE owner_id=?", (owner_user_id,)
        ).fetchone()["count"]
        if int(owned) >= MAX_ENTITIES_PER_OWNER:
            raise BeoError("This account has reached the local BEO entity limit.")
    entity_id = "ent_" + secrets.token_hex(12)
    created_at = utc_now()
    connection.execute(
        "INSERT INTO entities(id,beo_id,display_name,entity_kind,location,visibility,owner_id,is_profile,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (
            entity_id,
            resolved_beo,
            name,
            entity_kind,
            location.strip()[:120],
            visibility,
            owner_user_id,
            1 if is_profile else 0,
            created_at,
        ),
    )
    return {
        "id": entity_id,
        "beo_id": resolved_beo,
        "display_name": name,
        "entity_kind": entity_kind,
        "location": location.strip()[:120],
        "visibility": visibility,
        "owner_id": owner_user_id,
        "is_profile": bool(is_profile),
        "created_at": created_at,
    }


def _serialize_entity(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "beo_id": row["beo_id"],
        "display_name": row["display_name"],
        "entity_kind": row["entity_kind"],
        "location": row["location"],
        "visibility": row["visibility"],
        "owner_id": row.get("owner_id"),
        "is_profile": bool(row["is_profile"]),
        "created_at": row["created_at"],
    }


def get_entity(connection, beo_id: str) -> dict[str, Any] | None:
    require_beo_id(beo_id)
    row = connection.execute(
        "SELECT * FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
        (beo_id,),
    ).fetchone()
    return _serialize_entity(dict(row)) if row else None


def entity_owner(connection, beo_id: str) -> str | None:
    row = connection.execute(
        "SELECT owner_id FROM entities WHERE beo_id=? AND owner_id IS NOT NULL LIMIT 1",
        (beo_id,),
    ).fetchone()
    return row["owner_id"] if row else None


def _latest_assessment(connection, beo_id: str) -> dict[str, Any]:
    row = connection.execute(
        "SELECT payload_json FROM akashic_entries WHERE beo_id=? AND kind=? ORDER BY sequence DESC LIMIT 1",
        (beo_id, ASSESSMENT_KIND),
    ).fetchone()
    if not row:
        return {}
    try:
        payload = json.loads(row["payload_json"])
    except (TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _brt_label(epoch: float) -> str:
    hour = (epoch % 86400) / 3600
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


def _bounded(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise BeoError(f"{label} must be a number in [0, 1].")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise BeoError(f"{label} must be a number in [0, 1].") from exc
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise BeoError(f"{label} must be a number in [0, 1].")
    return number


def latest_genomic_signature(connection, beo_id: str) -> str | None:
    row = connection.execute(
        "SELECT key_digest FROM genomic_keys WHERE beo_id=? ORDER BY generation DESC LIMIT 1",
        (beo_id,),
    ).fetchone()
    return row["key_digest"] if row else None


def compute_snapshot(
    connection,
    beo_id: str,
    *,
    planes: Mapping[str, float] | None = None,
    love_score: float | None = None,
    negative_space: float | None = None,
    archetype: str | None = None,
    reflexivity_flag: bool | None = None,
    depth_samples: Sequence[Mapping[str, float]] | None = None,
    threshold: float = 0.55,
    asset_type: str | None = None,
    timestamp: float | None = None,
) -> dict[str, Any]:
    """Compute and append an immutable BEO snapshot.

    ``planes`` must contain the five coherence planes to produce a coherence
    value. Without them the snapshot is a structured silence: depth and action
    entropy are still recorded, coherence and love remain null.
    """
    require_beo_id(beo_id)
    counts = akashic_store.entry_counts(connection, beo_id)
    kinds = akashic_store.kind_distribution(connection, beo_id)
    assessment = _latest_assessment(connection, beo_id)
    now_epoch = float(timestamp if timestamp is not None else time.time())

    if planes is None and isinstance(assessment.get("planes"), dict):
        planes = assessment["planes"]
    if love_score is None and assessment.get("love_score") is not None:
        love_score = assessment["love_score"]
    if negative_space is None and assessment.get("negative_space") is not None:
        negative_space = assessment["negative_space"]
    if archetype is None and assessment.get("archetype") is not None:
        archetype = assessment["archetype"]
    if reflexivity_flag is None and assessment.get("reflexivity_flag") is not None:
        reflexivity_flag = assessment["reflexivity_flag"]

    availability: dict[str, str] = {
        "depth_accounting": "computed_from_local_ledger",
        "entropy": "computed_from_local_action_distribution",
        "coherence": "unavailable_no_plane_inputs",
        "love_score": "unavailable_not_assessed",
        "negative_space": "unavailable_not_assessed",
        "archetype": "unavailable_no_archetype_library",
        "depth_integral": "unavailable_no_caller_supplied_integral_samples",
        "genomic_signature": "unavailable_no_key_generation",
        "provenance": "unavailable_no_entries",
        "reflexivity_flag": "unavailable_no_rolling_history",
        "calibration": "unverified",
    }

    coherence: float | None = None
    signal_type = "SILENCE"
    signal_reason = "insufficient_planes"
    plane_breakdown: dict[str, Any] | None = None
    if planes is not None:
        required = ("physical", "mental", "spiritual", "conscious", "anima")
        if any(key not in planes for key in required):
            raise BeoError("All five coherence planes are required when planes are supplied.")
        candidate = protocol.master_equation(
            planes={key: _bounded(planes[key], f"{key} plane") for key in required},
            asset_type=asset_type,
            threshold=threshold,
            depth=counts["depth_accounting"],
            timestamp=now_epoch,
            entity_id=beo_id,
        )
        coherence = candidate["coherence"]
        signal_type = candidate["signal_type"]
        signal_reason = "threshold_met" if candidate["threshold_met"] else "below_threshold"
        plane_breakdown = candidate["plane_breakdown"]
        availability["coherence"] = "computed_from_supplied_planes"

    if love_score is not None:
        love_score = _bounded(love_score, "love_score")
        availability["love_score"] = "caller_supplied_unvalidated"
    if negative_space is not None:
        negative_space = _bounded(negative_space, "negative_space")
        availability["negative_space"] = "caller_supplied_unvalidated"
    if archetype is not None:
        archetype = " ".join(str(archetype).split())[:60] or None
        if archetype:
            availability["archetype"] = "caller_supplied_unvalidated"
    reflexivity = bool(reflexivity_flag) if reflexivity_flag is not None else False
    if reflexivity_flag is not None:
        availability["reflexivity_flag"] = "caller_supplied_unvalidated"

    depth_integral: float | None = None
    if depth_samples:
        depth_integral = protocol.akashic_depth(depth_samples)
        availability["depth_integral"] = "computed_from_caller_supplied_samples"

    genomic_signature = latest_genomic_signature(connection, beo_id)
    if genomic_signature:
        availability["genomic_signature"] = "computed_from_genomic_key_chain"
    provenance_digest = None
    if counts["entries"]:
        head = connection.execute(
            "SELECT chain_hash FROM akashic_entries WHERE beo_id=? ORDER BY sequence DESC LIMIT 1",
            (beo_id,),
        ).fetchone()
        provenance_digest = head["chain_hash"]
        availability["provenance"] = "local_chain_head_only"

    entropy = protocol.shannon_entropy(list(kinds.values()), normalize=True) if kinds else 0.0
    snapshot_sequence = int(
        connection.execute(
            "SELECT COALESCE(MAX(sequence),-1) AS sequence FROM beo_snapshots WHERE beo_id=?",
            (beo_id,),
        ).fetchone()["sequence"]
    ) + 1
    inputs_digest = akashic.payload_digest(
        {
            "beo_id": beo_id,
            "counts": counts,
            "kinds": kinds,
            "planes": planes,
            "love_score": love_score,
            "negative_space": negative_space,
            "archetype": archetype,
            "reflexivity_flag": reflexivity,
            "depth_integral": depth_integral,
            "computed_at": utc_now(),
        }
    )
    snapshot = {
        "id": "snap_" + secrets.token_hex(16),
        "beo_id": beo_id,
        "sequence": snapshot_sequence,
        "depth_accounting": counts["depth_accounting"],
        "depth_integral": depth_integral,
        "coherence": coherence,
        "entropy": entropy,
        "love_score": love_score,
        "negative_space": negative_space,
        "archetype": archetype,
        "brt_phase": _brt_label(now_epoch),
        "signal_type": signal_type,
        "signal_reason": signal_reason,
        "genomic_signature": genomic_signature,
        "provenance_digest": provenance_digest,
        "reflexivity_flag": reflexivity,
        "availability": availability,
        "plane_breakdown": plane_breakdown,
        "inputs_digest": inputs_digest,
        "computed_at": utc_now(),
    }
    connection.execute(
        "INSERT INTO beo_snapshots("
        "id,beo_id,sequence,depth_accounting,depth_integral,coherence,entropy,love_score,"
        "negative_space,archetype,brt_phase,signal_type,genomic_signature,provenance_digest,"
        "reflexivity_flag,availability_json,inputs_digest,computed_at"
        ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            snapshot["id"],
            snapshot["beo_id"],
            snapshot["sequence"],
            snapshot["depth_accounting"],
            snapshot["depth_integral"],
            snapshot["coherence"],
            snapshot["entropy"],
            snapshot["love_score"],
            snapshot["negative_space"],
            snapshot["archetype"],
            snapshot["brt_phase"],
            snapshot["signal_type"],
            snapshot["genomic_signature"],
            snapshot["provenance_digest"],
            bool(snapshot["reflexivity_flag"]),
            json.dumps(snapshot["availability"], sort_keys=True, separators=(",", ":")),
            snapshot["inputs_digest"],
            snapshot["computed_at"],
        ),
    )
    return snapshot


def latest_snapshot(connection, beo_id: str) -> dict[str, Any] | None:
    require_beo_id(beo_id)
    row = connection.execute(
        "SELECT * FROM beo_snapshots WHERE beo_id=? ORDER BY sequence DESC LIMIT 1",
        (beo_id,),
    ).fetchone()
    if not row:
        return None
    data = dict(row)
    data["availability"] = json.loads(data.pop("availability_json") or "{}")
    data["reflexivity_flag"] = bool(data["reflexivity_flag"])
    return data


def beo_profile(connection, beo_id: str) -> dict[str, Any]:
    """Return entity metadata, the latest snapshot, and ledger counts."""
    require_beo_id(beo_id)
    entity = get_entity(connection, beo_id)
    snapshot = latest_snapshot(connection, beo_id)
    counts = akashic_store.entry_counts(connection, beo_id)
    return {
        "beo_id": beo_id,
        "entity": entity,
        "snapshot": snapshot,
        "ledger": counts,
        "display_name": entity["display_name"] if entity else (snapshot or {}).get("archetype"),
        "notice": (
            "BEO values are locally computed records, not identity verification, credit scores, "
            "or proof of real-world contribution."
        ),
    }


def refresh_snapshot(connection, beo_id: str, **kwargs: Any) -> dict[str, Any]:
    if get_entity(connection, beo_id) is None and latest_snapshot(connection, beo_id) is None:
        raise BeoError("No BEO entity or ledger history exists for this identifier.")
    return compute_snapshot(connection, beo_id, **kwargs)


def public_beo_directory(connection, *, limit: int = 50, kind: str | None = None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    clauses = ["e.visibility='public'"]
    parameters: list[Any] = []
    if kind:
        if kind not in ENTITY_KINDS:
            raise BeoError("Unknown entity kind.")
        clauses.append("e.entity_kind=?")
        parameters.append(kind)
    rows = connection.execute(
        "SELECT e.*, "
        "(SELECT depth_accounting FROM beo_snapshots s WHERE s.beo_id=e.beo_id ORDER BY s.sequence DESC LIMIT 1) AS depth_accounting, "
        "(SELECT coherence FROM beo_snapshots s WHERE s.beo_id=e.beo_id ORDER BY s.sequence DESC LIMIT 1) AS coherence, "
        "(SELECT archetype FROM beo_snapshots s WHERE s.beo_id=e.beo_id ORDER BY s.sequence DESC LIMIT 1) AS archetype "
        f"FROM entities e WHERE {' AND '.join(clauses)} "
        "ORDER BY e.created_at DESC LIMIT ?",
        (*parameters, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def pg_lock(connection) -> None:
    """Optional serialization hook used by callers that write snapshots in bulk."""
    if IS_TIMESCALE:
        connection.execute("SELECT pg_advisory_xact_lock(?)", (72184960872658,))
