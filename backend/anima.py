"""L3 ANIMA local analysis from caller-supplied documents.

There is no outbound crawler, trained model, or validated 90-day outcome
history in this build. The module ingests caller-supplied text, stores only a
digest and deterministic token statistics, and uses local source-credibility
events for the L3 formulas. Every output stays labelled as a heuristic proxy
and never returns a point prediction.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from . import akashic, akashic_store, beo, protocol

DOCUMENT_KIND = "anima.document"
SOURCE_EVENT_KIND = "anima.source_event"
DEFAULT_CREDIBILITY = 0.5
BETA_UPDATE = 0.10
EVENT_DELTAS = {
    "verified": 1.0,
    "falsified": -2.0,
    "manipulation_detected": -3.0,
    "conflict_of_interest": -5.0,
}
CERTAINTY_MARKERS = (
    "always", "never", "proven", "guarantee", "guaranteed", "certain", "certainly",
    "undeniably", "must", "100%",
)
HEDGE_MARKERS = (
    "may", "might", "could", "possibly", "likely", "unlikely", "approximately",
    "reportedly", "suggests", "appears", "alleged",
)
TOKEN_RE = re.compile(r"[0-9A-Za-z\u00c0-\u024f\u0400-\u04ff\u0600-\u06ff]+", re.UNICODE)
SENTENCE_RE = re.compile(r"[.!?\u3002\uff01\uff1f]+")


class AnimaError(ValueError):
    """Raised when ANIMA input violates the contract."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _tokens(text: str) -> list[str]:
    return [token.casefold() for token in TOKEN_RE.findall(text)]


def _profile(title: str, text: str) -> dict[str, Any]:
    tokens = _tokens(text)
    unique = set(tokens)
    sentences = [part.strip() for part in SENTENCE_RE.split(text) if part.strip()]
    lowered = text.casefold()
    certainty = sum(lowered.count(marker) for marker in CERTAINTY_MARKERS)
    hedges = sum(lowered.count(marker) for marker in HEDGE_MARKERS)
    numbers = re.findall(r"\d+(?:\.\d+)?%?", text)
    return {
        "title_digest": hashlib.sha3_256(title.encode("utf-8")).hexdigest() if title else None,
        "character_count": len(text),
        "token_count": len(tokens),
        "unique_token_ratio": round(len(unique) / len(tokens), 6) if tokens else 0.0,
        "sentence_count": len(sentences),
        "certainty_marker_count": certainty,
        "hedge_marker_count": hedges,
        "numeric_mention_count": len(numbers),
        "token_set_digest": hashlib.sha3_256(" ".join(sorted(unique)).encode("utf-8")).hexdigest(),
        "nlp_method": "deterministic_lexicon_and_token_analysis_not_trained_model",
    }


def ingest_documents(
    connection,
    beo_id: str,
    documents: Sequence[Mapping[str, Any]],
    *,
    actor_id: str | None = None,
) -> list[dict[str, Any]]:
    """Store caller-supplied documents as digests and token statistics."""
    try:
        beo.require_beo_id(beo_id)
        entity = beo.get_entity(connection, beo_id)
    except beo.BeoError as exc:
        raise AnimaError(str(exc)) from exc
    if entity is None:
        raise AnimaError("No BEO entity exists for this identifier.")
    if isinstance(documents, (str, bytes)) or not isinstance(documents, Sequence):
        raise AnimaError("documents must be a list of caller-supplied text records.")
    if not 1 <= len(documents) <= 20:
        raise AnimaError("Provide between 1 and 20 documents per request.")
    records: list[dict[str, Any]] = []
    for item in documents:
        if not isinstance(item, Mapping):
            raise AnimaError("Each document must be an object.")
        source = str(item.get("source") or "").strip()[:120]
        if not source:
            raise AnimaError("Each document needs a source label.")
        text = item.get("text")
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 20000:
            raise AnimaError("Each document needs text between 1 and 20000 characters.")
        title = str(item.get("title") or "").strip()[:160]
        language = str(item.get("language") or "unknown").strip()[:16] or "unknown"
        url = item.get("url")
        if url is not None:
            url = str(url).strip()[:500]
            if url and not url.startswith(("https://", "http://")):
                raise AnimaError("url must start with http:// or https:// when supplied.")
        profile = _profile(title, text)
        document_id = "doc_" + secrets.token_hex(12)
        payload = {
            "document_id": document_id,
            "beo_id": beo_id,
            "source": source,
            "title": title,
            "language": language,
            "url": url or None,
            "text_digest": hashlib.sha3_256(text.encode("utf-8")).hexdigest(),
            "profile": profile,
            "recorded_by": actor_id,
            "crawler": "caller_supplied_documents_no_network_fetch",
            "availability": "caller_supplied_unverified_text",
        }
        payload["payload_digest"] = akashic.payload_digest(payload)
        occurred_at = utc_now()
        entry = akashic_store.append_entry(
            connection,
            beo_id=beo_id,
            kind=DOCUMENT_KIND,
            payload=payload,
            information_gain=0.0,
            entropy_cost=0.0,
            actor_id=actor_id,
            is_public=True,
            occurred_at=occurred_at,
        )
        records.append(
            {
                **payload,
                "akashic_sequence": int(entry["sequence"]),
                "akashic_chain_hash": entry["chain_hash"],
                "occurred_at": occurred_at,
            }
        )
    return records


def record_source_event(
    connection,
    beo_id: str,
    *,
    source: str,
    event: str,
    actor_id: str | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Append a verification event used by L3.4 source credibility."""
    try:
        beo.require_beo_id(beo_id)
        entity = beo.get_entity(connection, beo_id)
    except beo.BeoError as exc:
        raise AnimaError(str(exc)) from exc
    if entity is None:
        raise AnimaError("No BEO entity exists for this identifier.")
    label = str(source or "").strip()[:120]
    if not label:
        raise AnimaError("source is required.")
    if event not in EVENT_DELTAS:
        raise AnimaError(f"Unknown source event. Allowed: {', '.join(EVENT_DELTAS)}.")
    if not isinstance(note, str):
        raise AnimaError("note must be text.")
    payload = {
        "event_id": "sev_" + secrets.token_hex(12),
        "beo_id": beo_id,
        "source": label,
        "event": event,
        "delta": EVENT_DELTAS[event],
        "note": note.strip()[:500],
        "recorded_by": actor_id,
        "basis": "caller_supplied_source_verification_event_unverified",
    }
    payload["payload_digest"] = akashic.payload_digest(payload)
    occurred_at = utc_now()
    entry = akashic_store.append_entry(
        connection,
        beo_id=beo_id,
        kind=SOURCE_EVENT_KIND,
        payload=payload,
        information_gain=0.0,
        entropy_cost=0.0,
        actor_id=actor_id,
        is_public=True,
        occurred_at=occurred_at,
    )
    return {
        **payload,
        "akashic_sequence": int(entry["sequence"]),
        "akashic_chain_hash": entry["chain_hash"],
        "occurred_at": occurred_at,
    }


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _source_credibility(connection, beo_id: str) -> tuple[dict[str, float], list[dict[str, Any]]]:
    rows = connection.execute(
        "SELECT kind,payload_json,occurred_at FROM akashic_entries "
        "WHERE beo_id=? AND kind IN (?,?) ORDER BY sequence ASC",
        (beo_id, DOCUMENT_KIND, SOURCE_EVENT_KIND),
    ).fetchall()
    state: dict[str, dict[str, Any]] = {}
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        source = str(payload.get("source") or "")
        if not source:
            continue
        at = _parse_time(payload.get("occurred_at") or row["occurred_at"]) or _parse_time(row["occurred_at"])
        if at is None:
            continue
        item = state.setdefault(source, {"credibility": DEFAULT_CREDIBILITY, "last_at": at, "events": []})
        if row["kind"] == SOURCE_EVENT_KIND:
            delta = payload.get("delta")
            if isinstance(delta, (int, float)) and not isinstance(delta, bool) and math.isfinite(float(delta)):
                elapsed_days = max(0.0, (at - item["last_at"]).total_seconds() / 86400.0)
                item["credibility"] = protocol.source_credibility_update(
                    item["credibility"], elapsed_days, [float(delta)], BETA_UPDATE
                )
                item["last_at"] = at
                item["events"].append({"event": payload.get("event"), "delta": float(delta), "occurred_at": row["occurred_at"]})
        else:
            elapsed_days = max(0.0, (at - item["last_at"]).total_seconds() / 86400.0)
            item["credibility"] = protocol.source_credibility_update(
                item["credibility"], elapsed_days, [], BETA_UPDATE
            )
            item["last_at"] = at
    now = datetime.now(timezone.utc)
    result: dict[str, float] = {}
    details: list[dict[str, Any]] = []
    for source, item in state.items():
        elapsed_days = max(0.0, (now - item["last_at"]).total_seconds() / 86400.0)
        credibility = protocol.source_credibility_update(item["credibility"], elapsed_days, [], BETA_UPDATE)
        result[source] = credibility
        details.append(
            {
                "source": source,
                "credibility": round(credibility, 6),
                "flagged_for_review": credibility < 0.30,
                "excluded_from_agreement": credibility < 0.10,
                "event_count": len(item["events"]),
                "last_event_at": item["last_at"].isoformat(timespec="microseconds"),
                "credibility_basis": "caller_supplied_source_events_with_daily_decay_unverified",
            }
        )
    details.sort(key=lambda entry: entry["source"])
    return result, details


def evaluate_anima(
    connection,
    beo_id: str,
    *,
    probabilities: Mapping[str, float] | None = None,
    outcome_values: Mapping[str, float] | None = None,
    calibration: float | None = None,
) -> dict[str, Any]:
    """Compute labelled L3 proxies from local documents and source events."""
    try:
        beo.require_beo_id(beo_id)
        entity = beo.get_entity(connection, beo_id)
    except beo.BeoError as exc:
        raise AnimaError(str(exc)) from exc
    if entity is None:
        raise AnimaError("No BEO entity exists for this identifier.")
    rows = connection.execute(
        "SELECT sequence,payload_json,occurred_at FROM akashic_entries "
        "WHERE beo_id=? AND kind=? ORDER BY sequence ASC LIMIT 100",
        (beo_id, DOCUMENT_KIND),
    ).fetchall()
    entries: list[tuple[dict[str, Any], str]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(payload, dict):
            payload["akashic_sequence"] = int(row["sequence"])
            profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
            entries.append((payload, str(profile.get("token_set_digest") or "")))
    documents = [payload for payload, _ in entries]
    credibilities, source_details = _source_credibility(connection, beo_id)
    # Raw text is not stored; agreement uses stored token-set digests, which
    # gives exact token-set duplicate evidence only, not semantic overlap.
    pattern_ratio = None
    pattern_status = "unavailable_no_pattern_history"
    pcr_values: list[float] = []
    if len(entries) >= 2:
        duplicate_pairs = 0
        pairs = 0
        for left in range(len(entries)):
            for right in range(left + 1, len(entries)):
                if documents[left].get("source") == documents[right].get("source"):
                    continue
                pairs += 1
                if entries[left][1] and entries[left][1] == entries[right][1]:
                    duplicate_pairs += 1
        if pairs:
            pcr_values.append(duplicate_pairs / pairs)
    if pcr_values:
        pattern_ratio = protocol.pattern_coherence_ratio(pcr_values, 0.5)
        pattern_status = "heuristic_exact_token_set_duplicate_ratio_not_trained_pattern_model"
    cross_source = None
    cross_source_status = "unavailable_fewer_than_two_sources"
    if len(source_details) >= 2:
        weighted = 0.0
        weight_total = 0.0
        for left in range(len(entries)):
            for right in range(left + 1, len(entries)):
                if documents[left].get("source") == documents[right].get("source"):
                    continue
                left_cred = credibilities.get(str(documents[left].get("source")), 0.0)
                right_cred = credibilities.get(str(documents[right].get("source")), 0.0)
                if left_cred < 0.10 or right_cred < 0.10:
                    continue
                pair_weight = math.sqrt(left_cred * right_cred)
                weight_total += pair_weight
                if entries[left][1] and entries[left][1] == entries[right][1]:
                    weighted += pair_weight
        if weight_total > 0:
            cross_source = weighted / weight_total
            cross_source_status = "heuristic_exact_token_set_match_weighted_by_local_credibility"
    historical_accuracy = None
    anima_result = None
    if pattern_ratio is not None and cross_source is not None:
        # Without a 90-day realized accuracy record, HA stays unavailable and
        # ANIMA stays disabled rather than inventing a multiplier.
        anima_result = {
            "score": None,
            "pattern_coherence_ratio": pattern_ratio,
            "cross_source_agreement": cross_source,
            "historical_accuracy": None,
            "status": "unavailable_no_90_day_validated_accuracy",
            "disabled": True,
            "flagged": True,
            "probability_distribution_only": True,
        }
    distribution = None
    if probabilities is not None:
        try:
            distribution = protocol.anima_probability_distribution(
                probabilities,
                outcome_values=outcome_values,
                calibration=calibration,
            )
        except ValueError as exc:
            raise AnimaError(str(exc)) from exc
    return {
        "formula": "L3",
        "beo_id": beo_id,
        "document_count": len(documents),
        "sources": source_details,
        "pattern_coherence_ratio": pattern_ratio,
        "pattern_coherence_status": pattern_status,
        "cross_source_agreement": cross_source,
        "cross_source_agreement_status": cross_source_status,
        "historical_accuracy": historical_accuracy,
        "anima": anima_result,
        "probability_distribution": distribution,
        "crawler": "caller_supplied_documents_no_network_fetch",
        "nlp_method": "deterministic_lexicon_and_token_set_analysis_not_trained_model",
        "trained_model": "unavailable_no_trained_model_or_labeled_corpus",
        "availability": "local_heuristic_proxy_on_caller_supplied_text",
        "notice": (
            "Local heuristic analysis only. No web crawler, trained NLP model, or validated "
            "90-day accuracy record is active, so ANIMA score stays unavailable."
        ),
    }
