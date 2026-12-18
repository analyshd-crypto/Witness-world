"""L0.6 evolutionary fitness from locally evidenced inputs.

Fitness is PA * ICE * AS * Love. Every input stays unavailable until the
local record has enough evidence. Predictive outcomes are caller-supplied
and unverified; the action ledger supplies information efficiency and love.
"""

from __future__ import annotations

import json
import math
import secrets
from typing import Any, Mapping

from . import akashic, akashic_store, beo, protocol

OUTCOME_KIND = "fitness.outcome"
MIN_OUTCOMES = 5
MIN_OUTCOMES_FOR_ADAPTATION = 6


class FitnessError(ValueError):
    """Raised when fitness input violates the contract."""


def _unit(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise FitnessError(f"{label} must be a finite number in [0, 1].")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise FitnessError(f"{label} must be a finite number in [0, 1].") from exc
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise FitnessError(f"{label} must be a finite number in [0, 1].")
    return number


def record_outcome(
    connection,
    beo_id: str,
    *,
    actor_id: str | None,
    predicted: Any,
    realized: Any,
    note: str = "",
    occurred_at: str | None = None,
) -> dict[str, Any]:
    """Append a caller-supplied prediction outcome for a BEO."""
    try:
        beo.require_beo_id(beo_id)
        entity = beo.get_entity(connection, beo_id)
    except beo.BeoError as exc:
        raise FitnessError(str(exc)) from exc
    if entity is None:
        raise FitnessError("No BEO entity exists for this identifier.")
    prediction = _unit(predicted, "predicted")
    result = _unit(realized, "realized")
    if not isinstance(note, str):
        raise FitnessError("note must be text.")
    outcome_id = "fit_" + secrets.token_hex(12)
    payload = {
        "outcome_id": outcome_id,
        "beo_id": beo_id,
        "predicted": prediction,
        "realized": result,
        "absolute_error": round(abs(prediction - result), 6),
        "note": note.strip()[:500],
        "recorded_by": actor_id,
        "occurred_at": occurred_at,
        "basis": "caller_supplied_prediction_outcome_unverified",
    }
    payload["payload_digest"] = akashic.payload_digest(payload)
    entry = akashic_store.append_entry(
        connection,
        beo_id=beo_id,
        kind=OUTCOME_KIND,
        payload=payload,
        information_gain=0.0,
        entropy_cost=0.0,
        actor_id=actor_id,
        is_public=False,
        occurred_at=occurred_at,
    )
    return {
        **payload,
        "akashic_sequence": int(entry["sequence"]),
        "akashic_chain_hash": entry["chain_hash"],
        "notice": (
            "Caller-supplied outcome record. It is not independently verified and does not "
            "certify the BEO's real-world accuracy."
        ),
    }


def _outcomes(connection, beo_id: str) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT sequence,payload_json,occurred_at FROM akashic_entries "
        "WHERE beo_id=? AND kind=? ORDER BY sequence ASC",
        (beo_id, OUTCOME_KIND),
    ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        predicted, realized = payload.get("predicted"), payload.get("realized")
        if (
            isinstance(predicted, (int, float))
            and isinstance(realized, (int, float))
            and not isinstance(predicted, bool)
            and not isinstance(realized, bool)
            and math.isfinite(float(predicted))
            and math.isfinite(float(realized))
        ):
            result.append(
                {
                    "outcome_id": payload.get("outcome_id"),
                    "predicted": float(predicted),
                    "realized": float(realized),
                    "occurred_at": payload.get("occurred_at") or row["occurred_at"],
                    "akashic_sequence": int(row["sequence"]),
                }
            )
    return result


def evaluate_fitness(connection, beo_id: str) -> dict[str, Any]:
    """Compute L0.6 only from inputs that have local evidence."""
    try:
        beo.require_beo_id(beo_id)
        entity = beo.get_entity(connection, beo_id)
    except beo.BeoError as exc:
        raise FitnessError(str(exc)) from exc
    if entity is None:
        raise FitnessError("No BEO entity exists for this identifier.")
    outcomes = _outcomes(connection, beo_id)
    action_row = connection.execute(
        "SELECT COUNT(*) AS actions, COALESCE(SUM(information_gain),0) AS gain, "
        "COALESCE(SUM(entropy_cost),0) AS cost, COALESCE(AVG(love_score),0) AS love "
        "FROM beo_actions WHERE beo_id=?",
        (beo_id,),
    ).fetchone()
    actions = int(action_row["actions"] or 0)
    gain = float(action_row["gain"] or 0.0)
    cost = float(action_row["cost"] or 0.0)
    ice: float | None = None
    if actions > 0 and gain + cost > 0:
        ice = max(0.0, min(1.0, gain / (gain + cost)))
    love: float | None = None
    if actions > 0:
        love = max(0.0, min(1.0, float(action_row["love"] or 0.0)))
    pa: float | None = None
    adaptation: float | None = None
    errors = [abs(item["predicted"] - item["realized"]) for item in outcomes]
    if len(errors) >= MIN_OUTCOMES:
        pa = max(0.0, min(1.0, 1.0 - (math.fsum(errors) / len(errors))))
    if len(errors) >= MIN_OUTCOMES_FOR_ADAPTATION:
        midpoint = len(errors) // 2
        first = math.fsum(errors[:midpoint]) / midpoint
        second = math.fsum(errors[midpoint:]) / (len(errors) - midpoint)
        adaptation = max(0.0, min(1.0, 0.5 + (first - second) / 2.0))
    inputs = {
        "predictive_accuracy": {
            "value": pa,
            "availability": "computed_from_caller_supplied_outcomes"
            if pa is not None
            else "unavailable_fewer_than_5_outcomes",
            "observations": len(outcomes),
            "method": "1 - mean(|predicted - realized|) on [0,1] outcomes",
        },
        "information_consumption_efficiency": {
            "value": ice,
            "availability": "computed_from_local_action_ledger"
            if ice is not None
            else "unavailable_no_local_actions_or_zero_mass",
            "actions": actions,
            "method": "total information_gain / (total gain + total entropy_cost)",
        },
        "adaptation_speed": {
            "value": adaptation,
            "availability": "computed_from_outcome_error_change"
            if adaptation is not None
            else "unavailable_fewer_than_6_outcomes",
            "observations": len(outcomes),
            "method": "0.5 + (mean_abs_error_first_half - mean_abs_error_second_half) / 2",
        },
        "love": {
            "value": love,
            "availability": "computed_from_local_action_ledger"
            if love is not None
            else "unavailable_no_local_actions",
            "actions": actions,
            "method": "mean action-economy love_score of local actions",
        },
    }
    complete = all(value is not None for value in (pa, ice, adaptation, love))
    fitness = (
        protocol.evolutionary_fitness(pa, ice, adaptation, love)
        if complete and pa is not None and ice is not None and adaptation is not None and love is not None
        else None
    )
    return {
        "formula": "L0.6",
        "beo_id": beo_id,
        "fitness": round(fitness, 6) if fitness is not None else None,
        "inputs": inputs,
        "love_zero_forces_zero": bool(love == 0.0),
        "status": "computed_local_research_candidate"
        if fitness is not None
        else "unavailable_insufficient_validated_inputs",
        "availability": "caller_supplied_outcomes_and_local_action_ledger",
        "outcome_count": len(outcomes),
        "notice": (
            "Local research calculation only. Outcome records are caller-supplied and unverified; "
            "fitness is not an identity, credit, or funding decision."
        ),
    }
