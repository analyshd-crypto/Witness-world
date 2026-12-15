from __future__ import annotations

import importlib
import os
import sys
import tempfile
import struct
import threading
import unittest
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


class TimescaleLiveIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        database_url = os.getenv("TRION_TEST_DATABASE_URL")
        if not database_url:
            raise unittest.SkipTest("Set TRION_TEST_DATABASE_URL to an isolated TimescaleDB test database.")

        os.environ["TRION_DATABASE_URL"] = database_url
        os.environ.pop("TRION_DB_PATH", None)
        cls.previous_media_dir = os.environ.get("TRION_MEDIA_DIR")
        cls.media_temp = tempfile.TemporaryDirectory(prefix="witness-world-timescale-media-")
        os.environ["TRION_MEDIA_DIR"] = cls.media_temp.name
        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        admin_url = os.getenv("TRION_TEST_ADMIN_URL")
        if admin_url:
            schema_engine = create_engine(admin_url, pool_pre_ping=True)
            try:
                target_engine = create_engine(
                    schema_engine.url.set(database=database_module.ENGINE.url.database),
                    pool_pre_ping=True,
                )
                try:
                    with target_engine.begin() as connection:
                        database_module.metadata.create_all(connection)
                        logs_are_hypertable = connection.execute(
                            text(
                                "SELECT EXISTS (SELECT 1 FROM timescaledb_information.hypertables "
                                "WHERE hypertable_name='evm_logs')"
                            )
                        ).scalar_one()
                        if not logs_are_hypertable:
                            connection.exec_driver_sql(
                                "SELECT create_hypertable('evm_logs','block_timestamp')"
                            )
                finally:
                    target_engine.dispose()
            finally:
                schema_engine.dispose()
        main_module = importlib.import_module("backend.main")
        importlib.reload(main_module)
        cls.database_module = database_module
        cls.main_module = main_module
        cls.creator = TestClient(main_module.app)
        cls.supporter = TestClient(main_module.app)
        cls.creator.__enter__()
        cls.supporter.__enter__()
        admin_url = os.getenv("TRION_TEST_ADMIN_URL")
        if admin_url:
            admin_engine = create_engine(admin_url, pool_pre_ping=True)
            database_name = database_module.ENGINE.url.database
            quoted_database = database_module.ENGINE.dialect.identifier_preparer.quote(database_name)
            app_role = database_module.ENGINE.url.username
            if not app_role or not app_role.replace("_", "").isalnum():
                raise RuntimeError("The Timescale test database application role name is invalid.")
            quoted_app_role = database_module.ENGINE.dialect.identifier_preparer.quote(app_role)
            with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
                connection.exec_driver_sql(
                    f"ALTER DATABASE {quoted_database} OWNER TO postgres"
                )
            target_admin_engine = create_engine(
                admin_engine.url.set(database=database_name),
                pool_pre_ping=True,
            )
            with target_admin_engine.begin() as connection:
                connection.exec_driver_sql(
                    f"REASSIGN OWNED BY {quoted_app_role} TO postgres"
                )
                connection.exec_driver_sql(
                    f"REVOKE ALL ON DATABASE {quoted_database} FROM PUBLIC"
                )
                connection.exec_driver_sql(
                    f"GRANT CONNECT ON DATABASE {quoted_database} TO {quoted_app_role}"
                )
                connection.exec_driver_sql(
                    f"REVOKE CREATE ON SCHEMA public FROM {quoted_app_role}"
                )
                connection.exec_driver_sql(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public "
                    f"TO {quoted_app_role}"
                )
                connection.exec_driver_sql(
                    "REVOKE UPDATE, DELETE ON TABLE audit_log, commons_ledger, evm_reorgs, payment_provider_events "
                    f"FROM {quoted_app_role}"
                )
                connection.exec_driver_sql(
                    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                    f"TO {quoted_app_role}"
                )
                connection.exec_driver_sql(
                    "ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public "
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {quoted_app_role}"
                )
                connection.exec_driver_sql(
                    "ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public "
                    f"GRANT USAGE, SELECT ON SEQUENCES TO {quoted_app_role}"
                )
            cls.admin_engine = admin_engine
            cls.target_admin_engine = target_admin_engine
            startup_check = TestClient(main_module.app)
            startup_check.__enter__()
            if startup_check.get("/api/health").json()["database"] != "timescaledb":
                raise AssertionError("Restricted application role could not restart against TimescaleDB.")
            startup_check.__exit__(None, None, None)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.supporter.__exit__(None, None, None)
        cls.creator.__exit__(None, None, None)
        cls.database_module.ENGINE.dispose()
        if getattr(cls, "admin_engine", None):
            cls.admin_engine.dispose()
        if getattr(cls, "target_admin_engine", None):
            cls.target_admin_engine.dispose()
        if cls.previous_media_dir is None:
            os.environ.pop("TRION_MEDIA_DIR", None)
        else:
            os.environ["TRION_MEDIA_DIR"] = cls.previous_media_dir
        cls.media_temp.cleanup()

    def test_media_backup_lock_serializes_media_writes_with_bundle_snapshot(self):
        lock_class = self.database_module.MEDIA_BACKUP_LOCK_CLASS
        lock_object = self.database_module.MEDIA_BACKUP_LOCK_OBJECT

        with self.database_module.media_storage_write_lock():
            with self.database_module.ENGINE.begin() as connection:
                exclusive_available = connection.execute(
                    text("SELECT pg_try_advisory_xact_lock(:lock_class,:lock_object)"),
                    {"lock_class": lock_class, "lock_object": lock_object},
                ).scalar_one()
                self.assertFalse(exclusive_available)

        with self.database_module.ENGINE.begin() as connection:
            exclusive_available = connection.execute(
                text("SELECT pg_try_advisory_xact_lock(:lock_class,:lock_object)"),
                {"lock_class": lock_class, "lock_object": lock_object},
            ).scalar_one()
            self.assertTrue(exclusive_available)
    @staticmethod
    def write_headers(client: TestClient) -> dict[str, str]:
        return {
            "Origin": "http://testserver",
            "X-CSRF-Token": client.cookies.get("trion_csrf", ""),
        }

    @staticmethod
    def one_pixel_png() -> bytes:
        def chunk(kind: bytes, payload: bytes) -> bytes:
            body = kind + payload
            return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\x10\x80\x40\xff"))
            + chunk(b"IEND", b"")
        )

    def test_evm_ingestion_tables_work_under_restricted_role(self) -> None:
        from backend.evm_indexer import EVMConfig, EVMIndexer

        chain_id = int(uuid.uuid4().int % 1_000_000_000_000)
        timestamp = datetime.now(timezone.utc)
        block_hash = "0x" + "1" * 64
        parent_hash = "0x" + "0" * 64
        transaction_hash = "0x" + "2" * 64
        with self.database_module.db() as connection:
            connection.execute(
                "INSERT INTO evm_chain_state(chain_id,genesis_hash,start_block,next_block,finalized_block,status,updated_at) VALUES(?,?,?,?,0,'healthy',?)",
                (chain_id, parent_hash, 0, 1, timestamp.isoformat()),
            )
            connection.execute(
                "INSERT INTO evm_blocks(chain_id,block_number,block_hash,parent_hash,block_timestamp) VALUES(?,?,?,?,?)",
                (chain_id, 0, block_hash, parent_hash, timestamp),
            )
            connection.execute(
                "INSERT INTO evm_logs(chain_id,transaction_hash,log_index,block_timestamp,block_number,block_hash,transaction_index,address,topics_json,data_hex) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (chain_id, transaction_hash, 0, timestamp, 0, block_hash, 0, "0x" + "a" * 40, "[]", "0x"),
            )
            connection.execute(
                "INSERT INTO evm_logs(chain_id,transaction_hash,log_index,block_timestamp,block_number,block_hash,transaction_index,address,topics_json,data_hex) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (chain_id, "0x" + "3" * 64, 0, timestamp, 1, "0x" + "3" * 64, 0, "0x" + "a" * 40, "[]", "0x"),
            )
            connection.execute(
                "INSERT INTO evm_reorgs(id,chain_id,detected_at,orphan_from_block,orphan_to_block,common_ancestor,old_tip_hash,new_tip_hash) VALUES(?,?,?,?,?,?,?,?)",
                (uuid.uuid4().hex, chain_id, timestamp, 1, 1, 0, block_hash, parent_hash),
            )
            count = connection.execute("SELECT COUNT(*) AS n FROM evm_logs WHERE chain_id=?", (chain_id,)).fetchone()["n"]
        self.assertEqual(count, 2)
        password = "evm integration password " + uuid.uuid4().hex
        registered = self.creator.post(
            "/api/auth/register",
            json={"username": f"timescale_evm_{uuid.uuid4().hex[:12]}", "password": password},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(registered.status_code, 201, registered.text)
        old_indexer = self.main_module.EVM_INDEXER
        self.main_module.EVM_INDEXER = EVMIndexer(
            EVMConfig(
                rpc_url="https://rpc.example.invalid",
                chain_id=chain_id,
                addresses=("0x" + "a" * 40,),
                start_block=0,
            ),
            rpc=object(),
        )
        try:
            response = self.creator.get(
                "/api/integrations/evm/logs",
                params={"address": "0x" + "a" * 40, "from_block": 0},
            )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["chain_id"], chain_id)
            self.assertEqual(response.json()["finalized_block"], 0)
            self.assertEqual(len(response.json()["items"]), 1)
            self.assertEqual(response.json()["items"][0]["block_number"], 0)
        finally:
            self.main_module.EVM_INDEXER = old_indexer
        with self.assertRaises(DBAPIError):
            with self.database_module.ENGINE.begin() as connection:
                connection.exec_driver_sql(
                    "UPDATE evm_reorgs SET orphan_to_block=2 WHERE chain_id=%s",
                    (chain_id,),
                )

    def test_full_member_workflow_uses_timescale(self) -> None:
        health = self.creator.get("/api/health")
        self.assertEqual(health.status_code, 200, health.text)
        self.assertEqual(health.json()["database"], "timescaledb")
        self.assertEqual(health.json()["timescaledb_version"], "2.32.2")
        self.assertEqual(health.json()["timescale_schema_version"], 6)

        with self.database_module.ENGINE.connect() as connection:
            hypertables = set(
                connection.exec_driver_sql(
                    "SELECT hypertable_name FROM timescaledb_information.hypertables"
                ).scalars()
            )
            immutable_grants = connection.execute(
                text(
                    "SELECT has_table_privilege(current_user, 'audit_log', 'UPDATE') AS audit_update, "
                    "has_table_privilege(current_user, 'audit_log', 'DELETE') AS audit_delete, "
                    "has_table_privilege(current_user, 'commons_ledger', 'UPDATE') AS commons_update, "
                    "has_table_privilege(current_user, 'commons_ledger', 'DELETE') AS commons_delete, "
                    "has_table_privilege(current_user, 'payment_provider_events', 'UPDATE') AS payment_events_update, "
                    "has_table_privilege(current_user, 'payment_provider_events', 'DELETE') AS payment_events_delete, "
                    "has_table_privilege(current_user, 'evm_reorgs', 'UPDATE') AS reorg_update, "
                    "has_table_privilege(current_user, 'evm_reorgs', 'DELETE') AS reorg_delete"
                )
            ).mappings().one()
            email_token_grants = connection.execute(
                text(
                    "SELECT has_table_privilege(current_user,'email_verification_tokens','SELECT') "
                    "AND has_table_privilege(current_user,'email_verification_tokens','INSERT') "
                    "AND has_table_privilege(current_user,'email_verification_tokens','UPDATE') "
                    "AND has_table_privilege(current_user,'email_verification_tokens','DELETE')"
                )
            ).scalar_one()
        self.assertTrue({"world_events", "witness_events", "evm_logs"}.issubset(hypertables))
        self.assertFalse(any(immutable_grants.values()), immutable_grants)
        self.assertTrue(email_token_grants)

        suffix = uuid.uuid4().hex[:12]
        password = "smoke password " + uuid.uuid4().hex
        creator_recovery_code = None
        for client, username in (
            (self.creator, f"timescale_creator_{suffix}"),
            (self.supporter, f"timescale_witness_{suffix}"),
        ):
            registered = client.post(
                "/api/auth/register",
                json={"username": username, "password": password},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            if client is self.creator:
                creator_recovery_code = registered.json()["recovery_codes"][0]

        signed_out = self.creator.post(
            "/api/auth/logout",
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(signed_out.status_code, 200, signed_out.text)
        signed_in = self.creator.post(
            "/api/auth/login",
            json={"username": f"timescale_creator_{suffix}", "password": password},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(signed_in.status_code, 200, signed_in.text)

        formula_headers = self.write_headers(self.creator)
        source_update = self.creator.post(
            "/api/protocol/calculate",
            json={"formula": "source_credibility_update", "inputs": {
                "prior": .8, "elapsed_days": 5, "verification_events": [1, -2], "beta_update": .1,
            }},
            headers=formula_headers,
        )
        self.assertEqual(source_update.status_code, 200, source_update.text)
        self.assertAlmostEqual(source_update.json()["result"], .8 * (.99 ** 5) - .1)
        self.assertEqual(source_update.json()["status"], "research_candidate")

        effective_hhi = self.creator.post(
            "/api/protocol/calculate",
            json={"formula": "validator_diversity", "inputs": {
                "stake_shares": [.5, .5], "correlations_to_median": [0, 1],
            }},
            headers=formula_headers,
        )
        self.assertEqual(effective_hhi.status_code, 200, effective_hhi.text)
        self.assertEqual(effective_hhi.json()["result"]["hhi"], 10000)
        self.assertEqual(effective_hhi.json()["result"]["raw_stake_hhi"], 5000)

        agreement = self.creator.post(
            "/api/protocol/calculate",
            json={"formula": "source_weighted_agreement", "inputs": {
                "credibilities": [.8, .2], "agreements": [.8, 1],
            }},
            headers=formula_headers,
        )
        self.assertEqual(agreement.status_code, 200, agreement.text)
        self.assertAlmostEqual(agreement.json()["result"]["agreement"], .8)
        self.assertEqual(agreement.json()["result"]["excluded_until_reviewed_indices"], [1])
        self.assertEqual(agreement.json()["status"], "research_candidate")
        observer = self.creator.post(
            "/api/protocol/calculate",
            json={"formula": "observer_adjustment", "inputs": {"score": .8, "observer_effect": .25}},
            headers=formula_headers,
        )
        self.assertEqual(observer.status_code, 200, observer.text)
        self.assertAlmostEqual(observer.json()["result"], .6)
        self.assertEqual(observer.json()["status"], "research_candidate")
        formula_history = self.creator.get("/api/protocol/history")
        self.assertEqual(formula_history.status_code, 200, formula_history.text)
        self.assertEqual(len(formula_history.json()), 4)
        self.assertEqual(
            {row["formula"] for row in formula_history.json()},
            {"source_credibility_update", "validator_diversity", "source_weighted_agreement", "observer_adjustment"},
        )

        public_network = self.creator.get("/api/connections")
        self.assertEqual(public_network.status_code, 200, public_network.text)
        self.assertIsInstance(public_network.json(), list)

        if os.getenv("TRION_TEST_ADMIN_URL"):
            with self.database_module.ENGINE.connect() as connection:
                owner = connection.execute(
                    text(
                        "SELECT pg_get_userbyid(relowner) FROM pg_class "
                        "WHERE oid='audit_log'::regclass"
                    )
                ).scalar()
            self.assertEqual(owner, "postgres")
            with self.assertRaises(DBAPIError):
                with self.database_module.ENGINE.begin() as connection:
                    connection.exec_driver_sql(
                        "ALTER TABLE audit_log DISABLE TRIGGER trion_audit_log_immutable"
                    )

        private = self.creator.post(
            "/api/creations",
            json={
                "title": "Private Timescale integration note",
                "creator": "Timescale smoke creator",
                "domain": "Water",
                "entity_kind": "Collective",
                "summary": "A private integration record used to verify storage and visibility rules.",
                "tags": ["database", "smoke-test"],
                "public": False,
            },
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(private.status_code, 201, private.text)
        self.assertIs(type(private.json()["is_sample"]), bool)
        self.assertFalse(private.json()["is_sample"])
        private_id = private.json()["id"]
        creator_creations = self.creator.get("/api/creations").json()
        self.assertIn(private_id, {item["id"] for item in creator_creations})
        private_listing = next(item for item in creator_creations if item["id"] == private_id)
        self.assertIs(type(private_listing["is_sample"]), bool)
        self.assertNotIn(private_id, {item["id"] for item in self.supporter.get("/api/creations").json()})

        media_bytes = self.one_pixel_png()
        media_upload = self.creator.post(
            f"/api/creations/{private_id}/media",
            files={"file": ("timescale-evidence.png", media_bytes, "image/png")},
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(media_upload.status_code, 201, media_upload.text)
        media_item = media_upload.json()
        self.assertEqual(self.creator.get(media_item["url"]).content, media_bytes)
        self.assertEqual(self.supporter.get(media_item["url"]).status_code, 404)
        with self.database_module.ENGINE.connect() as connection:
            usage = connection.execute(
                text("SELECT used_bytes,file_count FROM media_storage_usage WHERE user_id=:user_id"),
                {"user_id": self.creator.get("/api/auth/status").json()["user"]["id"]},
            ).mappings().one()
        self.assertEqual(usage["used_bytes"], len(media_bytes))
        self.assertEqual(usage["file_count"], 1)

        evidence = self.creator.post(
            f"/api/creations/{private_id}/evidence",
            json={
                "evidence_type": "field_note",
                "title": "Private integration evidence",
                "detail": "Evidence remains private unless its owner chooses to share it.",
                "visibility": "private",
            },
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(evidence.status_code, 201, evidence.text)
        self.assertEqual(
            self.supporter.get(f"/api/creations/{private_id}/evidence").status_code,
            404,
        )

        public = self.creator.post(
            "/api/creations",
            json={
                "title": "Public Timescale integration record",
                "creator": "Timescale smoke creator",
                "domain": "Water",
                "entity_kind": "Collective",
                "summary": "A public integration record explicitly shared for database verification.",
                "tags": ["database", "unpublished local data"],
                "public": True,
            },
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(public.status_code, 201, public.text)
        public_id = public.json()["id"]

        supporter_public_work = self.supporter.post(
            "/api/creations",
            json={
                "title": "Supporter public integration note",
                "creator": "Timescale supporter",
                "domain": "Learning",
                "entity_kind": "Person",
                "summary": "A public note used to verify topic-based co-creator discovery.",
                "tags": ["database"],
                "public": True,
            },
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(supporter_public_work.status_code, 201, supporter_public_work.text)
        supporter_private_work = self.supporter.post(
            "/api/creations",
            json={
                "title": "Supporter private integration draft",
                "creator": "Timescale supporter",
                "domain": "Learning",
                "entity_kind": "Person",
                "summary": "A private note used to verify unpublished tags stay out of suggestions.",
                "tags": ["unpublished local data"],
                "public": False,
            },
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(supporter_private_work.status_code, 201, supporter_private_work.text)
        co_creators = self.supporter.get("/api/connections")
        self.assertEqual(co_creators.status_code, 200, co_creators.text)
        creator_candidate = next(item for item in co_creators.json() if item["name"] == "Timescale smoke creator")
        self.assertEqual(creator_candidate["resonance"], {"formula": "L0.3", "communicates": True})
        self.assertEqual(creator_candidate["shared_topics"], ["database"])
        self.assertNotIn("unpublished local data", co_creators.text)

        witness = self.supporter.post(
            f"/api/creations/{public_id}/witness",
            json={"note": "Observed during the Timescale integration run."},
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(witness.status_code, 201, witness.text)
        self.assertEqual(witness.json()["creation"]["witnesses"], 1)

        support_payload = {
            "amount_cents": 1250,
            "currency": "USD",
            "idempotency_key": "timescale-" + suffix,
        }
        support = self.supporter.post(
            f"/api/creations/{public_id}/support",
            json=support_payload,
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(support.status_code, 201, support.text)
        self.assertFalse(support.json()["payment_processed"])
        repeated = self.supporter.post(
            f"/api/creations/{public_id}/support",
            json=support_payload,
            headers=self.write_headers(self.supporter),
        )
        self.assertEqual(repeated.json()["id"], support.json()["id"])

        public_integrity = self.supporter.get(f"/api/creations/{public_id}/integrity")
        self.assertEqual(public_integrity.status_code, 200, public_integrity.text)
        self.assertEqual(public_integrity.json()["scope"], "public")
        self.assertEqual(public_integrity.json()["status"], "consistent")
        self.assertEqual(len(public_integrity.json()["events"]), 2)
        self.assertTrue(all(row["matches"] for row in public_integrity.json()["events"]))
        self.assertNotIn("support.intent_created", public_integrity.text)
        owner_integrity = self.creator.get(f"/api/creations/{public_id}/integrity")
        self.assertEqual(owner_integrity.status_code, 200, owner_integrity.text)
        self.assertEqual(owner_integrity.json()["scope"], "owner")
        self.assertEqual(len(owner_integrity.json()["events"]), 3)

        formula = self.creator.post(
            "/api/protocol/calculate",
            json={
                "formula": "trajectory_anomaly",
                "inputs": {
                    "actual": [0.9, 0.1],
                    "expected": [0.1, 0.9],
                    "baseline_mean": 0.1,
                    "baseline_stddev": 0.1,
                },
            },
            headers=self.write_headers(self.creator),
        )
        self.assertEqual(formula.status_code, 200, formula.text)
        self.assertEqual(formula.json()["status"], "research_candidate")
        self.assertFalse(formula.json()["result"]["genesis_invalidated"])

        timeline = self.creator.get("/api/world/timeline")
        self.assertEqual(timeline.status_code, 200, timeline.text)
        self.assertEqual(timeline.json()["database"], "timescaledb")
        self.assertTrue(timeline.json()["buckets"])
        for bucket in timeline.json()["buckets"]:
            self.assertRegex(bucket["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertTrue(self.creator.get("/api/privacy/export").json()["creations"])
        self.assertTrue(self.creator.get("/api/audit/verify").json()["valid"])

        recovered_password = "recovered Timescale password " + suffix
        recovered = self.creator.post(
            "/api/auth/recover",
            json={
                "username": f"timescale_creator_{suffix}",
                "recovery_code": creator_recovery_code,
                "new_password": recovered_password,
            },
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(recovered.status_code, 200, recovered.text)
        self.assertTrue(self.creator.get("/api/auth/status").json()["authenticated"])
        reused_code = self.creator.post(
            "/api/auth/recover",
            json={
                "username": f"timescale_creator_{suffix}",
                "recovery_code": creator_recovery_code,
                "new_password": "another recovered password " + suffix,
            },
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(reused_code.status_code, 401, reused_code.text)

        for client, account_password in ((self.supporter, password), (self.creator, recovered_password)):
            deleted = client.request(
                "DELETE",
                "/api/auth/account",
                json={"current_password": account_password},
                headers=self.write_headers(client),
            )
            self.assertEqual(deleted.status_code, 200, deleted.text)
            self.assertFalse(client.get("/api/auth/status").json()["authenticated"])

    def test_concurrent_distributed_login_attempts_respect_account_budget(self) -> None:
        suffix = uuid.uuid4().hex[:12]
        username = f"distributed_rate_test_{suffix}"
        user_id = f"rate-test-{suffix}"
        account_hash = self.main_module.account_attempt_key(username)
        with self.database_module.ENGINE.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users(id,username,password_salt,password_hash,role,created_at) "
                    "VALUES(:id,:username,:salt,:digest,'member',:created_at)"
                ),
                {
                    "id": user_id,
                    "username": username,
                    "salt": "00" * 16,
                    "digest": "00" * 32,
                    "created_at": self.main_module.utc_now(),
                },
            )

        clients = [
            TestClient(self.main_module.app, client=(f"198.51.100.{index}", 47000 + index))
            for index in range(1, 9)
        ]
        try:
            with patch.object(self.main_module, "MAX_FAILED_LOGINS_PER_ACCOUNT", 2), patch.object(
                self.main_module, "MAX_FAILED_LOGINS_PER_IP", 100
            ), patch.object(
                self.main_module,
                "PASSWORD_WORK_SLOTS",
                threading.BoundedSemaphore(len(clients)),
            ), patch.object(self.main_module, "password_matches", return_value=False):
                def attempt(index: int) -> int:
                    response = clients[index].post(
                        "/api/auth/login",
                        json={"username": username, "password": "incorrect"},
                        headers={"Origin": "http://testserver"},
                    )
                    return response.status_code

                with ThreadPoolExecutor(max_workers=len(clients)) as executor:
                    statuses = list(executor.map(attempt, range(len(clients))))

            self.assertEqual(statuses.count(401), 2, statuses)
            self.assertEqual(statuses.count(429), len(clients) - 2, statuses)
            with self.database_module.ENGINE.connect() as connection:
                reserved_failures = connection.execute(
                    text(
                        "SELECT COUNT(*) FROM login_attempts "
                        "WHERE ip_hash=:account_hash AND succeeded=0"
                    ),
                    {"account_hash": account_hash},
                ).scalar_one()
            self.assertEqual(reserved_failures, 2)
        finally:
            for client in clients:
                client.close()
            with self.database_module.ENGINE.begin() as connection:
                connection.execute(
                    text("DELETE FROM login_attempts WHERE ip_hash=:account_hash"),
                    {"account_hash": account_hash},
                )
                connection.execute(text("DELETE FROM users WHERE id=:user_id"), {"user_id": user_id})

    def test_research_registry_runs_with_restricted_timescale_role(self) -> None:
        suffix = uuid.uuid4().hex[:12]
        password = "research timescale password " + uuid.uuid4().hex
        author_name = f"research_author_{suffix}"
        reporter_name = f"research_reporter_{suffix}"
        visitor = TestClient(self.main_module.app)
        visitor.__enter__()
        try:
            with self.database_module.ENGINE.connect() as connection:
                grants = connection.execute(
                    text("""SELECT
                        has_table_privilege(current_user,'public.research_claims','SELECT') AND
                        has_table_privilege(current_user,'public.research_claims','INSERT') AND
                        has_table_privilege(current_user,'public.research_claims','UPDATE') AND
                        has_table_privilege(current_user,'public.research_claims','DELETE') AND
                        has_table_privilege(current_user,'public.research_evidence','SELECT') AND
                        has_table_privilege(current_user,'public.research_evidence','INSERT') AND
                        has_table_privilege(current_user,'public.research_evidence','UPDATE') AND
                        has_table_privilege(current_user,'public.research_evidence','DELETE')""")
                ).scalar_one()
                owners = {
                    row["tablename"]: row["owner"]
                    for row in connection.execute(
                        text("SELECT tablename,tableowner AS owner FROM pg_tables WHERE schemaname='public' AND tablename IN ('research_claims','research_evidence')")
                    ).mappings()
                }
            self.assertTrue(grants, "The restricted app role needs DML access to the registry tables.")
            self.assertEqual(owners, {"research_claims": "postgres", "research_evidence": "postgres"})

            for client, username in ((self.creator, author_name), (self.supporter, reporter_name)):
                registered = client.post(
                    "/api/auth/register",
                    json={"username": username, "password": password},
                    headers={"Origin": "http://testserver"},
                )
                self.assertEqual(registered.status_code, 201, registered.text)

            claim_payload = {
                "title": "Held-out actor clusters meet the audit threshold",
                "domain": "Entity resolution",
                "claim_statement": "Known unified actors are grouped above the documented audit threshold on held-out data.",
                "method": "Pre-register the matching rules and compare them with an independently documented held-out actor set.",
                "falsification_criteria": "The claim is contradicted if fewer than 95 percent of held-out actors are correctly grouped.",
            }
            created = self.creator.post(
                "/api/research/claims", json=claim_payload, headers=self.write_headers(self.creator)
            )
            self.assertEqual(created.status_code, 201, created.text)
            claim_id = created.json()["id"]
            self.assertEqual(created.json()["visibility"], "private")
            self.assertEqual(self.supporter.get("/api/research/claims").json(), [])

            published = self.creator.post(
                f"/api/research/claims/{claim_id}/publish", headers=self.write_headers(self.creator)
            )
            self.assertEqual(published.status_code, 200, published.text)
            evidence = self.supporter.post(
                f"/api/research/claims/{claim_id}/evidence",
                json={
                    "evidence_type": "replication",
                    "reported_outcome": "inconclusive",
                    "title": "Independent replication attempt",
                    "detail": "The replication is incomplete and cannot yet support or refute the stated claim.",
                },
                headers=self.write_headers(self.supporter),
            )
            self.assertEqual(evidence.status_code, 201, evidence.text)
            self.assertEqual(evidence.json()["visibility"], "private")
            self.assertEqual(visitor.get(f"/api/research/claims/{claim_id}").json()["evidence"], [])
            self.assertEqual(self.creator.get(f"/api/research/claims/{claim_id}").json()["evidence"], [])

            report_id = evidence.json()["id"]
            self.assertEqual(
                self.supporter.post(
                    f"/api/research/evidence/{report_id}/publish", headers=self.write_headers(self.supporter)
                ).status_code,
                200,
            )
            public_report = visitor.get(f"/api/research/claims/{claim_id}").json()["evidence"]
            self.assertEqual(len(public_report), 1)
            self.assertEqual(public_report[0]["reported_outcome"], "inconclusive")
            self.assertEqual(len(public_report[0]["provenance_hash"]), 64)
            self.assertFalse(public_report[0]["can_withdraw"])

            owner_export = self.creator.get("/api/privacy/export").json()
            reporter_export = self.supporter.get("/api/privacy/export").json()
            self.assertEqual([row["id"] for row in owner_export["research_claims"]], [claim_id])
            self.assertEqual([row["id"] for row in reporter_export["research_evidence"]], [report_id])
        finally:
            for client in (self.supporter, self.creator):
                status = client.get("/api/auth/status").json()
                if status["authenticated"]:
                    client.request(
                        "DELETE",
                        "/api/auth/account",
                        json={"current_password": password},
                        headers=self.write_headers(client),
                    )
            visitor.__exit__(None, None, None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
