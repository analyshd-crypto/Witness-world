"""Akashic Index cryptographic primitives and append-only chain logic.

The Akashic Index is the protocol's historical witness store. This module
implements the deterministic, dependency-free core used by the database layer
and tests:

* canonical JSON encoding and SHA3-256 digests,
* canonical entity normalization and BEO identifiers,
* the complementary-strand digest layout shared with the Rust core,
* Merkle checkpoints over entry digests,
* an in-memory reference chain with tamper detection.

It is an accounting and integrity mechanism. It does not prove that a payload
is true, that an entity exists, or that the history is globally replicated.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

PROTOCOL_VERSION = "akashic-v1"
MAX_ENTRY_BYTES = 1_000_000
DIGEST_HEX_LENGTH = 64


class AkashicError(ValueError):
    """Raised when an entry violates the ledger's encoding rules."""


def sha3_hex(payload: bytes) -> str:
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("sha3_hex requires bytes.")
    return hashlib.sha3_256(bytes(payload)).hexdigest()


def normalize_entity_name(value: str) -> str:
    """Normalize a public entity name into the canonical identifier input.

    This mirrors ``make_beo_id`` in the API: NFKD, ASCII-fold, lowercase, and
    collapse every non-alphanumeric run into a single underscore. It is a
    stable naming convention, not proof of real-world identity.
    """
    if not isinstance(value, str):
        raise TypeError("An entity name must be text.")
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").lower()
    normalized = re.sub(r"[^a-z0-9]+", "_", normalized).strip("_")
    return normalized or "entity"


def beo_id_for(name: str) -> str:
    """Return the canonical BEO identifier for a public entity name."""
    return "beo_" + sha3_hex(normalize_entity_name(name).encode("utf-8"))


def canonical_json_bytes(payload: Any) -> bytes:
    """Encode a JSON-compatible value deterministically as UTF-8 bytes."""
    try:
        text = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise AkashicError("The payload is not canonical JSON.") from exc
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_ENTRY_BYTES:
        raise AkashicError("The ledger payload exceeds the 1 MB protocol limit.")
    return encoded


def payload_digest(payload: Any) -> str:
    return sha3_hex(canonical_json_bytes(payload))


def complementary_strands(payload: bytes) -> dict[str, str]:
    """Return the sense / antisense / payload digests used by the Rust core.

    Layout matches ``rust/trion-core`` byte-for-byte:
    sense = SHA3-256(payload || 0x00),
    antisense = SHA3-256(payload || 0xff) XOR NOT sense,
    payload_hash = SHA3-256(payload).
    """
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("Complementary strands require bytes.")
    data = bytes(payload)
    if len(data) > MAX_ENTRY_BYTES:
        raise AkashicError("The strand payload exceeds the 1 MB protocol limit.")
    sense_raw = hashlib.sha3_256(data + b"\x00").digest()
    antisense_raw = hashlib.sha3_256(data + b"\xff").digest()
    antisense = bytes(value ^ (sense_raw[index] ^ 0xFF) for index, value in enumerate(antisense_raw))
    return {
        "sense": sense_raw.hex(),
        "antisense": antisense.hex(),
        "payload_hash": hashlib.sha3_256(data).hexdigest(),
    }


def _require_digest(value: str, label: str) -> bytes:
    if not isinstance(value, str) or len(value) != DIGEST_HEX_LENGTH:
        raise AkashicError(f"{label} must be a 64-character lowercase hex digest.")
    try:
        return bytes.fromhex(value)
    except ValueError as exc:
        raise AkashicError(f"{label} must be a 64-character lowercase hex digest.") from exc


def merkle_root(digests: Sequence[str]) -> str:
    """Compute a domain-separated Merkle root over hex entry digests.

    Empty input yields SHA3-256(b""). Leaves are used as raw bytes; each parent
    is SHA3-256(0x01 || left || right). Odd nodes are paired with themselves.
    """
    if not digests:
        return hashlib.sha3_256(b"").hexdigest()
    level = [_require_digest(value, f"entry digest {index}") for index, value in enumerate(digests)]
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [
            hashlib.sha3_256(b"\x01" + level[index] + level[index + 1]).digest()
            for index in range(0, len(level), 2)
        ]
    return level[0].hex()


def chain_digest(previous_hash: str, entry_hash: str) -> str:
    """Link an entry hash to the previous chain hash."""
    _require_digest(previous_hash, "previous_hash")
    _require_digest(entry_hash, "entry_hash")
    return hashlib.sha3_256(b"\x02" + bytes.fromhex(previous_hash) + bytes.fromhex(entry_hash)).hexdigest()


@dataclass(frozen=True)
class LedgerEntry:
    sequence: int
    previous_hash: str
    entry_hash: str
    chain_hash: str
    beo_id: str
    kind: str
    occurred_at: str
    payload: Mapping[str, Any]
    payload_hash: str
    sense: str
    antisense: str
    information_gain: float
    entropy_cost: float
    actor_id: str | None = None
    protocol_version: str = PROTOCOL_VERSION

    def as_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "previous_hash": self.previous_hash,
            "entry_hash": self.entry_hash,
            "chain_hash": self.chain_hash,
            "beo_id": self.beo_id,
            "kind": self.kind,
            "occurred_at": self.occurred_at,
            "payload": dict(self.payload),
            "payload_hash": self.payload_hash,
            "sense": self.sense,
            "antisense": self.antisense,
            "information_gain": self.information_gain,
            "entropy_cost": self.entropy_cost,
            "actor_id": self.actor_id,
            "protocol_version": self.protocol_version,
        }


def _finite_nonnegative(value: float, label: str) -> float:
    if isinstance(value, bool):
        raise AkashicError(f"{label} must be a finite non-negative number.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise AkashicError(f"{label} must be a finite non-negative number.") from exc
    if not (number == number and number not in (float("inf"), float("-inf"))) or number < 0:
        raise AkashicError(f"{label} must be a finite non-negative number.")
    return number


def build_entry(
    *,
    sequence: int,
    previous_hash: str,
    beo_id: str,
    kind: str,
    payload: Any,
    information_gain: float,
    entropy_cost: float,
    occurred_at: str,
    actor_id: str | None = None,
) -> LedgerEntry:
    """Construct a single deterministic ledger entry.

    ``information_gain`` and ``entropy_cost`` are caller-supplied accounting
    quantities. The chain records them; it does not independently measure them.
    """
    if sequence < 0:
        raise AkashicError("sequence must be non-negative.")
    if not isinstance(beo_id, str) or not beo_id.startswith("beo_"):
        raise AkashicError("beo_id must be a canonical BEO identifier.")
    if not isinstance(kind, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", kind):
        raise AkashicError("kind must be a short lowercase identifier.")
    if not isinstance(occurred_at, str) or not occurred_at:
        raise AkashicError("occurred_at must be an ISO-8601 timestamp string.")
    gain = _finite_nonnegative(information_gain, "information_gain")
    cost = _finite_nonnegative(entropy_cost, "entropy_cost")
    body = canonical_json_bytes(payload)
    digest = sha3_hex(body)
    strands = complementary_strands(body)
    header = {
        "sequence": sequence,
        "previous_hash": previous_hash,
        "beo_id": beo_id,
        "kind": kind,
        "occurred_at": occurred_at,
        "payload_hash": digest,
        "information_gain": gain,
        "entropy_cost": cost,
        "actor_id": actor_id,
        "protocol_version": PROTOCOL_VERSION,
    }
    entry_hash = payload_digest(header)
    chain = chain_digest(previous_hash, entry_hash)
    return LedgerEntry(
        sequence=sequence,
        previous_hash=previous_hash,
        entry_hash=entry_hash,
        chain_hash=chain,
        beo_id=beo_id,
        kind=kind,
        occurred_at=occurred_at,
        payload=payload,
        payload_hash=digest,
        sense=strands["sense"],
        antisense=strands["antisense"],
        information_gain=gain,
        entropy_cost=cost,
        actor_id=actor_id,
    )


GENESIS_PARENT = "0" * DIGEST_HEX_LENGTH


@dataclass
class AkashicChain:
    """In-memory reference chain used for tests and deterministic replay."""

    entries: list[LedgerEntry] = field(default_factory=list)

    @property
    def last_hash(self) -> str:
        return self.entries[-1].chain_hash if self.entries else GENESIS_PARENT

    def append(
        self,
        *,
        beo_id: str,
        kind: str,
        payload: Any,
        information_gain: float,
        entropy_cost: float,
        occurred_at: str,
        actor_id: str | None = None,
    ) -> LedgerEntry:
        entry = build_entry(
            sequence=len(self.entries),
            previous_hash=self.last_hash,
            beo_id=beo_id,
            kind=kind,
            payload=payload,
            information_gain=information_gain,
            entropy_cost=entropy_cost,
            occurred_at=occurred_at,
            actor_id=actor_id,
        )
        self.entries.append(entry)
        return entry

    def root(self) -> str:
        return merkle_root([entry.entry_hash for entry in self.entries])

    def verify(self) -> dict[str, Any]:
        """Recompute every link and report the first failure, if any."""
        previous = GENESIS_PARENT
        for index, entry in enumerate(self.entries):
            if entry.sequence != index:
                return {"valid": False, "failed_sequence": index, "reason": "sequence"}
            if entry.previous_hash != previous:
                return {"valid": False, "failed_sequence": index, "reason": "previous_hash"}
            rebuilt = build_entry(
                sequence=entry.sequence,
                previous_hash=entry.previous_hash,
                beo_id=entry.beo_id,
                kind=entry.kind,
                payload=entry.payload,
                information_gain=entry.information_gain,
                entropy_cost=entry.entropy_cost,
                occurred_at=entry.occurred_at,
                actor_id=entry.actor_id,
            )
            if rebuilt.entry_hash != entry.entry_hash or rebuilt.chain_hash != entry.chain_hash:
                return {"valid": False, "failed_sequence": index, "reason": "entry_hash"}
            previous = entry.chain_hash
        return {
            "valid": True,
            "entries": len(self.entries),
            "root": self.root(),
            "head": previous,
            "protocol_version": PROTOCOL_VERSION,
        }

    def depth_by_entity(self) -> dict[str, float]:
        """Net informational depth per BEO: cumulative gain minus entropy cost."""
        totals: dict[str, float] = {}
        for entry in self.entries:
            totals[entry.beo_id] = totals.get(entry.beo_id, 0.0) + (entry.information_gain - entry.entropy_cost)
        return totals
