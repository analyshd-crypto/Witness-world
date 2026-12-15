"""Bounded native Rust bridge for the canonical complementary-strand digest."""

from __future__ import annotations

import ctypes
from functools import lru_cache
import sys
from pathlib import Path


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
