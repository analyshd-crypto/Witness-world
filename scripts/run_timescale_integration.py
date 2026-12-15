"""Run Timescale integration tests in a randomly named disposable database."""

from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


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


def main() -> int:
    values = read_env_file()
    app_url_text = values.get("TRION_DATABASE_URL", "")
    admin_password = values.get("TRION_DB_ADMIN_PASSWORD", "")
    if not app_url_text or not admin_password:
        raise RuntimeError("The local Timescale application URL or administrator password is missing from .env.")
    base_url = make_url(app_url_text)
    if base_url.host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("The disposable integration runner only accepts a loopback Timescale URL.")

    suffix = uuid.uuid4().hex[:16]
    database_name = f"trion_test_{suffix}"
    app_role = f"trion_test_app_{suffix}"
    app_password = secrets.token_hex(32)
    if not re.fullmatch(r"trion_test_[a-f0-9]{16}", database_name) or not re.fullmatch(r"trion_test_app_[a-f0-9]{16}", app_role):
        raise RuntimeError("Generated test resource names failed validation.")

    admin_url = base_url.set(username="postgres", password=admin_password, database="postgres")
    test_admin_url = admin_url.set(database=database_name)
    test_app_url = base_url.set(username=app_role, password=app_password, database=database_name)
    admin_engine = create_engine(admin_url, pool_pre_ping=True)
    created = False
    try:
        with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.exec_driver_sql(f'CREATE DATABASE "{database_name}" OWNER postgres')
            created = True

        child_env = os.environ.copy()
        child_env.update({
            "TRION_DATABASE_URL": test_app_url.render_as_string(hide_password=False),
            "TRION_ADMIN_DATABASE_URL": test_admin_url.render_as_string(hide_password=False),
            "TRION_DOCKER_APP_PASSWORD": app_password,
            "TRION_APP_ROLE": app_role,
        })
        bootstrap = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "bootstrap_timescale.py")],
            cwd=ROOT,
            env=child_env,
            check=False,
        )
        if bootstrap.returncode != 0:
            return bootstrap.returncode

        test_env = os.environ.copy()
        test_env.update({
            "TRION_TEST_DATABASE_URL": test_app_url.render_as_string(hide_password=False),
            "TRION_TEST_ADMIN_URL": test_admin_url.render_as_string(hide_password=False),
        })
        for key in (
            "TRION_EVM_RPC_URL", "TRION_EVM_CHAIN_ID", "TRION_EVM_ADDRESSES",
            "TRION_EVM_START_BLOCK", "TRION_EVM_FINALITY_TAG", "TRION_EVM_POLL_SECONDS",
            "TRION_EVM_BLOCK_RANGE", "TRION_EVM_MAX_REORG_DEPTH", "TRION_EVM_RPC_TIMEOUT_SECONDS",
        ):
            test_env.pop(key, None)
        run = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_timescale_integration.py", "-v"],
            cwd=ROOT,
            env=test_env,
            check=False,
        )
        return run.returncode
    finally:
        admin_engine.dispose()
        if created:
            cleanup_engine = create_engine(admin_url, pool_pre_ping=True)
            try:
                with cleanup_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
                    connection.exec_driver_sql(f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)')
                    connection.exec_driver_sql(f'DROP ROLE IF EXISTS "{app_role}"')
            finally:
                cleanup_engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
