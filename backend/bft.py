"""L4 local diversity-weighted consensus round.

This runs the published weighted formula in one local process over registered
validators and stores a digest record. It has no peer-to-peer transport,
Byzantine liveness mechanism, or safety proof. It is a local coordination
record, not a live BFT network.
"""

from __future__ import annotations

import math
import secrets
from typing import Any, Mapping, Sequence

from . import akashic, akashic_store, protocol, validators

NETWORK_BEO_ID = akashic.beo_id_for("trion_network_consensus_ledger")


class BftError(ValueError):
    """Raised when a consensus round input violates the contract."""


def run_consensus_round(
    connection,
    *,
    checkpoint_root: str,
    observations: Sequence[Mapping[str, Any]],
    reference_value: float,
    delta_base: float = 0.05,
    volatility: float = 0.0,
    actor_id: str | None = None,
) -> dict[str, Any]:
    root = str(checkpoint_root or "").strip().lower()
    if len(root) != 64 or any(character not in "0123456789abcdef" for character in root):
        raise BftError("A 64-character checkpoint root is required.")
    checkpoint = connection.execute(
        "SELECT id,root_hash FROM akashic_checkpoints WHERE root_hash=? LIMIT 1", (root,)
    ).fetchone()
    if checkpoint is None:
        raise BftError("The checkpoint root does not match a recorded checkpoint.")
    if isinstance(observations, (str, bytes)) or not isinstance(observations, Sequence):
        raise BftError("observations must be a list of validator inputs.")
    if not 2 <= len(observations) <= 200:
        raise BftError("Provide between 2 and 200 validator observations.")
    if isinstance(reference_value, bool):
        raise BftError("reference_value must be a finite number.")
    try:
        reference = float(reference_value)
    except (TypeError, ValueError) as exc:
        raise BftError("reference_value must be a finite number.") from exc
    if not math.isfinite(reference):
        raise BftError("reference_value must be a finite number.")
    validator_rows: list[dict[str, Any]] = []
    predictions: list[float] = []
    correlations: list[float] = []
    seen: set[str] = set()
    for item in observations:
        if not isinstance(item, Mapping):
            raise BftError("Each observation must be an object.")
        validator_id = str(item.get("validator_id") or "")
        if validator_id in seen:
            raise BftError("Each validator may appear once per round.")
        seen.add(validator_id)
        validator = validators.get_validator(connection, validator_id)
        if validator is None:
            raise BftError("Unknown validator in round observations.")
        if validator["status"] != "active":
            raise BftError("Only active validators may join a local round.")
        prediction = item.get("prediction")
        correlation = item.get("correlation_to_median", item.get("correlation"))
        if isinstance(prediction, bool) or isinstance(correlation, bool):
            raise BftError("prediction and correlation_to_median must be finite numbers.")
        try:
            prediction_value = float(prediction)
            correlation_value = float(correlation)
        except (TypeError, ValueError) as exc:
            raise BftError("prediction and correlation_to_median must be finite numbers.") from exc
        if not math.isfinite(prediction_value):
            raise BftError("prediction must be finite.")
        if not math.isfinite(correlation_value) or not -1.0 <= correlation_value <= 1.0:
            raise BftError("correlation_to_median must be within [-1, 1].")
        validator_rows.append(validator)
        predictions.append(prediction_value)
        correlations.append(correlation_value)
    total_stake = math.fsum(float(row["stake"]) for row in validator_rows)
    if total_stake > 0:
        stake_shares = [float(row["stake"]) / total_stake for row in validator_rows]
        stake_basis = "local_validator_stake_shares"
    else:
        stake_shares = [1.0 / len(validator_rows)] * len(validator_rows)
        stake_basis = "equal_shares_zero_stake"
    try:
        consensus = protocol.diversity_weighted_bft(
            predictions,
            stake_shares,
            correlations,
            reference,
            float(delta_base),
            float(volatility),
        )
    except ValueError as exc:
        raise BftError(str(exc)) from exc
    finality = validators.checkpoint_finality(connection, root)
    round_id = "rnd_" + secrets.token_hex(12)
    payload = {
        "round_id": round_id,
        "checkpoint_root": root,
        "reference_value": reference,
        "delta_base": float(delta_base),
        "volatility": float(volatility),
        "stake_basis": stake_basis,
        "observations": [
            {
                "validator_id": row["validator_id"],
                "stake_share": round(share, 9),
                "prediction": prediction,
                "correlation_to_median": correlation,
            }
            for row, share, prediction, correlation in zip(
                validator_rows, stake_shares, predictions, correlations
            )
        ],
        "result": consensus,
        "attestation_quorum": {
            "quorum_met": finality["quorum_met"],
            "attestations": finality["attestations"],
            "attested_share": finality["attested_share"],
        },
        "bft_live": False,
        "safety_proof": False,
        "basis": "local_in_process_diversity_weighted_formula_no_network_transport",
    }
    payload["payload_digest"] = akashic.payload_digest(payload)
    entry = akashic_store.append_entry(
        connection,
        beo_id=NETWORK_BEO_ID,
        kind="consensus.round",
        payload=payload,
        information_gain=0.0,
        entropy_cost=0.0,
        actor_id=actor_id,
        is_public=True,
    )
    return {
        **payload,
        "akashic_sequence": int(entry["sequence"]),
        "akashic_chain_hash": entry["chain_hash"],
        "notice": (
            "Local in-process arithmetic round. No distributed network, message transport, "
            "Byzantine fault-tolerance guarantee, or safety proof exists."
        ),
    }
