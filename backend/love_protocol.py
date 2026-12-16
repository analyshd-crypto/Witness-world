"""Love Protocol: 15% commons accounting and autonomous funding.

A support investment is recorded in local accounting units (WIT). It follows
the exact 85/15 split used by the existing Commons policy, records an
append-only Love ledger, and (above a small threshold) autonomously allocates
the creator-funding bucket to eligible public BEOs.

No bank transfer, token sale, security, or investment contract is created here.
The endpoint returns accounting records only, with an explicit label.
"""

from __future__ import annotations

import json
import math
import secrets
from datetime import datetime, timezone
from typing import Any, Mapping

from . import action_economy, akashic, akashic_store, commons, protocol

POLICY_VERSION = "love-protocol-15-v1"
CURRENCY = "WIT"
UNITS_LABEL = "local accounting units, not money or a tradable token"
AUTO_FUND_MIN_COMMONS_UNITS = 15
MAX_RECIPIENTS = 5


class LoveError(ValueError):
    """Raised when a Love Protocol request cannot be recorded."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _bounded(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, number)) if math.isfinite(number) else default


def _profile(connection, beo_id: str) -> dict[str, Any]:
    row = connection.execute(
        "SELECT * FROM beo_profiles WHERE beo_id=?", (beo_id,)
    ).fetchone()
    return dict(row) if row else {}


def _source_diversity(connection, beo_id: str) -> tuple[int, int, float]:
    rows = connection.execute(
        "SELECT actor_id,source,features_json,occurred_at FROM beo_actions "
        "WHERE beo_id=? ORDER BY occurred_at ASC LIMIT 1000",
        (beo_id,),
    ).fetchall()
    actors = {str(row["actor_id"]) for row in rows if row["actor_id"]}
    sources = {str(row["source"]) for row in rows if row["source"]}
    evidence = []
    for row in rows[-50:]:
        try:
            features = json.loads(row["features_json"] or "{}")
            evidence.append(_bounded(features.get("evidence_quality"), 0.0))
        except (TypeError, ValueError):
            continue
    return len(actors), len(sources), (sum(evidence) / len(evidence) if evidence else 0.0)


def _moat(
    connection,
    beo_id: str,
    *,
    depth: float,
    coherence: float,
    funded_units: int,
    elapsed_years: float,
) -> dict[str, Any]:
    actors, sources, evidence = _source_diversity(connection, beo_id)
    factors = {
        "depth": min(1.0, _bounded(depth / 25.0)),
        "quality": _bounded(coherence),
        "regulatory": 0.62,
        "cross_chain": min(1.0, sources / 3.0),
        "falsification": min(1.0, evidence),
        "network": min(1.0, (actors + funded_units / 50.0) / 8.0),
    }
    result = protocol.moat_value(factors, max(1.0 / 365.0, elapsed_years))
    result["factors"] = factors
    result["factor_basis"] = {
        "depth": "local_depth_units_normalized_capped_at_25",
        "quality": "local_action_coherence_average",
        "regulatory": "unmeasured_local_assumption_0.62_not_a_spec_measurement",
        "cross_chain": "local_distinct_sources_capped_at_3",
        "falsification": "latest_evidence_quality_average",
        "network": "local_distinct_actors_plus_funded_units_capped_at_8",
    }
    result["notice"] = (
        "Moat growth is a local research calculation with documented local "
        "normalizations; the regulatory factor is an unmeasured local assumption. "
        "It is not a market return, a security, or a promise of future value."
    )
    return result


def _record_moat(connection, beo_id: str, moat: Mapping[str, Any], depth: float, at: str) -> None:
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
            float(depth),
            at,
        ),
    )


def _refresh_profile_moat(connection, beo_id: str, at: str) -> dict[str, Any] | None:
    profile = _profile(connection, beo_id)
    if not profile:
        return None
    first = connection.execute(
        "SELECT occurred_at FROM beo_actions WHERE beo_id=? ORDER BY occurred_at ASC LIMIT 1",
        (beo_id,),
    ).fetchone()
    elapsed = 1.0 / 365.0
    if first and first["occurred_at"]:
        try:
            started = _parse_time(first["occurred_at"])
            if started:
                elapsed = max(1.0 / 365.0, (datetime.now(timezone.utc) - started).total_seconds() / 31557600.0)
        except (TypeError, ValueError):
            pass
    moat = _moat(
        connection,
        beo_id,
        depth=float(profile.get("depth") or 0.0),
        coherence=float(profile.get("coherence") or 0.0),
        funded_units=int(profile.get("funded_units") or 0),
        elapsed_years=elapsed,
    )
    connection.execute(
        "UPDATE beo_profiles SET moat_factor=?,moat_multiplier=?,updated_at=? WHERE beo_id=?",
        (float(moat["moat_factor"]), float(moat["multiplier"]), at, beo_id),
    )
    _record_moat(connection, beo_id, moat, float(profile.get("depth") or 0.0), at)
    return moat


def _split_units(total: int, weights: list[float]) -> list[int]:
    if total <= 0 or not weights:
        return [0 for _ in weights]
    denominator = sum(weights)
    if denominator <= 0:
        weights = [1.0 for _ in weights]
        denominator = float(len(weights))
    raw = [total * weight / denominator for weight in weights]
    amounts = [int(math.floor(value)) for value in raw]
    residual = total - sum(amounts)
    order = sorted(
        range(len(raw)),
        key=lambda index: (-(raw[index] - amounts[index]), index),
    )
    for index in order[:residual]:
        amounts[index] += 1
    return amounts


def _eligible_recipients(connection, source_beo_id: str, limit: int = MAX_RECIPIENTS) -> list[dict[str, Any]]:
    """Return public BEOs that meet the blueprint's funding gate.

    The gate is evaluated by :mod:`backend.action_economy` so the API profile,
    directory and autonomous allocation all use exactly the same local policy.
    """
    rows = connection.execute(
        "SELECT p.beo_id,p.depth,p.coherence,p.love_score,p.negative_space,p.archetype "
        "FROM beo_profiles p JOIN entities e ON e.beo_id=p.beo_id "
        "WHERE e.visibility='public' AND p.beo_id<>? AND p.depth>0 "
        "ORDER BY p.depth*p.coherence*p.love_score DESC LIMIT 200",
        (source_beo_id,),
    ).fetchall()
    eligible: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        candidate = dict(row)
        if candidate["beo_id"] in seen:
            continue
        seen.add(candidate["beo_id"])
        eligibility = action_economy.funding_eligibility(connection, candidate["beo_id"])
        if not eligibility["eligible"]:
            continue
        candidate["eligibility"] = eligibility
        eligible.append(candidate)
        if len(eligible) >= limit:
            break
    return eligible


def _existing_investment(connection, investor_id: str | None, idempotency_key: str | None) -> dict[str, Any] | None:
    if not idempotency_key:
        return None
    row = connection.execute(
        "SELECT * FROM beo_investments WHERE investor_id=? AND idempotency_key=?",
        (investor_id, idempotency_key),
    ).fetchone()
    if not row:
        return None
    investment = dict(row)
    investment["allocations"] = [
        dict(item)
        for item in connection.execute(
            "SELECT * FROM love_allocations WHERE investment_id=? ORDER BY amount_units DESC",
            (investment["id"],),
        ).fetchall()
    ]
    return investment


def record_investment(
    connection,
    *,
    beo_id: str,
    investor_id: str | None,
    amount_units: int,
    currency: str = CURRENCY,
    idempotency_key: str | None = None,
    creation_id: str | None = None,
) -> dict[str, Any]:
    if isinstance(amount_units, bool) or not isinstance(amount_units, int) or not 1 <= amount_units <= 10_000_000:
        raise LoveError("amount_units must be an integer between 1 and 10,000,000.")
    if currency.upper() != CURRENCY:
        raise LoveError(f"Only {CURRENCY} local accounting units are accepted in this build.")
    entity = connection.execute(
        "SELECT beo_id,visibility FROM entities WHERE beo_id=? LIMIT 1", (beo_id,)
    ).fetchone()
    ledger_count = connection.execute(
        "SELECT COUNT(*) AS count FROM akashic_entries WHERE beo_id=?", (beo_id,)
    ).fetchone()["count"]
    if entity is None and not ledger_count:
        raise LoveError("No BEO entity exists for this identifier.")
    existing = _existing_investment(connection, investor_id, idempotency_key)
    if existing:
        return {
            **existing,
            "idempotent_replay": True,
            "currency_label": UNITS_LABEL,
        }
    split = commons.planned_distribution(amount_units)
    at = utc_now()
    investment_id = "inv_" + secrets.token_hex(16)
    connection.execute(
        "INSERT INTO beo_investments(id,beo_id,investor_id,creation_id,amount_units,currency,"
        "status,creator_units,commons_units,creator_funding_units,infrastructure_units,"
        "negative_space_units,falsifiability_units,policy_version,idempotency_key,created_at) "
        "VALUES(?,?,?,?,?,?,'recorded_local_accounting',?,?,?,?,?,?,?,?,?)",
        (
            investment_id,
            beo_id,
            investor_id,
            creation_id,
            amount_units,
            CURRENCY,
            int(split["creator_cents"]),
            int(split["commons_cents"]),
            int(split["creator_funding_cents"]),
            int(split["infrastructure_cents"]),
            int(split["negative_space_cents"]),
            int(split["falsifiability_cents"]),
            POLICY_VERSION,
            idempotency_key,
            at,
        ),
    )
    for category, amount, destination in (
        ("creator_share", int(split["creator_cents"]), beo_id),
        ("creator_funding", int(split["creator_funding_cents"]), None),
        ("infrastructure", int(split["infrastructure_cents"]), None),
        ("negative_space", int(split["negative_space_cents"]), None),
        ("falsifiability", int(split["falsifiability_cents"]), None),
    ):
        connection.execute(
            "INSERT INTO love_ledger(id,investment_id,beo_id,destination_beo_id,category,"
            "amount_units,currency,policy_version,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "love_" + secrets.token_hex(16),
                investment_id,
                beo_id,
                destination,
                category,
                amount,
                CURRENCY,
                POLICY_VERSION,
                at,
            ),
        )
    profile = _profile(connection, beo_id)
    moat_before = float(profile.get("moat_factor") or 0.0)
    head_row = connection.execute(
        "SELECT chain_hash FROM akashic_entries ORDER BY sequence DESC LIMIT 1"
    ).fetchone()
    bh_event = {
        "entity_id": beo_id,
        "event_type": "INVEST",
        "magnitude_normalized": protocol.normalized_magnitude(float(amount_units), 1_000_000.0),
        "context": {
            "investment_id": investment_id,
            "creation_id": creation_id,
            "amount_units": amount_units,
            "origin": "APP",
        },
        "timestamp": at,
        "chain_id": "witness-world-v1",
        "block_hash": head_row["chain_hash"] if head_row else "GENESIS",
    }
    investment_bh = protocol.behavioral_hash(bh_event)
    entry = akashic_store.append_entry(
        connection,
        beo_id=beo_id,
        kind="investment.recorded",
        payload={
            "investment_id": investment_id,
            "amount_units": amount_units,
            "currency": CURRENCY,
            "split": {
                "creator_units": int(split["creator_cents"]),
                "commons_units": int(split["commons_cents"]),
                "creator_funding_units": int(split["creator_funding_cents"]),
                "infrastructure_units": int(split["infrastructure_cents"]),
                "negative_space_units": int(split["negative_space_cents"]),
                "falsifiability_units": int(split["falsifiability_cents"]),
            },
            "policy_version": POLICY_VERSION,
            "behavioral_hash": investment_bh,
            "behavioral_hash_event": bh_event,
        },
        information_gain=0.25,
        entropy_cost=0.02,
        actor_id=investor_id,
        is_public=False,
        occurred_at=at,
    )
    allocations: list[dict[str, Any]] = []
    funding_units = int(split["creator_funding_cents"])
    # Pool carry-over: sub-threshold creator-funding slices from earlier
    # investments stay pooled until the accumulated bucket reaches the
    # minimum, instead of being silently dropped ("even a penny" counts).
    funding_total = int(
        connection.execute(
            "SELECT COALESCE(SUM(creator_funding_units),0) AS total FROM beo_investments"
        ).fetchone()["total"]
        or 0
    )
    allocated_total = int(
        connection.execute(
            "SELECT COALESCE(SUM(amount_units),0) AS total FROM love_allocations"
        ).fetchone()["total"]
        or 0
    )
    pool_units = max(0, funding_total - allocated_total)
    if pool_units >= AUTO_FUND_MIN_COMMONS_UNITS:
        recipients = _eligible_recipients(connection, beo_id)
        if recipients:
            # Action economy math: F = 0 if Love = 0. Eligible recipients
            # already pass Love > 0.50, and the allocation weight scales with
            # Love magnitude as well as depth and coherence.
            weights = [
                max(
                    1e-9,
                    float(item["depth"] or 0.0)
                    * float(item["coherence"] or 0.0)
                    * float(item["love_score"] or 0.0),
                )
                for item in recipients
            ]
            amounts = _split_units(pool_units, weights)
            for recipient, amount, weight in zip(recipients, amounts, weights):
                if amount <= 0:
                    continue
                allocation_id = "alloc_" + secrets.token_hex(16)
                connection.execute(
                    "INSERT INTO love_allocations(id,investment_id,destination_beo_id,"
                    "amount_units,weight,created_at) VALUES(?,?,?,?,?,?)",
                    (
                        allocation_id,
                        investment_id,
                        recipient["beo_id"],
                        int(amount),
                        float(weight),
                        at,
                    ),
                )
                connection.execute(
                    "INSERT INTO love_ledger(id,investment_id,beo_id,destination_beo_id,"
                    "category,amount_units,currency,policy_version,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        "love_" + secrets.token_hex(16),
                        investment_id,
                        beo_id,
                        recipient["beo_id"],
                        "auto_funding",
                        int(amount),
                        CURRENCY,
                        POLICY_VERSION,
                        at,
                    ),
                )
                connection.execute(
                    "UPDATE beo_profiles SET funded_units=COALESCE(funded_units,0)+?,"
                    "updated_at=? WHERE beo_id=?",
                    (int(amount), at, recipient["beo_id"]),
                )
                allocations.append(
                    {
                        "destination_beo_id": recipient["beo_id"],
                        "amount_units": int(amount),
                        "weight": float(weight),
                        "recipient_depth": float(recipient["depth"] or 0.0),
                        "recipient_coherence": float(recipient["coherence"] or 0.0),
                        "recipient_love_score": float(recipient["love_score"] or 0.0),
                    }
                )
        akashic_store.append_entry(
            connection,
            beo_id=beo_id,
            kind="love.auto_funding",
            payload={
                "investment_id": investment_id,
                "funding_units": funding_units,
                "pool_units": pool_units,
                "recipients": allocations,
                "policy_version": POLICY_VERSION,
            },
            information_gain=0.1 if allocations else 0.0,
            entropy_cost=0.0,
            actor_id=investor_id,
            is_public=True,
            occurred_at=at,
        )
    moat_after = _refresh_profile_moat(connection, beo_id, at)
    for allocation in allocations:
        _refresh_profile_moat(connection, allocation["destination_beo_id"], at)
    return {
        "id": investment_id,
        "beo_id": beo_id,
        "investor_id": investor_id,
        "creation_id": creation_id,
        "amount_units": amount_units,
        "currency": CURRENCY,
        "currency_label": UNITS_LABEL,
        "status": "recorded_local_accounting",
        "split": {
            "creator_units": int(split["creator_cents"]),
            "commons_units": int(split["commons_cents"]),
            "creator_funding_units": int(split["creator_funding_cents"]),
            "infrastructure_units": int(split["infrastructure_cents"]),
            "negative_space_units": int(split["negative_space_cents"]),
            "falsifiability_units": int(split["falsifiability_cents"]),
            "creator_bps": commons.CREATOR_BPS,
            "commons_bps": commons.COMMONS_BPS,
            "policy_version": POLICY_VERSION,
        },
        "allocations": allocations,
        "pool_units": pool_units,
        "behavioral_hash": investment_bh,
        "akashic_sequence": entry["sequence"],
        "moat_before": moat_before,
        "moat_after": float(moat_after["moat_factor"]) if moat_after else moat_before,
        "moat_multiplier": float(moat_after["multiplier"]) if moat_after else 1.0,
        "created_at": at,
        "settlement": False,
        "idempotent_replay": False,
        "notice": (
            "These are local accounting units. No payment, bank transfer, token, "
            "security, or investment contract has been created."
        ),
    }


def summary(connection) -> dict[str, Any]:
    totals = connection.execute(
        "SELECT COUNT(*) AS investments, COALESCE(SUM(amount_units),0) AS gross, "
        "COALESCE(SUM(creator_units),0) AS creator, COALESCE(SUM(commons_units),0) AS commons, "
        "COALESCE(SUM(creator_funding_units),0) AS creator_funding, "
        "COALESCE(SUM(infrastructure_units),0) AS infrastructure, "
        "COALESCE(SUM(negative_space_units),0) AS negative_space, "
        "COALESCE(SUM(falsifiability_units),0) AS falsifiability "
        "FROM beo_investments"
    ).fetchone()
    allocation_totals = connection.execute(
        "SELECT COALESCE(SUM(amount_units),0) AS auto_funding, COUNT(*) AS allocations "
        "FROM love_allocations"
    ).fetchone()
    recent = connection.execute(
        "SELECT l.*, (SELECT display_name FROM entities e WHERE e.beo_id=l.destination_beo_id "
        "ORDER BY is_profile DESC, created_at ASC LIMIT 1) AS destination_name "
        "FROM love_ledger l ORDER BY l.created_at DESC LIMIT 20"
    ).fetchall()
    return {
        "policy_version": POLICY_VERSION,
        "currency": CURRENCY,
        "currency_label": UNITS_LABEL,
        "policy": {
            "creator_bps": commons.CREATOR_BPS,
            "commons_bps": commons.COMMONS_BPS,
            "categories": commons.COMMONS_CATEGORIES_BPS,
            "auto_funding_min_commons_units": AUTO_FUND_MIN_COMMONS_UNITS,
            "max_recipients": MAX_RECIPIENTS,
            "recipient_gate": {
                "policy_version": action_economy.FUNDING_POLICY_VERSION,
                "depth_threshold": action_economy.FUNDING_DEPTH_THRESHOLD,
                "coherence_threshold": action_economy.FUNDING_COHERENCE_THRESHOLD,
                "negative_space_limit": action_economy.FUNDING_NEGATIVE_SPACE_LIMIT,
                "love_threshold": action_economy.FUNDING_LOVE_THRESHOLD,
                "archetypes": list(action_economy.ELIGIBLE_LOCAL_ARCHETYPES),
                "source_archetype_aliases": dict(action_economy.SOURCE_ARCHETYPE_ALIASES),
            },
        },
        "totals": {
            "investments": int(totals["investments"] or 0),
            "gross_units": int(totals["gross"] or 0),
            "creator_units": int(totals["creator"] or 0),
            "commons_units": int(totals["commons"] or 0),
            "creator_funding_units": int(totals["creator_funding"] or 0),
            "infrastructure_units": int(totals["infrastructure"] or 0),
            "negative_space_units": int(totals["negative_space"] or 0),
            "falsifiability_units": int(totals["falsifiability"] or 0),
            "auto_funded_units": int(allocation_totals["auto_funding"] or 0),
            "allocations": int(allocation_totals["allocations"] or 0),
        },
        "recent_ledger": [dict(row) for row in recent],
        "notice": (
            "Commons buckets are accounting categories. They do not trigger separate "
            "bank transfers, and no return is promised."
        ),
    }


def investments_for(connection, beo_id: str, limit: int = 50) -> list[dict[str, Any]]:
    action_economy.canonical_beo_id(beo_id)
    limit = max(1, min(int(limit), 100))
    rows = connection.execute(
        "SELECT * FROM beo_investments WHERE beo_id=? ORDER BY created_at DESC LIMIT ?",
        (beo_id, limit),
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["currency_label"] = UNITS_LABEL
        item["allocations"] = [
            dict(allocation)
            for allocation in connection.execute(
                "SELECT * FROM love_allocations WHERE investment_id=? ORDER BY amount_units DESC",
                (item["id"],),
            ).fetchall()
        ]
        result.append(item)
    return result
