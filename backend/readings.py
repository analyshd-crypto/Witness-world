"""L6-L9 explicit readings stored in the append-only Akashic Index.

TRION ingests chain events; Witness World ingests entity actions and explicit
readings. A reading is a caller-supplied observation (ecological, liquidity,
energy, sovereign, species, or biological-time). It is stored as an Akashic
entry of kind ``reading.<kind>`` with a payload digest. The module never
invents inputs: every value comes from the caller and every result is labelled
as an unverified research candidate.
"""

from __future__ import annotations

import json
import math
import secrets
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from . import akashic, akashic_store, beo, calibration, protocol

READING_KINDS = (
    "biological_capital",
    "liquidity",
    "energy",
    "sovereign",
    "species",
    "rhythm",
)

KIND_LABELS = {
    "biological_capital": "L6.1 Biological Capital Index",
    "liquidity": "L7.1 Natural Liquidity Score",
    "energy": "L7.2 Energy Participation Index",
    "sovereign": "L8.1 Sovereign Behavioral Assessment",
    "species": "L9.1 Cross-Species Liquidity",
    "rhythm": "L6.2 Biological Rhythm Timer",
}


class ReadingError(ValueError):
    """Raised when a reading request violates the reading contract."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _number(inputs: Mapping[str, Any], key: str) -> float:
    value = inputs.get(key)
    if value is None or isinstance(value, bool):
        raise ReadingError(f"{key} must be a finite number.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ReadingError(f"{key} must be a finite number.") from exc
    if not math.isfinite(number):
        raise ReadingError(f"{key} must be a finite number.")
    return number


def _unit(inputs: Mapping[str, Any], key: str) -> float:
    value = _number(inputs, key)
    if not 0.0 <= value <= 1.0:
        raise ReadingError(f"{key} must be a number in [0, 1].")
    return value


def _compute_biological_capital(inputs: Mapping[str, Any]) -> dict[str, Any]:
    keys = (
        "net_primary_productivity",
        "biomass_density",
        "recovery_speed",
        "disturbance_magnitude",
        "endemic_species_count",
        "comparable_ecosystem_baseline",
        "keystone_connectivity",
    )
    values = {key: _number(inputs, key) for key in keys}
    values["keystone_connectivity"] = _unit(inputs, "keystone_connectivity")
    result = protocol.biological_capital_inputs(**values)
    return {
        "score": result.get("biological_capital"),
        "result": result,
        "notice": (
            "L6.1 components are caller-supplied ecological observations; they are not an "
            "IUCN assessment or a sensor measurement."
        ),
    }


def _compute_liquidity(inputs: Mapping[str, Any]) -> dict[str, Any]:
    keys = ("depth_entropy", "origin", "consistency", "stress_resilience")
    values = {key: _unit(inputs, key) for key in keys}
    score = protocol.natural_liquidity(**values)
    return {
        "score": score,
        "result": {"score": score, "health": protocol.liquidity_health(score)},
        "notice": (
            "L7.1 inputs are explicit caller-supplied normalized values; no order book or "
            "liquidity-provider index is connected."
        ),
    }


def _compute_energy(inputs: Mapping[str, Any]) -> dict[str, Any]:
    keys = ("value_creation_ratio", "activity_entropy", "deployer_commitment")
    values = {key: _unit(inputs, key) for key in keys}
    score = protocol.energy_participation(**values)
    return {
        "score": score,
        "result": {
            "value": score,
            "status": "normalized_local_clamp_no_90_day_baseline",
        },
        "notice": (
            "L7.2 components are caller-supplied normalized values; EP is a local clamp "
            "because no 90-day baseline exists."
        ),
    }


def _compute_sovereign(inputs: Mapping[str, Any]) -> dict[str, Any]:
    metrics = inputs.get("metrics")
    if not isinstance(metrics, Mapping):
        raise ReadingError("metrics must be an object with economic, institutional, social, governance and cross_capital values.")
    allowed = ("economic", "institutional", "social", "governance", "cross_capital")
    clean = {key: _unit(metrics, key) for key in allowed if metrics.get(key) is not None}
    ci95 = inputs.get("ci95")
    if ci95 is not None and not isinstance(ci95, Sequence):
        raise ReadingError("ci95 must contain two bounds when supplied.")
    context = inputs.get("cultural_context_vector")
    sources = inputs.get("data_sources") or []
    if isinstance(sources, (str, bytes)) or not isinstance(sources, Sequence):
        raise ReadingError("data_sources must be a list of source labels.")
    try:
        result = protocol.sovereign_behavioral_assessment(
            clean,
            ci95=[_number({"lower": ci95[0], "upper": ci95[1]}, "lower"), _number({"lower": ci95[0], "upper": ci95[1]}, "upper")] if ci95 is not None else None,
            cultural_context_vector=context,
            data_sources=[str(item) for item in sources],
        )
    except ValueError as exc:
        raise ReadingError(str(exc)) from exc
    return {
        "score": result.get("score"),
        "result": result,
        "notice": (
            "L8.1 is non-decisional caller-supplied arithmetic with dignity metadata. It cannot "
            "drive country ranking, lending, sanctions, or service access."
        ),
    }


def _compute_species(inputs: Mapping[str, Any]) -> dict[str, Any]:
    territory = protocol.territory_viability(
        _number(inputs, "viable_habitat_area"),
        _number(inputs, "minimum_viable_population_habitat_requirement"),
    )
    food = protocol.food_security(
        _number(inputs, "prey_biomass_density"),
        _number(inputs, "species_metabolic_requirement"),
    )
    reproduction = protocol.reproduction_rate(
        _number(inputs, "current_reproduction_rate"),
        _number(inputs, "historical_baseline_reproduction_rate"),
    )
    threats = inputs.get("threats")
    if not isinstance(threats, (Mapping, Sequence)) or isinstance(threats, (str, bytes)):
        raise ReadingError("threats must be an object of name -> [severity, proximity] or a list of threat objects.")
    pressure = protocol.threat_pressure(threats)
    score = protocol.cross_species_liquidity(territory, food, reproduction, pressure)
    return {
        "score": score,
        "result": {
            "territory_viability": territory,
            "food_security": food,
            "reproduction_rate": reproduction,
            "threat_pressure": pressure,
            "cross_species_liquidity": score,
        },
        "notice": (
            "L9.1 components are caller-supplied values. The result is not ecological truth, "
            "conservation credit, or a funding decision."
        ),
    }


def _compute_rhythm(inputs: Mapping[str, Any]) -> dict[str, Any]:
    raw = inputs.get("timestamp", utc_now())
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        epoch = float(raw)
    elif isinstance(raw, str):
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ReadingError("timestamp must be epoch seconds or an ISO-8601 timestamp.") from exc
        if parsed.tzinfo is None:
            raise ReadingError("timestamp must include a timezone.")
        epoch = parsed.timestamp()
    else:
        raise ReadingError("timestamp must be epoch seconds or an ISO-8601 timestamp.")
    if not math.isfinite(epoch) or epoch < 0:
        raise ReadingError("timestamp must be finite and non-negative.")
    return {
        "score": None,
        "result": {"epoch": epoch, "biological_time": protocol.biological_time(epoch)},
        "notice": (
            "L6.2 phases are derived from the supplied clock timestamp. No GPS, NTP, or "
            "biological rhythm sensor is connected."
        ),
    }


_COMPUTE = {
    "biological_capital": _compute_biological_capital,
    "liquidity": _compute_liquidity,
    "energy": _compute_energy,
    "sovereign": _compute_sovereign,
    "species": _compute_species,
    "rhythm": _compute_rhythm,
}


def _serialize(entry: Mapping[str, Any]) -> dict[str, Any]:
    try:
        payload = json.loads(entry.get("payload_json") or "{}")
    except (TypeError, ValueError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    stored_digest = payload.get("payload_digest")
    body = {key: value for key, value in payload.items() if key != "payload_digest"}
    try:
        verified = bool(stored_digest) and akashic.payload_digest(body) == stored_digest
    except (TypeError, ValueError):
        verified = False
    return {
        "sequence": int(entry["sequence"]),
        "reading_id": payload.get("reading_id"),
        "beo_id": payload.get("beo_id"),
        "kind": payload.get("kind"),
        "label": KIND_LABELS.get(str(payload.get("kind")), "Reading"),
        "inputs": payload.get("inputs"),
        "score": payload.get("score"),
        "result": payload.get("result"),
        "availability": payload.get("availability"),
        "basis": payload.get("basis"),
        "calibration": payload.get("calibration"),
        "note": payload.get("note"),
        "recorded_by": payload.get("recorded_by"),
        "occurred_at": entry.get("occurred_at"),
        "akashic_sequence": int(entry["sequence"]),
        "akashic_chain_hash": entry.get("chain_hash"),
        "payload_digest": stored_digest,
        "digest_verified": verified,
        "is_public": bool(entry.get("is_public")),
    }


def record_reading(
    connection,
    beo_id: str,
    kind: str,
    inputs: Mapping[str, Any],
    *,
    actor_id: str | None = None,
    recorded_at: str | None = None,
    note: str = "",
    is_public: bool = True,
    calibration_input: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Append one explicit L6-L9 reading to the Akashic Index."""
    try:
        beo.require_beo_id(beo_id)
    except beo.BeoError as exc:
        raise ReadingError(str(exc)) from exc
    if beo.get_entity(connection, beo_id) is None:
        raise ReadingError("No BEO entity exists for this identifier.")
    if kind not in _COMPUTE:
        raise ReadingError(f"Unknown reading kind. Allowed: {', '.join(READING_KINDS)}.")
    if not isinstance(inputs, Mapping):
        raise ReadingError("inputs must be an object of explicit reading values.")
    if not isinstance(note, str):
        raise ReadingError("note must be text.")
    clean_inputs = dict(inputs)
    try:
        computed = _COMPUTE[kind](clean_inputs)
    except ReadingError:
        raise
    except ValueError as exc:
        raise ReadingError(str(exc)) from exc
    calibration_result = None
    if calibration_input is not None:
        if not isinstance(calibration_input, Mapping):
            raise ReadingError("calibration must be an object with reference_pairs and optional tolerance.")
        try:
            calibration_result = calibration.evaluate_calibration(
                calibration_input.get("reference_pairs"),
                tolerance=calibration_input.get("tolerance", 0.10),
            )
        except ValueError as exc:
            raise ReadingError(str(exc)) from exc
    reading_id = "rdg_" + secrets.token_hex(16)
    occurred_at = recorded_at or utc_now()
    availability = "caller_supplied_unverified"
    if calibration_result is not None:
        availability = (
            "caller_supplied_local_calibration_check_passed"
            if calibration_result["passed"]
            else "caller_supplied_local_calibration_check_failed"
        )
    payload = {
        "reading_id": reading_id,
        "beo_id": beo_id,
        "kind": kind,
        "inputs": clean_inputs,
        "score": computed["score"],
        "result": computed["result"],
        "calibration": calibration_result,
        "availability": availability,
        "basis": "explicit_reading_recorded_by_account",
        "note": note.strip()[:500],
        "recorded_by": actor_id,
        "notice": computed["notice"],
    }
    payload["payload_digest"] = akashic.payload_digest(payload)
    entry = akashic_store.append_entry(
        connection,
        beo_id=beo_id,
        kind=f"reading.{kind}",
        payload=payload,
        information_gain=0.0,
        entropy_cost=0.0,
        actor_id=actor_id,
        is_public=bool(is_public),
        occurred_at=occurred_at,
    )
    record = _serialize(
        {
            **entry,
            "payload_json": akashic.canonical_json_bytes(payload).decode("utf-8"),
            "is_public": bool(is_public),
        }
    )
    record["akashic_chain_hash"] = entry["chain_hash"]
    record["notice"] = (
        payload["notice"]
        + " Stored as an explicit, unverified account reading; it is not a sensor measurement "
        "or a validated assessment."
    )
    return record


def list_readings(
    connection,
    beo_id: str,
    *,
    kind: str | None = None,
    limit: int = 50,
    include_private: bool = False,
) -> list[dict[str, Any]]:
    try:
        beo.require_beo_id(beo_id)
    except beo.BeoError as exc:
        raise ReadingError(str(exc)) from exc
    if kind is not None and kind not in _COMPUTE:
        raise ReadingError(f"Unknown reading kind. Allowed: {', '.join(READING_KINDS)}.")
    limit_value = max(1, min(int(limit), 100))
    clauses = ["beo_id=?", "kind LIKE 'reading.%'"]
    parameters: list[Any] = [beo_id]
    if kind is not None:
        clauses.append("kind=?")
        parameters.append(f"reading.{kind}")
    if not include_private:
        clauses.append("is_public=?")
        parameters.append(True)
    rows = connection.execute(
        "SELECT sequence,beo_id,kind,payload_json,chain_hash,occurred_at,is_public "
        "FROM akashic_entries WHERE " + " AND ".join(clauses) + " ORDER BY sequence DESC LIMIT ?",
        (*parameters, limit_value),
    ).fetchall()
    return [_serialize(dict(row)) for row in rows]


def latest_readings(
    connection,
    beo_id: str,
    *,
    include_private: bool = False,
) -> dict[str, dict[str, Any]]:
    """Return the most recent reading per kind."""
    latest: dict[str, dict[str, Any]] = {}
    for item in list_readings(connection, beo_id, limit=100, include_private=include_private):
        kind = str(item.get("kind"))
        if kind not in latest:
            latest[kind] = item
        if len(latest) == len(READING_KINDS):
            break
    return latest
