"""Create a consistent TimescaleDB and media backup bundle."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import tarfile
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


ROOT = Path(__file__).resolve().parents[1]
LOCK_CLASS = 1414676815
LOCK_OBJECT = 1
STORAGE_KEY_RE = re.compile(r"^media-[0-9a-f]{32}\.(?:jpg|png|webp|mp4|webm)$")


def read_env_file() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def file_digest(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(64 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return size, digest.hexdigest()


def add_media_entry(archive: tarfile.TarFile, source: Path, storage_key: str, size: int) -> None:
    info = tarfile.TarInfo(f"data/media/{storage_key}")
    info.size = size
    info.mode = 0o600
    info.mtime = int(source.stat().st_mtime)
    with source.open("rb") as stream:
        archive.addfile(info, stream)


def create_bundle(database_output: Path, media_output: Path) -> tuple[int, int]:
    values = read_env_file()
    app_url_text = values.get("TRION_DATABASE_URL", "")
    admin_password = values.get("TRION_DB_ADMIN_PASSWORD", "")
    if not app_url_text or not admin_password:
        raise RuntimeError("The Timescale application URL or administrator credential is missing from .env.")
    app_url = make_url(app_url_text)
    if (
        app_url.host not in {"127.0.0.1", "localhost", "::1"}
        or app_url.port != 55432
        or not re.fullmatch(r"[a-z0-9_]{1,63}", app_url.database or "")
    ):
        raise RuntimeError("The local backup requires a safe database name on the configured loopback TimescaleDB.")

    media_text = values.get("TRION_MEDIA_DIR", "")
    configured_media_root = Path(media_text) if media_text else ROOT / "data" / "media"
    if not configured_media_root.is_absolute():
        configured_media_root = ROOT / configured_media_root
    if configured_media_root.is_symlink():
        raise RuntimeError("The configured Witness World media directory cannot be a symbolic link.")
    media_root = configured_media_root.resolve()
    if not media_root.is_dir():
        raise RuntimeError("The configured Witness World media directory is missing.")

    tools = ROOT / "runtime" / "postgresql-17.12" / "pgsql" / "bin"
    pg_dump = tools / "pg_dump.exe"
    pg_restore = tools / "pg_restore.exe"
    for executable in (pg_dump, pg_restore):
        if not executable.is_file():
            raise RuntimeError("The project-owned PostgreSQL backup tools are missing.")

    if database_output.exists() or media_output.exists():
        raise FileExistsError("A backup output path already exists.")
    database_output.parent.mkdir(parents=True, exist_ok=True)
    media_output.parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(app_url, pool_pre_ping=True)
    count = total_bytes = 0
    try:
        with engine.begin() as connection:
            # API media writers take the matching shared lock around file/row changes.
            connection.exec_driver_sql(
                f"SELECT pg_advisory_xact_lock({LOCK_CLASS}, {LOCK_OBJECT})"
            )
            rows = connection.execute(
                text("SELECT storage_key,byte_size,sha256 FROM creation_media ORDER BY storage_key")
            ).mappings().all()

            manifest: list[tuple[str, Path, int]] = []
            for row in rows:
                storage_key = str(row["storage_key"])
                if not STORAGE_KEY_RE.fullmatch(storage_key):
                    raise RuntimeError("The media database contains an invalid storage key.")
                source = media_root / storage_key
                if source.is_symlink() or not source.is_file():
                    raise RuntimeError(f"A database media record has no regular file: {storage_key}")
                size, digest = file_digest(source)
                if size != int(row["byte_size"]) or digest != row["sha256"]:
                    raise RuntimeError(f"A media file does not match its database digest: {storage_key}")
                manifest.append((storage_key, source, size))

            child_env = os.environ.copy()
            child_env["PGPASSWORD"] = admin_password
            subprocess.run(
                [
                    str(pg_dump), "--host=127.0.0.1", "--port=55432", "--username=postgres",
                    f"--dbname={app_url.database}", "--format=custom", "--no-owner",
                    f"--file={database_output}",
                ],
                check=True,
                env=child_env,
                cwd=ROOT,
                stdout=subprocess.DEVNULL,
            )
            subprocess.run(
                [str(pg_restore), "--list", str(database_output)],
                check=True,
                env=child_env,
                cwd=ROOT,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            with tarfile.open(media_output, mode="w:gz") as archive:
                root = tarfile.TarInfo("data/media/")
                root.type = tarfile.DIRTYPE
                root.mode = 0o700
                archive.addfile(root)
                for storage_key, source, size in manifest:
                    add_media_entry(archive, source, storage_key, size)
                    count += 1
                    total_bytes += size

            with tarfile.open(media_output, mode="r:gz") as archive:
                members = archive.getmembers()
                expected = {f"data/media/{key}" for key, _, _ in manifest}
                actual = {member.name for member in members if member.isfile()}
                root_present = any(
                    member.name.rstrip("/") == "data/media" and member.isdir()
                    for member in members
                )
                if actual != expected or not root_present:
                    raise RuntimeError("The media backup archive failed its manifest check.")
    except Exception:
        database_output.unlink(missing_ok=True)
        media_output.unlink(missing_ok=True)
        raise
    finally:
        engine.dispose()
    return count, total_bytes


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database-output", required=True, type=Path)
    parser.add_argument("--media-output", required=True, type=Path)
    args = parser.parse_args()
    count, total_bytes = create_bundle(args.database_output, args.media_output)
    print(f"Consistent backup bundle created: {count} media files ({total_bytes} bytes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
