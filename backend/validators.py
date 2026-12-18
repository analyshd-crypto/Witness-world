"""Validator registry, Ed25519 attestations, HHI controls, and slashing flow.

The registry is a local coordination record. Attestations are real Ed25519
signatures over a canonical checkpoint message, but a quorum here proves only
that the listed local keys signed a root. It does not create a distributed
network, economic finality, or protection against a database administrator.
"""

from __future__ import annotations

import json
import math
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import akashic, protocol

QUORUM_NUMERATOR = 2
QUORUM_DENOMINATOR = 3
MIN_ACTIVE_VALIDATORS = 1
SIGNATURE_MAX_DRIFT_SECONDS = 900
DISPUTE_WINDOW_HOURS = 72


class ValidatorError(ValueError):
    """Raised when a validator operation violates protocol rules."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _parse_iso(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValidatorError("A signed_at ISO-8601 timestamp is required.")
    text = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidatorError("A signed_at ISO-8601 timestamp is required.") from exc
    if parsed.tzinfo is None:
        raise ValidatorError("signed_at must include a timezone.")
    return parsed


def _finite_nonnegative(value: float, label: str) -> float:
    if isinstance(value, bool):
        raise ValidatorError(f"{label} must be a finite non-negative number.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidatorError(f"{label} must be a finite non-negative number.") from exc
    if not math.isfinite(number) or number < 0:
        raise ValidatorError(f"{label} must be a finite non-negative number.")
    return number


def attestation_message(validator_id: str, checkpoint_root: str, signed_at: str) -> bytes:
    """Canonical bytes that a validator signs."""
    if not isinstance(checkpoint_root, str) or len(checkpoint_root) != 64:
        raise ValidatorError("A 64-character checkpoint root is required.")
    return akashic.canonical_json_bytes(
        {
            "domain": "trion-validator-attestation-v1",
            "validator_id": validator_id,
            "checkpoint_root": checkpoint_root,
            "signed_at": signed_at,
        }
    )


def register_validator(
    connection,
    *,
    owner_user_id: str,
    display_name: str,
    public_key_hex: str,
    stake: float,
    continent: str,
    region: str,
    jurisdiction: str,
    endpoint: str = "",
) -> dict[str, Any]:
    name = " ".join(str(display_name).split())[:120]
    if not name:
        raise ValidatorError("A validator display name is required.")
    key = (public_key_hex or "").strip().lower()
    if len(key) != 64 or any(character not in "0123456789abcdef" for character in key):
        raise ValidatorError("public_key must be 32 Ed25519 public-key bytes encoded as 64 hex characters.")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key))
    except ValueError as exc:
        raise ValidatorError("public_key is not a valid Ed25519 public key.") from exc
    stake_value = _finite_nonnegative(stake, "stake")
    existing = connection.execute(
        "SELECT * FROM validator_nodes WHERE public_key=?", (key,)
    ).fetchone()
    if existing:
        if existing["owner_user_id"] != owner_user_id:
            raise ValidatorError("This public key is registered to another account.")
        return dict(existing)
    validator_id = "val_" + akashic.sha3_hex(bytes.fromhex(key))[:24]
    record = {
        "validator_id": validator_id,
        "owner_user_id": owner_user_id,
        "public_key": key,
        "display_name": name,
        "endpoint": (endpoint or "").strip()[:200],
        "stake": stake_value,
        "continent": (continent or "unknown").strip()[:40] or "unknown",
        "region": (region or "unknown").strip()[:80] or "unknown",
        "jurisdiction": (jurisdiction or "unknown").strip()[:80] or "unknown",
        "status": "active",
        "registered_at": utc_now(),
        "last_attestation_at": None,
    }
    connection.execute(
        "INSERT INTO validator_nodes("
        "validator_id,owner_user_id,public_key,display_name,endpoint,stake,continent,region,"
        "jurisdiction,status,registered_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            record["validator_id"],
            record["owner_user_id"],
            record["public_key"],
            record["display_name"],
            record["endpoint"],
            record["stake"],
            record["continent"],
            record["region"],
            record["jurisdiction"],
            record["status"],
            record["registered_at"],
        ),
    )
    return record


def get_validator(connection, validator_id: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM validator_nodes WHERE validator_id=?", (validator_id,)
    ).fetchone()
    return dict(row) if row else None


def list_validators(connection, *, limit: int = 200) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT validator_id,display_name,endpoint,stake,continent,region,jurisdiction,status,"
        "registered_at,last_attestation_at FROM validator_nodes ORDER BY registered_at ASC LIMIT ?",
        (max(1, min(int(limit), 1000)),),
    ).fetchall()
    return [dict(row) for row in rows]


def attest(
    connection,
    *,
    validator_id: str,
    checkpoint_root: str,
    signature_hex: str,
    signed_at: str,
) -> dict[str, Any]:
    validator = get_validator(connection, validator_id)
    if validator is None:
        raise ValidatorError("Unknown validator.")
    if validator["status"] != "active":
        raise ValidatorError("Only active validators may attest.")
    root = (checkpoint_root or "").lower()
    checkpoint = connection.execute(
        "SELECT id FROM akashic_checkpoints WHERE root_hash=? LIMIT 1", (root,)
    ).fetchone()
    if checkpoint is None:
        raise ValidatorError("The checkpoint root does not match a recorded checkpoint.")
    signed = _parse_iso(signed_at)
    now = datetime.now(timezone.utc)
    if abs((now - signed).total_seconds()) > SIGNATURE_MAX_DRIFT_SECONDS:
        raise ValidatorError("The attestation timestamp is outside the accepted clock window.")
    signature = (signature_hex or "").strip().lower()
    if len(signature) != 128 or any(character not in "0123456789abcdef" for character in signature):
        raise ValidatorError("signature must be 64 Ed25519 signature bytes encoded as 128 hex characters.")
    public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(validator["public_key"]))
    try:
        public_key.verify(bytes.fromhex(signature), attestation_message(validator_id, root, signed_at))
    except InvalidSignature as exc:
        raise ValidatorError("The attestation signature is invalid.") from exc
    received_at = utc_now()
    existing = connection.execute(
        "SELECT id FROM validator_attestations WHERE validator_id=? AND checkpoint_root=?",
        (validator_id, root),
    ).fetchone()
    if existing is None:
        connection.execute(
            "INSERT INTO validator_attestations(validator_id,checkpoint_root,signature,signed_at,received_at) "
            "VALUES(?,?,?,?,?)",
            (validator_id, root, signature, signed_at, received_at),
        )
    connection.execute(
        "UPDATE validator_nodes SET last_attestation_at=? WHERE validator_id=?",
        (received_at, validator_id),
    )
    return {
        "validator_id": validator_id,
        "checkpoint_root": root,
        "accepted": True,
        "signed_at": signed_at,
        "received_at": received_at,
        "finality": checkpoint_finality(connection, root),
    }


def checkpoint_finality(connection, checkpoint_root: str) -> dict[str, Any]:
    rows = connection.execute(
        "SELECT v.validator_id,v.stake,v.continent,v.region,v.jurisdiction "
        "FROM validator_attestations a JOIN validator_nodes v ON v.validator_id=a.validator_id "
        "WHERE a.checkpoint_root=? AND v.status='active'",
        (checkpoint_root,),
    ).fetchall()
    active = connection.execute(
        "SELECT COUNT(*) AS count, COALESCE(SUM(stake),0) AS stake FROM validator_nodes WHERE status='active'"
    ).fetchone()
    attestations = [dict(row) for row in rows]
    attested_stake = math.fsum(row["stake"] for row in attestations)
    total_stake = float(active["stake"])
    total_weight = attested_stake if attested_stake > 0 else float(len(attestations))
    denominator = total_stake if total_stake > 0 else float(active["count"])
    share = (total_weight / denominator) if denominator > 0 else 0.0
    consensus = share >= QUORUM_NUMERATOR / QUORUM_DENOMINATOR
    return {
        "checkpoint_root": checkpoint_root,
        "attestations": len(attestations),
        "attested_stake": attested_stake,
        "total_active_stake": total_stake,
        "attested_share": min(1.0, share),
        "quorum_threshold": QUORUM_NUMERATOR / QUORUM_DENOMINATOR,
        "quorum_met": bool(consensus and len(attestations) >= MIN_ACTIVE_VALIDATORS),
        "basis": "stake_weight" if total_stake > 0 else "validator_count",
        "note": "Local signature quorum only; not distributed economic finality.",
    }


def network_status(connection) -> dict[str, Any]:
    validators = list_validators(connection, limit=1000)
    stakes = [row["stake"] for row in validators if row["status"] == "active"]
    diversity = protocol.validator_diversity(stakes) if stakes else {"hhi": None, "hhi_basis": "no_validators"}
    tier = protocol.hhi_response_tier(diversity["hhi"])
    continents: dict[str, float] = {}
    regions: dict[str, float] = {}
    jurisdictions: dict[str, float] = {}
    total = math.fsum(stakes)
    for row in validators:
        if row["status"] != "active":
            continue
        share = (row["stake"] / total) if total > 0 else (1 / len(validators) if validators else 0)
        for key, bucket in (
            (row["continent"], continents),
            (row["region"], regions),
            (row["jurisdiction"], jurisdictions),
        ):
            bucket[key] = bucket.get(key, 0.0) + share
    geographic = protocol.geographic_validator_status(
        list(continents.values()), list(regions.values()), list(jurisdictions.values())
    ) if validators else {"satisfied": False, "reason": "no_validators"}
    return {
        "validators": validators,
        "active_count": len(stakes),
        "total_stake": total,
        "hhi": diversity["hhi"],
        "hhi_basis": diversity["hhi_basis"],
        "response_tier": tier,
        "geographic": geographic,
        "continent_count": len([value for value in continents.values() if value > 0]),
        "note": "Coordination correlations are not measured; HHI is a stake-only proxy.",
    }


def register_incident(
    connection,
    *,
    validator_id: str,
    condition: str,
    evidence: dict[str, Any],
    below_threshold_days: float = 0.0,
    uptime_shortfall_days: float = 0.0,
) -> dict[str, Any]:
    validator = get_validator(connection, validator_id)
    if validator is None:
        raise ValidatorError("Unknown validator.")
    try:
        assessment = protocol.validator_slash_amount(
            condition,
            float(validator["stake"]),
            below_threshold_days=below_threshold_days,
            uptime_shortfall_days=uptime_shortfall_days,
        )
    except ValueError as exc:
        raise ValidatorError(str(exc)) from exc
    now = datetime.now(timezone.utc)
    incident = {
        "id": "inc_" + secrets.token_hex(12),
        "validator_id": validator_id,
        "condition": condition,
        "slash_fraction": assessment["proposed_rate"],
        "amount": assessment["proposed_amount"],
        "evidence_json": json.dumps(evidence or {}, sort_keys=True, separators=(",", ":")),
        "status": "pending_dispute",
        "created_at": now.isoformat(timespec="microseconds"),
        "challenge_deadline": (now + timedelta(hours=DISPUTE_WINDOW_HOURS)).isoformat(timespec="microseconds"),
        "resolved_at": None,
    }
    connection.execute(
        "INSERT INTO validator_incidents("
        "id,validator_id,condition,slash_fraction,amount,evidence_json,status,created_at,challenge_deadline) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (
            incident["id"],
            incident["validator_id"],
            incident["condition"],
            incident["slash_fraction"],
            incident["amount"],
            incident["evidence_json"],
            incident["status"],
            incident["created_at"],
            incident["challenge_deadline"],
        ),
    )
    incident["assessment"] = assessment
    incident["incident_id"] = incident["id"]
    return incident


def _serialize_incident(row: Any) -> dict[str, Any]:
    item = dict(row)
    try:
        item["evidence"] = json.loads(item.pop("evidence_json", "{}") or "{}")
    except (TypeError, ValueError):
        item["evidence"] = {}
    item["incident_id"] = item.get("id")
    return item


def _serialize_dispute(row: Any) -> dict[str, Any]:
    item = dict(row)
    try:
        item["reviewers"] = json.loads(item.pop("reviewer_json", "[]") or "[]")
    except (TypeError, ValueError):
        item["reviewers"] = []
    item["dispute_id"] = item.get("id")
    return item


def list_incidents(connection, *, validator_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    if validator_id:
        rows = connection.execute(
            "SELECT * FROM validator_incidents WHERE validator_id=? ORDER BY created_at DESC LIMIT ?",
            (validator_id, max(1, min(int(limit), 100))),
        ).fetchall()
    else:
        rows = connection.execute(
            "SELECT * FROM validator_incidents ORDER BY created_at DESC LIMIT ?",
            (max(1, min(int(limit), 100)),),
        ).fetchall()
    return [_serialize_incident(row) for row in rows]


def list_disputes(
    connection,
    *,
    incident_id: str | None = None,
    validator_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    parameters: list[Any] = []
    if incident_id:
        clauses.append("incident_id=?")
        parameters.append(incident_id)
    if validator_id:
        clauses.append("validator_id=?")
        parameters.append(validator_id)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    rows = connection.execute(
        "SELECT * FROM validator_disputes" + where + " ORDER BY created_at DESC LIMIT ?",
        (*parameters, max(1, min(int(limit), 100))),
    ).fetchall()
    return [_serialize_dispute(row) for row in rows]


def get_dispute(connection, dispute_id: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM validator_disputes WHERE id=?", (dispute_id,)
    ).fetchone()
    return _serialize_dispute(row) if row else None


def file_dispute(
    connection,
    *,
    incident_id: str,
    owner_user_id: str,
    bond: float,
    reviewers: list[str] | None = None,
) -> dict[str, Any]:
    incident = connection.execute(
        "SELECT * FROM validator_incidents WHERE id=?", (incident_id,)
    ).fetchone()
    if incident is None:
        raise ValidatorError("Unknown slashing incident.")
    validator = get_validator(connection, incident["validator_id"])
    if validator is None or validator["owner_user_id"] != owner_user_id:
        raise ValidatorError("Only the validator owner may file this dispute.")
    if incident["status"] != "pending_dispute":
        raise ValidatorError("This incident is no longer open for dispute.")
    deadline = _parse_iso(incident["challenge_deadline"])
    if datetime.now(timezone.utc) > deadline:
        raise ValidatorError("The 72-hour dispute window has closed.")
    bond_value = _finite_nonnegative(bond, "bond")
    if bond_value <= 0:
        raise ValidatorError("A positive challenge bond is required.")
    record = {
        "id": "dsp_" + secrets.token_hex(12),
        "incident_id": incident_id,
        "validator_id": incident["validator_id"],
        "bond": bond_value,
        "status": "open",
        "reviewer_json": json.dumps(reviewers or [], sort_keys=True, separators=(",", ":")),
        "created_at": utc_now(),
        "resolved_at": None,
    }
    connection.execute(
        "INSERT INTO validator_disputes(id,incident_id,validator_id,bond,status,reviewer_json,created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (
            record["id"],
            record["incident_id"],
            record["validator_id"],
            record["bond"],
            record["status"],
            record["reviewer_json"],
            record["created_at"],
        ),
    )
    record["dispute_id"] = record["id"]
    record["reviewers"] = list(reviewers or [])
    return record


def resolve_dispute(
    connection,
    *,
    dispute_id: str,
    reviewer_user_id: str,
    outcome: str,
    reviewers: list[str] | None = None,
) -> dict[str, Any]:
    if outcome not in {"upheld", "rejected"}:
        raise ValidatorError("Outcome must be 'upheld' or 'rejected'.")
    dispute = connection.execute(
        "SELECT * FROM validator_disputes WHERE id=?", (dispute_id,)
    ).fetchone()
    if dispute is None:
        raise ValidatorError("Unknown dispute.")
    if dispute["status"] != "open":
        raise ValidatorError("This dispute is already resolved.")
    resolved_at = utc_now()
    connection.execute(
        "UPDATE validator_disputes SET status=?, reviewer_json=?, resolved_at=? WHERE id=?",
        (
            outcome,
            json.dumps(reviewers or [reviewer_user_id], sort_keys=True, separators=(",", ":")),
            resolved_at,
            dispute_id,
        ),
    )
    incident_status = "reversed" if outcome == "upheld" else "upheld"
    connection.execute(
        "UPDATE validator_incidents SET status=?, resolved_at=? WHERE id=?",
        (incident_status, resolved_at, dispute["incident_id"]),
    )
    return {
        "dispute_id": dispute_id,
        "outcome": outcome,
        "incident_status": incident_status,
        "resolved_at": resolved_at,
        "bond_returned": outcome == "upheld",
        "note": "Local reviewer decision. A private key consensus cannot prove real-world conduct.",
    }
