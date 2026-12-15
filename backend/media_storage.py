"""Local storage helpers for creator supplied image and video evidence.

Files are kept outside the frontend web root. Their database keys are random,
server generated names, and the original upload name is display metadata only.
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from pathlib import Path
from typing import BinaryIO


SIGNATURES: tuple[tuple[str, str, str, bytes], ...] = (
    ("image", "image/jpeg", "jpg", b"\xff\xd8\xff"),
    ("image", "image/png", "png", b"\x89PNG\r\n\x1a\n"),
    ("video", "video/mp4", "mp4", b"ftyp"),
    ("video", "video/webm", "webm", b"\x1a\x45\xdf\xa3"),
)
STORAGE_KEY_RE = re.compile(r"^media-[0-9a-f]{32}\.(?:jpg|png|webp|mp4|webm)$")


class MediaTooLarge(ValueError):
    pass


class UnsupportedMedia(ValueError):
    pass


def classify_media(prefix: bytes) -> tuple[str, str, str]:
    """Identify the small allowlist from signatures, not client MIME headers."""
    if prefix.startswith(b"RIFF") and len(prefix) >= 12 and prefix[8:12] == b"WEBP":
        return "image", "image/webp", "webp"
    for media_type, mime_type, extension, signature in SIGNATURES:
        if extension == "mp4":
            if len(prefix) >= 12 and prefix[4:8] == signature:
                return media_type, mime_type, extension
        elif prefix.startswith(signature):
            return media_type, mime_type, extension
    raise UnsupportedMedia("Choose a JPEG, PNG, WebP, MP4, or WebM file.")


def safe_display_name(value: str | None, extension: str) -> str:
    """Keep a short harmless label; never use it in a filesystem path."""
    raw = (value or "").replace("\\", "/").rsplit("/", 1)[-1]
    stem = raw.rsplit(".", 1)[0] if "." in raw else raw
    stem = re.sub(r"[^A-Za-z0-9 _.-]+", "_", stem).strip(" ._")[:96]
    return f"{stem or 'creation-evidence'}.{extension}"


def new_storage_key(media_id: str, extension: str) -> str:
    if not re.fullmatch(r"media-[0-9a-f]{32}", media_id):
        raise ValueError("Invalid generated media identifier.")
    if extension not in {"jpg", "png", "webp", "mp4", "webm"}:
        raise ValueError("Invalid detected media extension.")
    return f"{media_id}.{extension}"


def storage_path(root: Path, storage_key: str) -> Path:
    if not STORAGE_KEY_RE.fullmatch(storage_key):
        raise ValueError("Invalid media storage key.")
    return root / storage_key


def store_stream(source: BinaryIO, root: Path, max_bytes: int) -> dict[str, object]:
    """Write a bounded stream to a private temporary file and return its facts."""
    root.mkdir(parents=True, exist_ok=True)
    temporary = root / f".upload-{uuid.uuid4().hex}.part"
    digest = hashlib.sha256()
    size = 0
    prefix = bytearray()
    try:
        with temporary.open("xb") as output:
            while True:
                chunk = source.read(64 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise MediaTooLarge(f"Each media file must be {max_bytes // (1024 * 1024)} MB or smaller.")
                if len(prefix) < 32:
                    prefix.extend(chunk[: 32 - len(prefix)])
                digest.update(chunk)
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if size == 0:
            raise UnsupportedMedia("The selected file is empty.")
        media_type, mime_type, extension = classify_media(bytes(prefix))
        return {
            "temporary_path": temporary,
            "byte_size": size,
            "sha256": digest.hexdigest(),
            "media_type": media_type,
            "mime_type": mime_type,
            "extension": extension,
        }
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

