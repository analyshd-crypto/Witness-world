"""Verify a restored database and its media through the app role."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from fastapi.testclient import TestClient

    from backend import database, media_storage
    from backend.main import MEDIA_DIR, app

    if not database.IS_TIMESCALE:
        raise RuntimeError("Restore verification requires a TimescaleDB application URL.")

    with database.db() as connection:
        rows = connection.execute(
            "SELECT storage_key,byte_size,sha256 FROM creation_media ORDER BY storage_key"
        ).fetchall()
    expected: set[str] = set()
    total_bytes = 0
    for row in rows:
        storage_key = str(row["storage_key"])
        path = media_storage.storage_path(MEDIA_DIR, storage_key)
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"A restored media file is missing: {storage_key}")
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            while chunk := stream.read(64 * 1024):
                digest.update(chunk)
                size += len(chunk)
        if size != int(row["byte_size"]) or digest.hexdigest() != row["sha256"]:
            raise RuntimeError(f"A restored media file does not match its database digest: {storage_key}")
        expected.add(storage_key)
        total_bytes += size

    actual = {
        path.name
        for path in MEDIA_DIR.iterdir()
        if path.is_file() and path.name.startswith("media-")
    }
    if actual != expected:
        raise RuntimeError("The restored media archive and database manifest do not match.")

    with TestClient(app) as client:
        health = client.get("/api/health")
        if health.status_code != 200 or health.json().get("database") != "timescaledb":
            raise RuntimeError("The restored app did not start through the restricted database role.")
        audit = client.get("/api/audit/verify")
        if audit.status_code != 200 or not audit.json().get("valid"):
            raise RuntimeError("The restored audit chain did not verify.")
        print(
            "Restricted-role app startup, database health, audit chain, and media manifest passed; "
            f"verified {len(expected)} files ({total_bytes} bytes)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
