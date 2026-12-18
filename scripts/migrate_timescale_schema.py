"""Apply additive local Timescale schema updates without printing credentials."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def read_env_file() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def main() -> None:
    values = read_env_file()
    app_url_text = os.environ.get("TRION_DATABASE_URL") or values.get("TRION_DATABASE_URL", "")
    admin_password = values.get("TRION_DB_ADMIN_PASSWORD", "")
    if not app_url_text or not admin_password:
        raise RuntimeError("The local Timescale application URL or administrator password is missing from .env.")
    app_url = make_url(app_url_text)
    if app_url.host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("This local migration only accepts a loopback Timescale database URL.")
    admin_url = URL.create(
        "postgresql+psycopg",
        username="postgres",
        password=admin_password,
        host=app_url.host,
        port=app_url.port,
        database=app_url.database,
    )

    os.environ["TRION_DATABASE_URL"] = admin_url.render_as_string(hide_password=False)
    from backend.database import ENGINE, initialize_timescale

    initialize_timescale()
    if ENGINE is None:
        raise RuntimeError("Could not connect to the local Timescale administrator database.")
    try:
        with ENGINE.begin() as connection:
            connection.exec_driver_sql(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE "
                "evm_chain_state, evm_blocks, evm_logs TO witness_world_app"
            )
            connection.exec_driver_sql(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE email_verification_tokens TO witness_world_app"
            )
            connection.exec_driver_sql(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE "
                "akashic_entries, akashic_checkpoints, beo_snapshots, genomic_keys, security_assessments, "
                "validator_nodes, validator_attestations, validator_incidents, validator_disputes, "
                "ussd_sessions, ussd_accounts, ussd_receipts, ussd_callback_nonces, beo_actions, "
                "beo_profiles, beo_investments, love_ledger, love_allocations, moat_snapshots, "
                "creation_comments "
                "TO witness_world_app"
            )
            connection.exec_driver_sql(
                "GRANT SELECT, INSERT ON TABLE evm_reorgs TO witness_world_app"
            )
            connection.exec_driver_sql(
                "REVOKE UPDATE, DELETE ON TABLE evm_reorgs, payment_provider_events, akashic_entries, "
                "akashic_checkpoints, beo_snapshots, genomic_keys, security_assessments, beo_actions, "
                "beo_investments, love_ledger, moat_snapshots, validator_attestations, ussd_receipts "
                "FROM witness_world_app"
            )
        app_engine = create_engine(app_url, pool_pre_ping=True)
        try:
            with app_engine.connect() as connection:
                ready = connection.execute(
                    text(
                        "SELECT has_table_privilege(current_user,'evm_chain_state','SELECT') "
                        "AND has_table_privilege(current_user,'evm_chain_state','INSERT') "
                        "AND has_table_privilege(current_user,'evm_blocks','INSERT') "
                        "AND has_table_privilege(current_user,'evm_logs','INSERT') "
                        "AND has_table_privilege(current_user,'evm_reorgs','INSERT') "
                        "AND NOT has_table_privilege(current_user,'evm_reorgs','UPDATE') "
                        "AND NOT has_table_privilege(current_user,'evm_reorgs','DELETE') "
                        "AND has_table_privilege(current_user,'email_verification_tokens','SELECT') "
                        "AND has_table_privilege(current_user,'email_verification_tokens','INSERT') "
                        "AND has_table_privilege(current_user,'email_verification_tokens','UPDATE') "
                        "AND has_table_privilege(current_user,'email_verification_tokens','DELETE') "
                        "AND has_table_privilege(current_user,'akashic_entries','INSERT') "
                        "AND NOT has_table_privilege(current_user,'akashic_entries','UPDATE') "
                        "AND NOT has_table_privilege(current_user,'akashic_entries','DELETE') "
                        "AND has_table_privilege(current_user,'genomic_keys','INSERT') "
                        "AND NOT has_table_privilege(current_user,'genomic_keys','UPDATE') "
                        "AND NOT has_table_privilege(current_user,'genomic_keys','DELETE') "
                        "AND has_table_privilege(current_user,'validator_attestations','INSERT') "
                        "AND NOT has_table_privilege(current_user,'validator_attestations','UPDATE') "
                        "AND NOT has_table_privilege(current_user,'validator_attestations','DELETE') "
                        "AND has_table_privilege(current_user,'ussd_receipts','INSERT') "
                        "AND NOT has_table_privilege(current_user,'ussd_receipts','UPDATE') "
                        "AND NOT has_table_privilege(current_user,'ussd_receipts','DELETE') "
                        "AND has_table_privilege(current_user,'creation_comments','SELECT') "
                        "AND has_table_privilege(current_user,'creation_comments','INSERT') "
                        "AND has_table_privilege(current_user,'creation_comments','DELETE')"
                    )
                ).scalar_one()
                if not ready:
                    raise RuntimeError("The restricted app role cannot access the new integration/authentication tables.")
                is_hypertable = connection.execute(
                    text(
                        "SELECT COUNT(*)=1 FROM timescaledb_information.hypertables "
                        "WHERE hypertable_name='evm_logs'"
                    )
                ).scalar_one()
                if not is_hypertable:
                    raise RuntimeError("The EVM log table was not converted to a Timescale hypertable.")
        finally:
            app_engine.dispose()
    finally:
        ENGINE.dispose()
    print("Timescale schema is ready; EVM raw logs use a hypertable and the restricted app role is verified.")


if __name__ == "__main__":
    main()
