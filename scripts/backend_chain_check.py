"""Backend end-to-end chain check on an isolated temporary database.

Proves the named backend systems are wired (not just displayed):
BEO id -> action -> coherence/archetype -> Akashic entry -> BEO snapshot ->
genomic key rotation -> moat snapshot -> security status (read-only) ->
investment split -> Akashic chain verification.

Run: .\\.venv\\Scripts\\python.exe scripts\\backend_chain_check.py
"""

from __future__ import annotations

import os
import sys
import tempfile

TEMP_DIR = tempfile.mkdtemp(prefix="witness-world-chain-")
os.environ["TRION_DB_PATH"] = os.path.join(TEMP_DIR, "chain.sqlite3")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from backend import main as app_module  # noqa: E402
from backend.database import db  # noqa: E402

ORIGIN = {"Origin": "http://testserver"}


def main() -> int:
    checks: list[str] = []

    def check(label: str, condition: bool, detail: str = "") -> None:
        status = "PASS" if condition else "FAIL"
        checks.append(label)
        print(f"[{status}] {label} {detail}".rstrip())
        if not condition:
            raise AssertionError(f"{label} {detail}")

    with TestClient(app_module.app) as client:
        register = client.post(
            "/api/auth/register",
            json={"username": "chainuser", "password": "A strong password 2040"},
            headers=ORIGIN,
        )
        check("register", register.status_code == 201, register.text[:200])
        csrf = client.cookies.get("trion_csrf", "")
        write_headers = {**ORIGIN, "X-CSRF-Token": csrf}

        profile_response = client.get("/api/profile")
        check("profile", profile_response.status_code == 200, profile_response.text[:200])
        beo_id = profile_response.json()["beo_id"]
        check("beo id format", beo_id.startswith("beo_") and len(beo_id) == 68, beo_id)

        # Deterministic BEO id: both implementations agree.
        from backend import beo as beo_registry

        check(
            "beo id deterministic",
            app_module.make_beo_id("Person Chain User")
            == beo_registry.canonical_beo_id("Chain User", "Person"),
        )

        action = client.post(
            "/api/actions",
            json={
                "beo_id": beo_id,
                "action_type": "build",
                "title": "Built a chain-check pump",
                "detail": "A backend chain check build with measurable flow results.",
                "is_public": True,
            },
            headers=write_headers,
        )
        check("record action", action.status_code == 201, action.text[:300])
        record = action.json()
        check("coherence computed", 0.0 < float(record["coherence"]) <= 1.0, str(record["coherence"]))
        check("depth credited", float(record["depth_delta"]) > 0.0, str(record["depth_delta"]))
        check("archetype assigned", bool(record["archetype"]), str(record["archetype"]))
        check(
            "behavioral hash present",
            len(record.get("behavioral_hash", {}).get("sense", "")) == 64,
        )
        check(
            "archetype matches ranked",
            bool(record.get("archetype_matches"))
            and record["archetype_matches"][0]["similarity"]
            >= record["archetype_matches"][-1]["similarity"],
            str(record.get("archetype_matches")),
        )
        check("feature vector stored", len(record.get("feature_vector", [])) == 9)
        check(
            "physical richness wired",
            "physical_adjusted" in record and "signal_selected" in record,
            str(record.get("physical_adjusted")),
        )
        check("genomic generation >= 1", int(record["genomic_generation"]) >= 1, str(record["genomic_generation"]))

        profile = client.get(f"/api/beo/{beo_id}")
        check("beo profile fetch", profile.status_code == 200, profile.text[:200])
        body = profile.json()
        check("profile depth > 0", float(body["stats"]["depth"]) > 0.0, str(body["stats"]["depth"]))
        check("snapshot stored", body["snapshot"] is not None)
        check("grow genomic present", bool(body["grow"]["genomic_signature"]))
        check("akashic ledger entries >= 1", int(body["ledger"]["entries"]) >= 1, str(body["ledger"]))

        verify = client.get("/api/akashic/verify?max_entries=100")
        check("akashic chain valid", verify.status_code == 200 and verify.json()["valid"] is True, verify.text[:200])

        security_first = client.get(f"/api/security/{beo_id}")
        check("security status owner", security_first.status_code == 200, security_first.text[:200])
        sec = security_first.json()
        check("security generation present", sec["generation"] is not None, str(sec["generation"]))
        check("security assessment read_only", sec["assessment"].get("read_only") is True)
        check("thermodynamic claim honest", sec["capabilities"]["thermodynamic_deletion"] is False)

        with db() as connection:
            assessments_before = connection.execute(
                "SELECT COUNT(*) AS n FROM security_assessments WHERE beo_id=?", (beo_id,)
            ).fetchone()["n"]
        security_second = client.get(f"/api/security/{beo_id}")
        check("security status repeat ok", security_second.status_code == 200)
        check(
            "security generation stable",
            security_second.json()["generation"] == sec["generation"],
        )
        with db() as connection:
            assessments_after = connection.execute(
                "SELECT COUNT(*) AS n FROM security_assessments WHERE beo_id=?", (beo_id,)
            ).fetchone()["n"]
        check(
            "security GET does not mutate assessments",
            assessments_before == assessments_after,
            f"{assessments_before} -> {assessments_after}",
        )

        invest = client.post(
            f"/api/beo/{beo_id}/invest",
            json={
                "beo_id": beo_id,
                "amount_units": 1000,
                "idempotency_key": "chain-check-invest-1",
            },
            headers=write_headers,
        )
        check("invest recorded", invest.status_code == 201, invest.text[:300])
        split = invest.json()["split"]
        check(
            "investment split exact",
            split["creator_units"] == 850 and split["commons_units"] == 150,
            str(split),
        )
        check("investment settlement false", invest.json()["settlement"] is False)

        with db() as connection:
            counts = {
                "akashic_entries": connection.execute(
                    "SELECT COUNT(*) AS n FROM akashic_entries WHERE beo_id=?", (beo_id,)
                ).fetchone()["n"],
                "beo_snapshots": connection.execute(
                    "SELECT COUNT(*) AS n FROM beo_snapshots WHERE beo_id=?", (beo_id,)
                ).fetchone()["n"],
                "genomic_keys": connection.execute(
                    "SELECT COUNT(*) AS n FROM genomic_keys WHERE beo_id=?", (beo_id,)
                ).fetchone()["n"],
                "moat_snapshots": connection.execute(
                    "SELECT COUNT(*) AS n FROM moat_snapshots WHERE beo_id=?", (beo_id,)
                ).fetchone()["n"],
                "beo_actions": connection.execute(
                    "SELECT COUNT(*) AS n FROM beo_actions WHERE beo_id=?", (beo_id,)
                ).fetchone()["n"],
            }
            profile_row = connection.execute(
                "SELECT depth,coherence,love_score,archetype,moat_factor,moat_multiplier "
                "FROM beo_profiles WHERE beo_id=?",
                (beo_id,),
            ).fetchone()
        for table, count in counts.items():
            check(f"{table} rows present", int(count) >= 1, str(count))
        check("profile moat factor > 0", float(profile_row["moat_factor"] or 0) > 0.0, str(profile_row["moat_factor"]))
        check("profile archetype stored", bool(profile_row["archetype"]), str(profile_row["archetype"]))

    print(f"\nALL {len(checks)} BACKEND CHAIN CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
