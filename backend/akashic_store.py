"""Database-backed Akashic Index operations.

The store is append-only by convention and, on TimescaleDB, enforced by
database triggers and role grants. A database owner can still rewrite history;
the chain proves internal consistency, not external anchoring.
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from typing import Any

from . import akashic
from .database import IS_TIMESCALE, db

APPEND_LOCK_ID = 72184960872657
CHECKPOINT_INTERVAL = 64
MAX_VERIFY_ENTRIES = 5000
MAX_LIST_LIMIT = 200


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _row_to_entry(row) -> dict[str, Any]:
    payload = json.loads(row["payload_json"])
    return {
        "sequence": int(row["sequence"]),
        "beo_id": row["beo_id"],
        "kind": row["kind"],
        "payload": payload,
        "payload_hash": row["payload_hash"],
        "sense": row["sense"],
        "antisense": row["antisense"],
        "information_gain": float(row["information_gain"]),
        "entropy_cost": float(row["entropy_cost"]),
        "depth_delta": float(row["depth_delta"]),
        "occurred_at": row["occurred_at"],
        "actor_id": row["actor_id"],
        "is_public": bool(row["is_public"]),
        "protocol_version": row["protocol_version"],
        "previous_hash": row["previous_hash"],
        "entry_hash": row["entry_hash"],
        "chain_hash": row["chain_hash"],
    }


def append_entry(
    connection,
    *,
    beo_id: str,
    kind: str,
    payload: dict[str, Any],
    information_gain: float = 1.0,
    entropy_cost: float = 0.0,
    actor_id: str | None = None,
    is_public: bool = False,
    occurred_at: str | None = None,
) -> dict[str, Any]:
    """Append one entry with a globally serialized chain head."""
    if not isinstance(payload, dict):
        raise akashic.AkashicError("The ledger payload must be a JSON object.")
    if IS_TIMESCALE:
        # Serialize head-read + insert across API workers.
        connection.execute("SELECT pg_advisory_xact_lock(?)", (APPEND_LOCK_ID,))
    last = connection.execute(
        "SELECT sequence,chain_hash FROM akashic_entries ORDER BY sequence DESC LIMIT 1"
    ).fetchone()
    sequence = int(last["sequence"]) + 1 if last else 0
    previous_hash = last["chain_hash"] if last else akashic.GENESIS_PARENT
    entry = akashic.build_entry(
        sequence=sequence,
        previous_hash=previous_hash,
        beo_id=beo_id,
        kind=kind,
        payload=payload,
        information_gain=information_gain,
        entropy_cost=entropy_cost,
        occurred_at=occurred_at or utc_now(),
        actor_id=actor_id,
    )
    payload_json = akashic.canonical_json_bytes(entry.payload).decode("utf-8")
    connection.execute(
        "INSERT INTO akashic_entries("
        "sequence,beo_id,kind,payload_json,payload_hash,sense,antisense,"
        "information_gain,entropy_cost,depth_delta,occurred_at,actor_id,is_public,"
        "protocol_version,previous_hash,entry_hash,chain_hash"
        ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            entry.sequence,
            entry.beo_id,
            entry.kind,
            payload_json,
            entry.payload_hash,
            entry.sense,
            entry.antisense,
            entry.information_gain,
            entry.entropy_cost,
            max(0.0, entry.information_gain - entry.entropy_cost),
            entry.occurred_at,
            entry.actor_id,
            bool(is_public),
            entry.protocol_version,
            entry.previous_hash,
            entry.entry_hash,
            entry.chain_hash,
        ),
    )
    result = entry.as_dict()
    result["depth_delta"] = max(0.0, entry.information_gain - entry.entropy_cost)
    result["is_public"] = bool(is_public)
    result["payload_hash"] = entry.payload_hash
    result["occurred_at"] = entry.occurred_at
    if sequence and sequence % CHECKPOINT_INTERVAL == 0:
        result["checkpoint"] = create_checkpoint(
            connection, scope="global", scope_id="", window=CHECKPOINT_INTERVAL
        )
    return result


def get_entry(connection, sequence: int) -> dict[str, Any] | None:
    row = connection.execute("SELECT * FROM akashic_entries WHERE sequence=?", (int(sequence),)).fetchone()
    return _row_to_entry(row) if row else None


def list_entries(
    connection,
    *,
    beo_id: str | None = None,
    limit: int = 50,
    before_sequence: int | None = None,
    include_private: bool = False,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), MAX_LIST_LIMIT))
    clauses: list[str] = []
    parameters: list[Any] = []
    if beo_id:
        if not _valid_beo_id(beo_id):
            raise akashic.AkashicError("beo_id must be a canonical BEO identifier.")
        clauses.append("beo_id=?")
        parameters.append(beo_id)
    if not include_private:
        clauses.append("is_public=?")
        parameters.append(True)
    if before_sequence is not None:
        clauses.append("sequence<?")
        parameters.append(int(before_sequence))
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = connection.execute(
        f"SELECT * FROM akashic_entries{where} ORDER BY sequence DESC LIMIT ?",
        (*parameters, limit),
    ).fetchall()
    return [_row_to_entry(row) for row in rows]


def entry_counts(connection, beo_id: str) -> dict[str, float]:
    row = connection.execute(
        "SELECT COUNT(*) AS entries, "
        "COALESCE(SUM(information_gain),0) AS gain, "
        "COALESCE(SUM(entropy_cost),0) AS cost, "
        "COALESCE(SUM(depth_delta),0) AS depth, "
        "MAX(sequence) AS head_sequence "
        "FROM akashic_entries WHERE beo_id=?",
        (beo_id,),
    ).fetchone()
    return {
        "entries": int(row["entries"]),
        "information_gain": float(row["gain"]),
        "entropy_cost": float(row["cost"]),
        "depth_accounting": float(row["depth"]),
        "head_sequence": int(row["head_sequence"]) if row["head_sequence"] is not None else 0,
    }


def kind_distribution(connection, beo_id: str) -> dict[str, int]:
    rows = connection.execute(
        "SELECT kind, COUNT(*) AS count FROM akashic_entries WHERE beo_id=? GROUP BY kind ORDER BY kind",
        (beo_id,),
    ).fetchall()
    return {row["kind"]: int(row["count"]) for row in rows}


def chain_status(connection) -> dict[str, Any]:
    row = connection.execute(
        "SELECT COUNT(*) AS entries, COALESCE(MAX(sequence),-1) AS head_sequence FROM akashic_entries"
    ).fetchone()
    head = connection.execute(
        "SELECT chain_hash,occurred_at FROM akashic_entries ORDER BY sequence DESC LIMIT 1"
    ).fetchone()
    checkpoint = connection.execute(
        "SELECT id,root_hash,head_hash,end_sequence,entry_count,created_at,signature,signer_key "
        "FROM akashic_checkpoints ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    return {
        "entries": int(row["entries"]),
        "head_sequence": int(row["head_sequence"]),
        "head_hash": head["chain_hash"] if head else akashic.GENESIS_PARENT,
        "last_entry_at": head["occurred_at"] if head else None,
        "last_checkpoint": dict(checkpoint) if checkpoint else None,
        "checkpoint_interval": CHECKPOINT_INTERVAL,
        "protocol_version": akashic.PROTOCOL_VERSION,
        "global_immutability": False,
        "immutability_note": "Local append-only chain with database triggers. A database owner can still rewrite it.",
    }


def verify_chain(connection, *, max_entries: int = MAX_VERIFY_ENTRIES) -> dict[str, Any]:
    rows = connection.execute(
        "SELECT * FROM akashic_entries ORDER BY sequence ASC LIMIT ?",
        (int(max_entries),),
    ).fetchall()
    previous = akashic.GENESIS_PARENT
    expected_sequence = 0
    checks = 0
    for row in rows:
        entry = _row_to_entry(row)
        if entry["sequence"] != expected_sequence:
            return {
                "valid": False,
                "checked": checks,
                "failed_sequence": entry["sequence"],
                "reason": "sequence_gap",
            }
        if entry["previous_hash"] != previous:
            return {
                "valid": False,
                "checked": checks,
                "failed_sequence": entry["sequence"],
                "reason": "previous_hash",
            }
        rebuilt = akashic.build_entry(
            sequence=entry["sequence"],
            previous_hash=entry["previous_hash"],
            beo_id=entry["beo_id"],
            kind=entry["kind"],
            payload=entry["payload"],
            information_gain=entry["information_gain"],
            entropy_cost=entry["entropy_cost"],
            occurred_at=entry["occurred_at"],
            actor_id=entry["actor_id"],
        )
        if rebuilt.entry_hash != entry["entry_hash"] or rebuilt.chain_hash != entry["chain_hash"]:
            return {
                "valid": False,
                "checked": checks,
                "failed_sequence": entry["sequence"],
                "reason": "entry_hash",
            }
        previous = entry["chain_hash"]
        expected_sequence += 1
        checks += 1
    total = connection.execute("SELECT COUNT(*) AS count FROM akashic_entries").fetchone()["count"]
    truncated = int(total) > len(rows)
    return {
        "valid": True,
        "checked": checks,
        "truncated": truncated,
        "total_entries": int(total),
        "head_hash": previous,
        "protocol_version": akashic.PROTOCOL_VERSION,
    }


def create_checkpoint(
    connection,
    *,
    scope: str = "global",
    scope_id: str = "",
    signature: str | None = None,
    signer_key: str | None = None,
    window: int | None = None,
) -> dict[str, Any]:
    if scope not in {"global", "beo"}:
        raise akashic.AkashicError("Checkpoint scope must be 'global' or 'beo'.")
    if scope == "global":
        if window:
            rows = connection.execute(
                "SELECT sequence,entry_hash,chain_hash FROM akashic_entries "
                "ORDER BY sequence DESC LIMIT ?",
                (int(window),),
            ).fetchall()[::-1]
        else:
            rows = connection.execute(
                "SELECT sequence,entry_hash,chain_hash FROM akashic_entries ORDER BY sequence ASC"
            ).fetchall()
    else:
        if not _valid_beo_id(scope_id):
            raise akashic.AkashicError("A BEO checkpoint requires a canonical scope_id.")
        rows = connection.execute(
            "SELECT sequence,entry_hash,chain_hash FROM akashic_entries WHERE beo_id=? ORDER BY sequence ASC",
            (scope_id,),
        ).fetchall()
    if not rows:
        raise akashic.AkashicError("No entries exist for this checkpoint scope.")
    root = akashic.merkle_root([row["entry_hash"] for row in rows])
    checkpoint = {
        "id": "ckpt_" + secrets.token_hex(16),
        "scope": scope,
        "scope_id": scope_id,
        "start_sequence": int(rows[0]["sequence"]),
        "end_sequence": int(rows[-1]["sequence"]),
        "entry_count": len(rows),
        "root_hash": root,
        "head_hash": rows[-1]["chain_hash"],
        "created_at": utc_now(),
        "signature": signature,
        "signer_key": signer_key,
    }
    connection.execute(
        "INSERT INTO akashic_checkpoints("
        "id,scope,scope_id,start_sequence,end_sequence,entry_count,root_hash,head_hash,"
        "created_at,signature,signer_key"
        ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            checkpoint["id"],
            checkpoint["scope"],
            checkpoint["scope_id"],
            checkpoint["start_sequence"],
            checkpoint["end_sequence"],
            checkpoint["entry_count"],
            checkpoint["root_hash"],
            checkpoint["head_hash"],
            checkpoint["created_at"],
            checkpoint["signature"],
            checkpoint["signer_key"],
        ),
    )
    return checkpoint


def list_checkpoints(connection, limit: int = 20) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT * FROM akashic_checkpoints ORDER BY created_at DESC LIMIT ?",
        (max(1, min(int(limit), 100)),),
    ).fetchall()
    return [dict(row) for row in rows]


def _valid_beo_id(value: str) -> bool:
    return isinstance(value, str) and len(value) == 68 and value.startswith("beo_") and all(
        character in "0123456789abcdef" for character in value[4:]
    )
