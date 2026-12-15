"""Exact minor-unit accounting rules for the proposed 15% Commons split."""

from __future__ import annotations


POLICY_VERSION = "commons-15-v1"
CREATOR_BPS = 8500
COMMONS_BPS = 1500
COMMONS_CATEGORIES_BPS = {
    "creator_funding": 4000,
    "infrastructure": 3000,
    "negative_space": 2000,
    "falsifiability": 1000,
}


def _largest_remainder(total: int, weights: dict[str, int]) -> dict[str, int]:
    base = {key: total * weight // sum(weights.values()) for key, weight in weights.items()}
    residual = total - sum(base.values())
    priority = sorted(weights, key=lambda key: (-(total * weights[key] % sum(weights.values())), key))
    for key in priority[:residual]:
        base[key] += 1
    return base


def planned_distribution(gross_cents: int) -> dict[str, int | str | bool]:
    """Return a preview only; do not call this a settlement or payment."""
    if isinstance(gross_cents, bool) or not isinstance(gross_cents, int) or gross_cents < 0:
        raise ValueError("gross_cents must be a non-negative integer number of minor units")
    commons = gross_cents * COMMONS_BPS // 10_000
    creator = gross_cents - commons
    categories = _largest_remainder(commons, COMMONS_CATEGORIES_BPS)
    if creator + commons != gross_cents or sum(categories.values()) != commons:
        raise ArithmeticError("Commons distribution failed its conservation invariant")
    return {
        "policy_version": POLICY_VERSION,
        "gross_cents": gross_cents,
        "creator_cents": creator,
        "commons_cents": commons,
        **{f"{key}_cents": value for key, value in categories.items()},
        "settled": False,
        "rounding": "floor the Commons basis points to minor units; allocate residual Commons cents by largest remainder",
    }


def ledger_row(funding_intent_id: str, creation_id: str, currency: str, gross_cents: int, created_at: str) -> dict[str, int | str]:
    """Build an immutable ledger row after a payment provider confirms settlement."""
    split = planned_distribution(gross_cents)
    return {
        "id": f"ledger-{funding_intent_id}",
        "funding_intent_id": funding_intent_id,
        "creation_id": creation_id,
        "currency": currency,
        "gross_cents": int(split["gross_cents"]),
        "creator_cents": int(split["creator_cents"]),
        "commons_cents": int(split["commons_cents"]),
        "creator_funding_cents": int(split["creator_funding_cents"]),
        "infrastructure_cents": int(split["infrastructure_cents"]),
        "negative_space_cents": int(split["negative_space_cents"]),
        "falsifiability_cents": int(split["falsifiability_cents"]),
        "policy_version": POLICY_VERSION,
        "created_at": created_at,
    }
