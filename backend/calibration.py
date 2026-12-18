"""Local calibration checks and data-source availability for L6-L9 readings.

No external ecological, liquidity, energy, sovereign, or species data source
is connected. Callers may supply reference pairs; the module computes bias
and error against those pairs and labels the result as a local check only.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

SOURCE_CATALOG = (
    {
        "kind": "biological_capital",
        "suggested_calibration_sources": ["IUCN Red List", "peer-reviewed ecosystem surveys"],
        "status": "not_configured",
        "availability": "unavailable_no_external_credentials_license_or_sensor",
    },
    {
        "kind": "liquidity",
        "suggested_calibration_sources": ["order-book depth feeds", "liquidity-provider indices"],
        "status": "not_configured",
        "availability": "unavailable_no_external_credentials_or_market_feed",
    },
    {
        "kind": "energy",
        "suggested_calibration_sources": ["grid telemetry", "energy-participation registries"],
        "status": "not_configured",
        "availability": "unavailable_no_external_credentials_or_meter_feed",
    },
    {
        "kind": "sovereign",
        "suggested_calibration_sources": ["IMF/World Bank composites", "national statistical offices"],
        "status": "not_configured",
        "availability": "unavailable_no_external_credentials_or_licensed_dataset",
    },
    {
        "kind": "species",
        "suggested_calibration_sources": ["habitat surveys", "species monitoring networks"],
        "status": "not_configured",
        "availability": "unavailable_no_external_credentials_or_field_survey",
    },
    {
        "kind": "rhythm",
        "suggested_calibration_sources": ["GPS", "NTP", "biological rhythm sensors"],
        "status": "not_configured",
        "availability": "unavailable_no_sensor_or_time_source",
    },
    {
        "kind": "local_reference_calibration",
        "suggested_calibration_sources": ["caller_supplied_reference_pairs"],
        "status": "available_local_only",
        "availability": "caller_supplied_reference_pairs_local_check_unverified_source",
    },
)


class CalibrationError(ValueError):
    """Raised when calibration input violates the contract."""


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise CalibrationError(f"{label} must be a finite number.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise CalibrationError(f"{label} must be a finite number.") from exc
    if not math.isfinite(number):
        raise CalibrationError(f"{label} must be a finite number.")
    return number


def evaluate_calibration(reference_pairs: Any, *, tolerance: float = 0.10) -> dict[str, Any]:
    """Compare caller measurements with caller reference values."""
    if isinstance(reference_pairs, (str, bytes)) or not isinstance(reference_pairs, Sequence):
        raise CalibrationError("calibration.reference_pairs must be a list of {measured, reference} pairs.")
    if not 3 <= len(reference_pairs) <= 500:
        raise CalibrationError("calibration.reference_pairs needs between 3 and 500 pairs.")
    tolerance_value = _finite(tolerance, "tolerance")
    if not 0.0 <= tolerance_value <= 10.0:
        raise CalibrationError("tolerance must be within [0, 10].")
    measured: list[float] = []
    reference: list[float] = []
    for pair in reference_pairs:
        if not isinstance(pair, Mapping):
            raise CalibrationError("Each calibration pair must be an object.")
        measured.append(_finite(pair.get("measured"), "measured"))
        reference.append(_finite(pair.get("reference"), "reference"))
    errors = [left - right for left, right in zip(measured, reference)]
    bias = math.fsum(errors) / len(errors)
    mae = math.fsum(abs(error) for error in errors) / len(errors)
    rmse = math.sqrt(math.fsum(error * error for error in errors) / len(errors))
    max_abs_error = max(abs(error) for error in errors)
    passed = abs(bias) <= tolerance_value and rmse <= tolerance_value
    return {
        "status": "local_calibration_check_passed" if passed else "local_calibration_check_failed",
        "passed": passed,
        "sample_count": len(errors),
        "bias": round(bias, 8),
        "mae": round(mae, 8),
        "rmse": round(rmse, 8),
        "max_abs_error": round(max_abs_error, 8),
        "tolerance": tolerance_value,
        "calibration_basis": "caller_supplied_reference_pairs",
        "external_source_verified": False,
        "note": (
            "A local arithmetic check against caller-supplied reference pairs. It does not "
            "certify the source, method, or measurement as calibrated."
        ),
    }


def source_catalog() -> dict[str, Any]:
    return {
        "sources": [dict(item) for item in SOURCE_CATALOG],
        "external_sources_connected": False,
        "notice": (
            "No external ecological, liquidity, energy, sovereign, species, or timing source "
            "is configured. Only caller-supplied readings and local reference checks are available."
        ),
    }
