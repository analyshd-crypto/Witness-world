"""L0.2 local address clustering from caller-supplied evidence.

Addresses are not entities. This module groups caller-supplied address
records when pairwise evidence passes the published L0.2 thresholds. It uses
only the supplied records and returns candidate clusters, never a claim of
common control, real-world identity, or on-chain verification.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any, Mapping, Sequence

from . import protocol

TIMING_THRESHOLD = 0.85
SIMILARITY_THRESHOLD = 0.80
CONFIDENCE_THRESHOLD = 0.75
MAX_RECORDS = 500


class EntityResolutionError(ValueError):
    """Raised when address clustering input violates the contract."""


def _finite_list(value: Any, label: str) -> list[float] | None:
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise EntityResolutionError(f"{label} must be a list of finite numbers.")
    values: list[float] = []
    for item in value:
        if isinstance(item, bool):
            raise EntityResolutionError(f"{label} must be a list of finite numbers.")
        try:
            number = float(item)
        except (TypeError, ValueError) as exc:
            raise EntityResolutionError(f"{label} must be a list of finite numbers.") from exc
        if not math.isfinite(number):
            raise EntityResolutionError(f"{label} must be a list of finite numbers.")
        values.append(number)
    if len(values) < 2 or len(values) > 512:
        raise EntityResolutionError(f"{label} must contain between 2 and 512 numbers.")
    return values


def _clean_records(records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(records, (str, bytes)) or not isinstance(records, Sequence):
        raise EntityResolutionError("addresses must be a list of address records.")
    if not 2 <= len(records) <= MAX_RECORDS:
        raise EntityResolutionError(f"Provide between 2 and {MAX_RECORDS} address records.")
    clean: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in records:
        if not isinstance(item, Mapping):
            raise EntityResolutionError("Each address record must be an object.")
        address = str(item.get("address") or "").strip()
        if not 4 <= len(address) <= 128 or any(ord(character) < 32 for character in address):
            raise EntityResolutionError("Each record needs an address between 4 and 128 characters.")
        key = address.casefold()
        if key in seen:
            raise EntityResolutionError("Each address may appear only once.")
        seen.add(key)
        chain = str(item.get("chain") or "unspecified").strip()[:40] or "unspecified"
        funded_by = item.get("funded_by") or item.get("common_funding_source")
        if funded_by is not None:
            funded_by = str(funded_by).strip()
            if len(funded_by) > 128 or any(ord(character) < 32 for character in funded_by):
                raise EntityResolutionError("funded_by must be a short address string.")
            funded_by = funded_by or None
        raw_controls = item.get("controls") or item.get("contracts") or []
        if isinstance(raw_controls, (str, bytes)) or not isinstance(raw_controls, Sequence):
            raise EntityResolutionError("controls must be a list of contract or multisig identifiers.")
        controls = sorted(
            {
                str(control).strip()[:128]
                for control in raw_controls
                if str(control).strip()
            }
        )
        if len(controls) > 100:
            raise EntityResolutionError("controls may contain at most 100 identifiers.")
        clean.append(
            {
                "address": address,
                "chain": chain,
                "funded_by": funded_by,
                "controls": controls,
                "activity_signature": _finite_list(
                    item.get("activity_signature") or item.get("timing_signature"),
                    "activity_signature",
                ),
                "behavior_vector": _finite_list(item.get("behavior_vector"), "behavior_vector"),
            }
        )
    return clean


def _pearson(a: Sequence[float], b: Sequence[float]) -> float | None:
    if len(a) != len(b) or len(a) < 2:
        return None
    mean_a = math.fsum(a) / len(a)
    mean_b = math.fsum(b) / len(b)
    numerator = math.fsum((x - mean_a) * (y - mean_b) for x, y in zip(a, b))
    denom_a = math.fsum((x - mean_a) ** 2 for x in a)
    denom_b = math.fsum((y - mean_b) ** 2 for y in b)
    denominator = math.sqrt(denom_a * denom_b)
    if denominator <= 0:
        return None
    return max(-1.0, min(1.0, numerator / denominator))


def _pair_evidence(left: Mapping[str, Any], right: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    features: dict[str, Any] = {}
    evidence: list[str] = []
    if left["funded_by"] and right["funded_by"]:
        same_funding = left["funded_by"].casefold() == right["funded_by"].casefold()
        features["common_funding"] = 1.0 if same_funding else 0.0
        evidence.append("common_funding_source" if same_funding else "different_funding_source")
    if left["activity_signature"] and right["activity_signature"]:
        correlation = _pearson(left["activity_signature"], right["activity_signature"])
        if correlation is not None:
            features["timing_correlation"] = max(0.0, correlation)
            evidence.append("synchronized_timing" if correlation > TIMING_THRESHOLD else "timing_below_threshold")
    shared_controls = set(left["controls"]) & set(right["controls"])
    if left["controls"] or right["controls"]:
        features["shared_contract"] = 1.0 if shared_controls else 0.0
        evidence.append("shared_contract" if shared_controls else "no_shared_contract")
    if left["behavior_vector"] and right["behavior_vector"]:
        if len(left["behavior_vector"]) == len(right["behavior_vector"]):
            try:
                similarity = max(0.0, min(1.0, protocol.cosine_similarity(left["behavior_vector"], right["behavior_vector"])))
            except ValueError:
                similarity = None
            if similarity is not None:
                features["behavioral_similarity"] = similarity
                evidence.append(
                    "behavioral_pattern_match" if similarity > SIMILARITY_THRESHOLD else "behavior_below_threshold"
                )
    return features, evidence


def cluster_addresses(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Return local candidate clusters from caller-supplied address evidence."""
    clean = _clean_records(records)
    parent = list(range(len(clean)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    edges: list[dict[str, Any]] = []
    for left_index in range(len(clean)):
        for right_index in range(left_index + 1, len(clean)):
            left, right = clean[left_index], clean[right_index]
            features, evidence = _pair_evidence(left, right)
            if not features:
                continue
            assessment = protocol.entity_resolution_confidence(features)
            if assessment["candidate_only"]:
                union(left_index, right_index)
                edges.append(
                    {
                        "address_a": left["address"],
                        "address_b": right["address"],
                        "confidence": round(float(assessment["confidence"]), 6),
                        "evidence": evidence,
                        "available_evidence": assessment["available_evidence"],
                        "threshold_checks": assessment["threshold_checks"],
                    }
                )
    grouped: dict[int, list[str]] = {}
    for index, item in enumerate(clean):
        grouped.setdefault(find(index), []).append(item["address"])
    edges_by_address: dict[str, list[dict[str, Any]]] = {}
    for edge in edges:
        edges_by_address.setdefault(edge["address_a"], []).append(edge)
        edges_by_address.setdefault(edge["address_b"], []).append(edge)
    clusters: list[dict[str, Any]] = []
    unclustered: list[str] = []
    for members in grouped.values():
        if len(members) < 2:
            unclustered.extend(sorted(members))
            continue
        addresses = sorted(members)
        cluster_edges = [
            edge
            for edge in edges
            if edge["address_a"] in addresses and edge["address_b"] in addresses
        ]
        digest = hashlib.sha3_256("\n".join(addresses).encode("utf-8")).hexdigest()[:24]
        clusters.append(
            {
                "cluster_id": "erc_" + digest,
                "addresses": addresses,
                "size": len(addresses),
                "confidence": round(min(edge["confidence"] for edge in cluster_edges), 6),
                "edges": cluster_edges,
            }
        )
    clusters.sort(key=lambda item: (-item["size"], item["cluster_id"]))
    total_pairs = len(clean) * (len(clean) - 1) // 2
    return {
        "formula": "L0.2",
        "method": "local_pairwise_evidence_clustering",
        "availability": "caller_supplied_address_evidence_no_chain_indexer",
        "candidate_only": True,
        "identity_verified": False,
        "thresholds": {
            "timing_correlation": TIMING_THRESHOLD,
            "behavioral_similarity": SIMILARITY_THRESHOLD,
            "candidate_confidence": CONFIDENCE_THRESHOLD,
        },
        "address_count": len(clean),
        "pair_count": total_pairs,
        "edge_count": len(edges),
        "clusters": clusters,
        "unclustered": sorted(unclustered),
        "notice": (
            "Candidate address clusters from caller-supplied evidence only. No chain indexer ran; "
            "a cluster is not proof of common control, identity, or misconduct."
        ),
    }
