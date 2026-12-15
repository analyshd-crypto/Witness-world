"""Native C++ signal-processing bridge for explicitly supplied research frames."""

from __future__ import annotations

import ctypes
from functools import lru_cache
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SignalProcessingUnavailable(RuntimeError):
    pass


class _SpectralProfile(ctypes.Structure):
    _fields_ = [
        ("sample_count", ctypes.c_size_t),
        ("sample_rate_hz", ctypes.c_double),
        ("rms_amplitude", ctypes.c_double),
        ("dominant_frequency_hz", ctypes.c_double),
        ("normalized_spectral_entropy", ctypes.c_double),
        ("positive_frequency_power", ctypes.c_double),
        ("sensor_calibration_verified", ctypes.c_int),
    ]


def _library_path() -> Path:
    if sys.platform == "win32":
        return ROOT / "runtime" / "trion_signal_processing.dll"
    if sys.platform == "darwin":
        return ROOT / "lib" / "libtrion_signal_processing.dylib"
    return ROOT / "lib" / "libtrion_signal_processing.so"


@lru_cache(maxsize=1)
def _load_library() -> ctypes.CDLL:
    path = _library_path()
    if not path.is_file():
        raise SignalProcessingUnavailable("The native C++ signal-processing library is not installed.")
    try:
        library = ctypes.CDLL(str(path))
    except OSError as exc:
        raise SignalProcessingUnavailable("The native C++ signal-processing library could not be loaded.") from exc

    function = library.trion_analyze_frame
    function.argtypes = [
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.POINTER(_SpectralProfile),
        ctypes.POINTER(ctypes.c_char),
        ctypes.c_size_t,
    ]
    function.restype = ctypes.c_int
    return library


def analyze_frame(samples: list[float], sample_rate_hz: float) -> dict[str, object]:
    function = _load_library().trion_analyze_frame

    frame_type = ctypes.c_double * len(samples)
    frame = frame_type(*samples)
    profile = _SpectralProfile()
    error = ctypes.create_string_buffer(512)
    result = function(frame, len(samples), sample_rate_hz, ctypes.byref(profile), error, len(error))
    if result != 0:
        message = error.value.decode("utf-8", errors="replace") or "The frame could not be analyzed."
        raise ValueError(message)

    return {
        "sample_count": profile.sample_count,
        "sample_rate_hz": profile.sample_rate_hz,
        "rms_amplitude": profile.rms_amplitude,
        "dominant_frequency_hz": profile.dominant_frequency_hz,
        "normalized_spectral_entropy": profile.normalized_spectral_entropy,
        "positive_frequency_power": profile.positive_frequency_power,
        "sensor_calibration_verified": bool(profile.sensor_calibration_verified),
        "status": "research_candidate",
        "source": "caller_supplied_frame",
        "persisted": False,
        "notice": "Computed from an explicitly supplied frame. No sensor source or calibration was verified; this result does not affect Witness World records or decisions.",
    }


def ensure_available() -> None:
    """Fail startup before accepting traffic when the native library is missing."""
    _load_library()
