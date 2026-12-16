"""Live-Postgres E2E probe: exercises the boolean-column paths that 500'd.

Registers a throwaway account against the configured (TimescaleDB) database,
creates a creation (genesis snapshot), records an action (beo_actions insert
+ snapshot), invests, reads security status, then deletes the account.

Run: .\\.venv\\Scripts\\python.exe scripts\\pg_e2e_probe.py
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ENV_PATH = ROOT / ".env"
if ENV_PATH.exists():
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

from fastapi.testclient import TestClient  # noqa: E402

from backend import main as app_module  # noqa: E402

ORIGIN = {"Origin": "http://testserver"}
USERNAME = "e2eprobe" + secrets.token_hex(3)
PASSWORD = "A strong password 2040"


def main() -> int:
    failures: list[str] = []

    def check(label: str, condition: bool, detail: str = "") -> None:
        print(f"[{'PASS' if condition else 'FAIL'}] {label} {detail}".rstrip())
        if not condition:
            failures.append(label)

    with TestClient(app_module.app) as client:
        register = client.post(
            "/api/auth/register",
            json={"username": USERNAME, "password": PASSWORD},
            headers=ORIGIN,
        )
        check("register", register.status_code == 201, register.text[:200])
        if register.status_code != 201:
            return 1
        headers = {**ORIGIN, "X-CSRF-Token": client.cookies.get("trion_csrf", "")}

        creation = client.post(
            "/api/creations",
            json={
                "title": "E2E probe creation",
                "creator": USERNAME,
                "domain": "Water",
                "entity_kind": "Person",
                "summary": "A creation used to probe the Postgres boolean paths end to end.",
                "tags": ["e2e-probe"],
                "public": True,
            },
            headers=headers,
        )
        check("create creation (genesis snapshot)", creation.status_code == 201, creation.text[:300])
        if creation.status_code != 201:
            return 1
        beo_id = creation.json()["beo_id"]
        check("creation beo_id", beo_id.startswith("beo_"), beo_id)

        action = client.post(
            "/api/actions",
            json={
                "beo_id": beo_id,
                "action_type": "build",
                "title": "E2E probe build",
                "detail": "Probing Postgres boolean inserts on the action path.",
                "is_public": True,
            },
            headers=headers,
        )
        check("record action (beo_actions + snapshot)", action.status_code == 201, action.text[:300])
        if action.status_code == 201:
            check("action depth credited", float(action.json()["depth_delta"]) > 0)
            check(
                "action behavioral hash",
                len(action.json().get("behavioral_hash", {}).get("sense", "")) == 64,
            )

        profile = client.get(f"/api/beo/{beo_id}")
        check("beo profile", profile.status_code == 200 and profile.json()["snapshot"] is not None)

        security = client.get(f"/api/security/{beo_id}")
        check("security status", security.status_code == 200, security.text[:200])

        invest = client.post(
            f"/api/beo/{beo_id}/invest",
            json={"beo_id": beo_id, "amount_units": 100, "idempotency_key": "e2e-probe-invest-1"},
            headers=headers,
        )
        check("invest", invest.status_code == 201, invest.text[:300])

        verify = client.get("/api/akashic/verify?max_entries=5000")
        check("akashic chain valid", verify.status_code == 200 and verify.json()["valid"] is True)

        deleted = client.request(
            "DELETE",
            "/api/auth/account",
            json={"current_password": PASSWORD},
            headers=headers,
        )
        check("cleanup delete account", deleted.status_code == 200, deleted.text[:200])

    print(f"\n{'ALL PASSED' if not failures else 'FAILURES: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
