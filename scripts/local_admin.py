"""Grant or revoke the local admin reviewer role for a local account.

Usage:
    .venv/Scripts/python.exe scripts/local_admin.py grant <username>
    .venv/Scripts/python.exe scripts/local_admin.py revoke <username>
    .venv/Scripts/python.exe scripts/local_admin.py list

This changes only the local database role. It is not a remote governance
process and grants no distributed validator powers.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_env_file(path: Path) -> None:
    """Match start.ps1: load .env keys for the database connection if unset."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#") or "=" not in trimmed:
            continue
        key, value = trimmed.split("=", 1)
        key = key.strip()
        if key:
            os.environ.setdefault(key, value.strip().strip('"').strip("'"))


load_env_file(ROOT / ".env")

from backend.database import DATABASE_KIND, DB_PATH, db  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage local admin reviewer role")
    parser.add_argument("action", choices=("grant", "revoke", "list"))
    parser.add_argument("username", nargs="?")
    args = parser.parse_args()
    if args.action in {"grant", "revoke"} and not args.username:
        parser.error("username is required for grant or revoke")
    with db() as connection:
        if args.action == "list":
            rows = connection.execute(
                "SELECT username,role FROM users ORDER BY created_at ASC"
            ).fetchall()
            for row in rows:
                print(f"{row['username']}\t{row['role']}")
            return 0
        username = args.username.strip()
        role = "admin" if args.action == "grant" else "member"
        updated = connection.execute(
            "UPDATE users SET role=? WHERE lower(username)=lower(?)", (role, username)
        )
        if updated.rowcount != 1:
            print(f"Account not found: {username}", file=sys.stderr)
            return 1
    print(f"{username}: role set to {role} ({DATABASE_KIND}: {DB_PATH})")
    print("Restart is not needed; sign-in sessions read the current role.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
