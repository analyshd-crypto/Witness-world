"""Bounded native Rust bridge for the canonical complementary-strand digest."""

from __future__ import annotations

import ctypes
from functools import lru_cache
import math
import sys
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
MAX_PAYLOAD_BYTES = 1_000_000
OUTPUT_BYTES = 96
DIGEST_BYTES = 32


class RustIntegrityUnavailable(RuntimeError):
    pass


def _library_path() -> Path:
    if sys.platform == "win32":
        return ROOT / "runtime" / "trion_core.dll"
    if sys.platform == "darwin":
        return ROOT / "lib" / "libtrion_core.dylib"
    return ROOT / "lib" / "libtrion_core.so"


@lru_cache(maxsize=1)
def _load_library() -> ctypes.CDLL:
    path = _library_path()
    if not path.is_file():
        raise RustIntegrityUnavailable("The native Rust integrity library is not installed; run the project build first.")
    try:
        library = ctypes.CDLL(str(path))
        function = library.trion_complementary_strands
    except (OSError, AttributeError) as exc:
        raise RustIntegrityUnavailable("The native Rust integrity library could not be loaded.") from exc
    function.argtypes = [
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_uint8),
    ]
    function.restype = ctypes.c_int
    for name, argument_types in (
        (
            "trion_shannon_entropy",
            [
                ctypes.POINTER(ctypes.c_double),
                ctypes.c_size_t,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_double),
            ],
        ),
        (
            "trion_physical_richness",
            [
                ctypes.POINTER(ctypes.c_double),
                ctypes.POINTER(ctypes.c_double),
                ctypes.c_size_t,
                ctypes.POINTER(ctypes.c_double),
            ],
        ),
    ):
        optional = getattr(library, name, None)
        if optional is not None:
            optional.argtypes = argument_types
            optional.restype = ctypes.c_int
    return library


def ensure_available() -> None:
    """Fail startup early when the integrity-critical Rust runtime is missing."""
    _load_library()


def complementary_strands(payload: bytes) -> dict[str, str | bool]:
    if not isinstance(payload, bytes):
        raise TypeError("The integrity payload must be encoded bytes.")
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise ValueError("The integrity payload exceeds the 1 MB protocol limit.")

    function = _load_library().trion_complementary_strands
    # Keep a non-null readable pointer for the valid zero-length payload case.
    input_storage = payload if payload else b"\x00"
    input_buffer = (ctypes.c_uint8 * len(input_storage)).from_buffer_copy(input_storage)
    output_buffer = (ctypes.c_uint8 * OUTPUT_BYTES)()
    result = function(input_buffer, len(payload), output_buffer)
    if result != 0:
        raise RuntimeError(f"Rust integrity calculation failed with code {result}.")

    raw = bytes(output_buffer)
    return {
        "sense": raw[:DIGEST_BYTES].hex(),
        "antisense": raw[DIGEST_BYTES:DIGEST_BYTES * 2].hex(),
        "recomputes_from_payload": True,
        "self_authenticating": False,
    }


MAX_FEATURES = 4096


def _optional_function(name: str):
    function = getattr(_load_library(), name, None)
    if function is None:
        raise RustIntegrityUnavailable(
            "The native Rust integrity library does not export the requested L0/L1 operation; rebuild it."
        )
    return function


def shannon_entropy(values: Sequence[float], normalize: bool = True) -> float:
    """L1.1 entropy in the Rust core, matching ``protocol.shannon_entropy``."""
    if isinstance(values, (str, bytes)):
        raise ValueError("entropy values must be a numeric sequence.")
    cleaned = [float(value) for value in values]
    if not cleaned:
        raise ValueError("At least one entropy value is required.")
    if len(cleaned) > MAX_FEATURES:
        raise ValueError(f"At most {MAX_FEATURES} entropy values are supported.")
    for value in cleaned:
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("entropy values must be finite and non-negative.")
    function = _optional_function("trion_shannon_entropy")
    buffer = (ctypes.c_double * len(cleaned))(*cleaned)
    output = ctypes.c_double()
    result = function(buffer, len(cleaned), 1 if normalize else 0, ctypes.byref(output))
    if result != 0:
        raise ValueError("Rust shannon_entropy rejected the input.")
    return float(output.value)


def physical_richness(
    features: Mapping[str, float], weights: Mapping[str, float] | None = None
) -> float:
    """L1.1 physical richness in the Rust core, matching ``protocol.physical_richness``."""
    if not isinstance(features, Mapping) or not features:
        raise ValueError("At least one measured physical feature is required.")
    keys = list(features)
    if len(keys) > MAX_FEATURES:
        raise ValueError(f"At most {MAX_FEATURES} physical features are supported.")
    feature_values: list[float] = []
    for key in keys:
        raw = features[key]
        if isinstance(raw, bool):
            raise ValueError(f"{key} entropy must be normalized to [0, 1].")
        value = float(raw)
        if not math.isfinite(value) or value < 0.0 or value > 1.0:
            raise ValueError(f"{key} entropy must be normalized to [0, 1].")
        feature_values.append(value)
    weight_values: list[float] = []
    for key in keys:
        raw = (weights or {}).get(key, 1.0)
        if isinstance(raw, bool):
            raise ValueError("feature weight must be a finite non-negative number.")
        value = float(raw)
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("feature weight must be a finite non-negative number.")
        weight_values.append(value)
    function = _optional_function("trion_physical_richness")
    feature_buffer = (ctypes.c_double * len(feature_values))(*feature_values)
    weight_buffer = (ctypes.c_double * len(weight_values))(*weight_values)
    output = ctypes.c_double()
    result = function(feature_buffer, weight_buffer, len(feature_values), ctypes.byref(output))
    if result != 0:
        raise ValueError("Rust physical_richness rejected the input.")
    return float(output.value)
