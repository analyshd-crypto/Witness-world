from __future__ import annotations

import argparse
import hashlib
import shutil
import zipfile
from pathlib import Path, PurePosixPath


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("sha256")
    args = parser.parse_args()

    with args.archive.open("rb") as archive_file:
        digest = hashlib.file_digest(archive_file, "sha256").hexdigest()
    if digest.lower() != args.sha256.lower():
        raise SystemExit(f"SHA-256 mismatch for {args.archive.name}")

    destination = args.destination.resolve()
    if destination.exists():
        raise SystemExit(f"Refusing to extract over existing directory: {destination}")

    with zipfile.ZipFile(args.archive) as archive:
        members = []
        for info in archive.infolist():
            relative = PurePosixPath(info.filename.replace("\\", "/"))
            if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
                raise SystemExit(f"Unsafe archive path: {info.filename!r}")
            if relative.parts and ":" in relative.parts[0]:
                raise SystemExit(f"Unsafe archive drive path: {info.filename!r}")
            target = (destination / Path(*relative.parts)).resolve()
            if destination not in target.parents and target != destination:
                raise SystemExit(f"Archive path escapes destination: {info.filename!r}")
            members.append((info, target))

        destination.mkdir(parents=True)
        for info, target in members:
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)

    print(f"Verified SHA-256 and extracted {len(members)} entries to {destination}")


if __name__ == "__main__":
    main()
