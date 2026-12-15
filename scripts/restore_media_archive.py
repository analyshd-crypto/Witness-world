"""Safely restore a Witness World media archive into a new directory."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import tarfile
from pathlib import Path, PurePosixPath


MEDIA_ROOT = PurePosixPath("data/media")
STORAGE_KEY_RE = re.compile(r"^media-[0-9a-f]{32}\.(?:jpg|png|webp|mp4|webm)$")
MAX_FILE_BYTES = 20 * 1024 * 1024


def restore_media_archive(archive_path: Path, target_directory: Path) -> tuple[int, int]:
    """Extract only bounded, regular Witness World media files to a new folder."""
    target = target_directory.resolve()
    if target.exists() or target.is_symlink():
        raise FileExistsError("The restore media directory already exists.")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.mkdir(mode=0o700)
    root_seen = False
    restored: set[str] = set()
    total_bytes = 0

    try:
        with tarfile.open(archive_path, mode="r:gz") as archive:
            for member in archive.getmembers():
                name = member.name.rstrip("/")
                path = PurePosixPath(name)
                if (
                    not name
                    or path.is_absolute()
                    or any(part in {"", ".", ".."} for part in path.parts)
                ):
                    raise ValueError("The media archive contains an unsafe path.")

                if path == PurePosixPath("data"):
                    if not member.isdir():
                        raise ValueError("The media archive contains an unexpected data entry.")
                    continue
                if path == MEDIA_ROOT:
                    if not member.isdir():
                        raise ValueError("The media archive root must be a directory.")
                    root_seen = True
                    continue
                if len(path.parts) != 3 or path.parts[:2] != MEDIA_ROOT.parts:
                    raise ValueError("The media archive contains a path outside data/media.")
                storage_key = path.name
                if not STORAGE_KEY_RE.fullmatch(storage_key):
                    raise ValueError("The media archive contains an invalid storage key.")
                if storage_key in restored:
                    raise ValueError("The media archive contains duplicate storage keys.")
                if not member.isfile() or member.size <= 0 or member.size > MAX_FILE_BYTES:
                    raise ValueError("The media archive contains an unsupported file entry.")

                source = archive.extractfile(member)
                if source is None:
                    raise ValueError("A media archive file could not be read.")
                destination = target / storage_key
                copied = 0
                with source, destination.open("xb") as output:
                    while chunk := source.read(64 * 1024):
                        copied += len(chunk)
                        if copied > member.size or copied > MAX_FILE_BYTES:
                            raise ValueError("A media archive file exceeds its declared size.")
                        output.write(chunk)
                    output.flush()
                    os.fsync(output.fileno())
                if copied != member.size:
                    raise ValueError("A media archive file is truncated.")
                try:
                    destination.chmod(0o600)
                except OSError:
                    pass
                restored.add(storage_key)
                total_bytes += copied

        if not root_seen:
            raise ValueError("The media archive has no data/media root directory.")
        return len(restored), total_bytes
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--target", required=True, type=Path)
    args = parser.parse_args()
    count, total_bytes = restore_media_archive(args.archive, args.target)
    print(f"Restored {count} media files ({total_bytes} bytes) into the isolated restore directory.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
