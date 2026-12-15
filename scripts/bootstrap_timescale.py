"""Provision Timescale objects with an admin URL, then verify the app role."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from psycopg import sql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def main() -> None:
    admin_url = os.environ.get("TRION_ADMIN_DATABASE_URL", "").strip()
    app_url = os.environ.get("TRION_DATABASE_URL", "").strip()
    app_password = os.environ.get("TRION_DOCKER_APP_PASSWORD", "")
    app_role = os.environ.get("TRION_APP_ROLE", "witness_world_app")
    if not admin_url or not app_url or not app_password:
        raise RuntimeError("Docker startup requires admin, app, and app-role credentials.")

    admin_parts = make_url(admin_url)
    app_parts = make_url(app_url)
    admin_password = admin_parts.password or ""
    url_app_password = app_parts.password or ""
    secrets_to_check = [admin_password, url_app_password, app_password]
    if any(
        marker in value.lower()
        for value in secrets_to_check
        for marker in ("replace", "your-", "example", "placeholder", "changeme")
    ):
        raise RuntimeError("Placeholder database credentials are not accepted; run setup-timescale.ps1 to generate real secrets.")
    if any(len(value) < 32 for value in secrets_to_check):
        raise RuntimeError("Database credentials must be at least 32 characters; run setup-timescale.ps1 to generate them.")
    if len({admin_password, url_app_password, app_password}) < 3:
        raise RuntimeError("Admin, app, and app-role database passwords must be distinct.")
    if not admin_parts.database or admin_parts.database != app_parts.database:
        raise RuntimeError("The admin and app database URLs must target the same named database.")
    if app_parts.username != app_role:
        raise RuntimeError("The app URL role must match TRION_APP_ROLE.")

    # Create and migrate application-owned structures using the database administrator.
    os.environ["TRION_DATABASE_URL"] = admin_url
    from backend.database import ENGINE, initialize_timescale

    initialize_timescale()
    admin_engine = ENGINE
    if admin_engine is None:
        raise RuntimeError("Could not create an administrator database connection.")

    with admin_engine.begin() as connection:
        role_exists = connection.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname=:role"), {"role": app_role}
        ).scalar_one_or_none()
        role_statement = sql.SQL(
            "ALTER ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB "
            "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            if role_exists
            else "CREATE ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB "
            "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
        ).format(sql.Identifier(app_role), sql.Literal(app_password))
        connection.connection.driver_connection.execute(role_statement)

        preparer = connection.dialect.identifier_preparer
        quoted_database = preparer.quote(admin_parts.database)
        quoted_role = preparer.quote(app_role)
        admin_role = connection.exec_driver_sql("SELECT current_user").scalar_one()
        quoted_admin = preparer.quote(admin_role)
        connection.exec_driver_sql(f"REVOKE ALL ON DATABASE {quoted_database} FROM PUBLIC")
        connection.exec_driver_sql(f"GRANT CONNECT ON DATABASE {quoted_database} TO {quoted_role}")
        connection.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {quoted_role}")
        connection.exec_driver_sql(f"REVOKE CREATE ON SCHEMA public FROM {quoted_role}")
        connection.exec_driver_sql(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {quoted_role}"
        )
        connection.exec_driver_sql(
            f"REVOKE UPDATE, DELETE ON TABLE audit_log, commons_ledger, evm_reorgs, "
            f"payment_provider_events, akashic_entries, akashic_checkpoints, beo_snapshots, "
            f"genomic_keys, security_assessments, beo_actions, beo_investments, love_ledger, "
            f"moat_snapshots, validator_attestations, ussd_receipts FROM {quoted_role}"
        )
        connection.exec_driver_sql(
            f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {quoted_role}"
        )
        connection.exec_driver_sql(
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {quoted_admin} IN SCHEMA public "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {quoted_role}"
        )
        connection.exec_driver_sql(
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {quoted_admin} IN SCHEMA public "
            f"GRANT USAGE, SELECT ON SEQUENCES TO {quoted_role}"
        )

    app_engine = create_engine(app_url, pool_pre_ping=True)
    try:
        with app_engine.connect() as connection:
            privileges = connection.execute(
                text(
                    "SELECT r.rolsuper, r.rolcreaterole, r.rolcreatedb, "
                    "has_database_privilege(current_user, current_database(), 'CREATE') AS db_create, "
                    "has_schema_privilege(current_user, 'public', 'CREATE') AS schema_create, "
                    "has_table_privilege(current_user, 'audit_log', 'UPDATE') AS audit_update, "
                    "has_table_privilege(current_user, 'audit_log', 'DELETE') AS audit_delete, "
                    "has_table_privilege(current_user, 'commons_ledger', 'UPDATE') AS commons_update, "
                    "has_table_privilege(current_user, 'commons_ledger', 'DELETE') AS commons_delete, "
                    "has_table_privilege(current_user, 'payment_provider_events', 'UPDATE') AS payment_events_update, "
                    "has_table_privilege(current_user, 'payment_provider_events', 'DELETE') AS payment_events_delete, "
                    "has_table_privilege(current_user, 'akashic_entries', 'UPDATE') AS akashic_update, "
                    "has_table_privilege(current_user, 'akashic_entries', 'DELETE') AS akashic_delete, "
                    "has_table_privilege(current_user, 'genomic_keys', 'UPDATE') AS genomic_update, "
                    "has_table_privilege(current_user, 'genomic_keys', 'DELETE') AS genomic_delete, "
                    "has_table_privilege(current_user, 'validator_attestations', 'UPDATE') AS attestation_update, "
                    "has_table_privilege(current_user, 'validator_attestations', 'DELETE') AS attestation_delete, "
                    "has_table_privilege(current_user, 'ussd_receipts', 'UPDATE') AS ussd_receipt_update, "
                    "has_table_privilege(current_user, 'ussd_receipts', 'DELETE') AS ussd_receipt_delete "
                    "FROM pg_roles r WHERE r.rolname=current_user"
                )
            ).mappings().one()
            if any(privileges.values()):
                raise RuntimeError("The app database role has unexpected elevated privileges.")
            connection.execute(text("SELECT extversion FROM pg_extension WHERE extname='timescaledb'")).scalar_one()
    finally:
        app_engine.dispose()
        admin_engine.dispose()

    print("Timescale schema ready; application role privileges verified.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Timescale bootstrap failed: {error}", file=sys.stderr)
        raise
