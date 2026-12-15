from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Boolean, DateTime, text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.database import ENGINE, IS_TIMESCALE, metadata


SKIP_TABLES = {"schema_migrations"}
IDENTITY_TABLES = ("audit_log", "login_attempts", "witness_events", "world_events")


def convert_value(column: Any, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(column.type, DateTime) and isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    if isinstance(column.type, Boolean):
        return bool(value)
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy the local SQLite dataset into the TimescaleDB schema.")
    parser.add_argument("--source", type=Path, default=Path("data/trion.sqlite3"))
    args = parser.parse_args()

    if ENGINE is None or not IS_TIMESCALE:
        raise SystemExit("TRION_DATABASE_URL must point to PostgreSQL/TimescaleDB.")
    if not args.source.exists():
        print("No local SQLite database found; nothing to migrate.")
        return

    source = sqlite3.connect(f"file:{args.source.resolve().as_posix()}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    source.execute("BEGIN")
    try:
        tables_in_source = {
            row["name"]
            for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        with ENGINE.begin() as destination:
            already_migrated = destination.execute(
                text("SELECT 1 FROM schema_migrations WHERE version=2")
            ).scalar()
            if already_migrated:
                print("SQLite migration version 2 is already recorded; no data was changed.")
                return

            for table in metadata.sorted_tables:
                if table.name in SKIP_TABLES or table.name not in tables_in_source:
                    continue
                source_rows = source.execute(f'SELECT * FROM "{table.name}"').fetchall()
                if not source_rows:
                    continue
                source_columns = set(source_rows[0].keys())
                target_columns = [column for column in table.columns if column.name in source_columns]
                required_missing = [
                    column.name
                    for column in table.columns
                    if column.name not in source_columns
                    and not column.nullable
                    and column.server_default is None
                    and column.identity is None
                    and not column.primary_key
                ]
                if required_missing:
                    raise RuntimeError(
                        f"SQLite table {table.name} is missing required columns: {required_missing}"
                    )
                records = [
                    {
                        column.name: convert_value(column, row[column.name])
                        for column in target_columns
                    }
                    for row in source_rows
                ]
                for offset in range(0, len(records), 500):
                    destination.execute(table.insert(), records[offset : offset + 500])
                print(f"Migrated {len(records)} rows from {table.name}.")

            for table_name in IDENTITY_TABLES:
                destination.execute(
                    text(
                        f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
                        f"COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM {table_name}"
                    )
                )
            destination.execute(
                text(
                    "INSERT INTO schema_migrations(version, applied_at) "
                    "VALUES (2, :applied_at)"
                ),
                {"applied_at": datetime.now(timezone.utc).isoformat()},
            )
        print("SQLite data migration completed. Existing SQLite files were left untouched.")
    finally:
        source.close()


if __name__ == "__main__":
    main()
