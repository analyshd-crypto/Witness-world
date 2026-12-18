"""Database wiring for local SQLite development and TimescaleDB deployments.

TimescaleDB is the target time-series event store. The compatibility wrapper
keeps the current synchronous FastAPI repository queries usable; local preview
uses SQLite, while a Timescale deployment uses SQLAlchemy and psycopg 3.
"""

from __future__ import annotations

import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Float,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    func,
    text,
)
from sqlalchemy.engine import Connection, Engine, Result


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("TRION_DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.getenv("TRION_DB_PATH", DATA_DIR / "trion.sqlite3"))
RAW_DATABASE_URL = os.getenv("TRION_DATABASE_URL", "").strip()


def _make_engine() -> Engine | None:
    if not RAW_DATABASE_URL:
        return None
    url = RAW_DATABASE_URL
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10, pool_recycle=1800)


ENGINE = _make_engine()
IS_TIMESCALE = ENGINE is not None and ENGINE.dialect.name == "postgresql"
DATABASE_KIND = "timescaledb" if IS_TIMESCALE else "sqlite_local"
MEDIA_BACKUP_LOCK_CLASS = 1414676815
MEDIA_BACKUP_LOCK_OBJECT = 1


class ResultAdapter:
    """Expose mapping rows to the current API's SQLite-shaped query code."""

    def __init__(self, result: Result[Any]):
        self._result = result
        self.rowcount = result.rowcount

    def fetchone(self) -> dict[str, Any] | None:
        row = self._result.mappings().first()
        return dict(row) if row is not None else None

    def fetchall(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._result.mappings().all()]


class TimescaleConnection:
    """Translate positional SQLite-style binds into named SQLAlchemy binds."""

    def __init__(self, connection: Connection):
        self._connection = connection

    @staticmethod
    def _bind(statement: str, parameters: Any) -> tuple[str, dict[str, Any]]:
        if parameters is None:
            return statement, {}
        if isinstance(parameters, Mapping):
            return statement, dict(parameters)
        if not isinstance(parameters, Sequence) or isinstance(parameters, (str, bytes, bytearray)):
            raise TypeError("Database parameters must be a mapping or a positional sequence.")
        parts = statement.split("?")
        if len(parts) - 1 != len(parameters):
            raise ValueError("SQL placeholder count does not match the parameter count.")
        bind_values: dict[str, Any] = {}
        rendered = parts[0]
        for index, value in enumerate(parameters):
            key = f"p{index}"
            rendered += f":{key}" + parts[index + 1]
            bind_values[key] = value
        return rendered, bind_values

    def execute(self, statement: str, parameters: Any = None) -> ResultAdapter:
        statement, parameters = self._bind(statement, parameters)
        statement = re.sub(r"\s+COLLATE\s+NOCASE\b", "", statement, flags=re.IGNORECASE)
        return ResultAdapter(self._connection.execute(text(statement), parameters))


@contextmanager
def db() -> Iterator[sqlite3.Connection | TimescaleConnection]:
    if ENGINE is not None:
        with ENGINE.begin() as connection:
            yield TimescaleConnection(connection)
        return

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@contextmanager
def media_storage_write_lock() -> Iterator[None]:
    """Coordinate file-plus-row writes with a database/media backup snapshot."""
    if not IS_TIMESCALE or ENGINE is None:
        yield
        return
    with ENGINE.begin() as connection:
        connection.exec_driver_sql(
            "SELECT pg_advisory_xact_lock_shared(1414676815, 1)"
        )
        yield


metadata = MetaData()

users = Table(
    "users", metadata,
    Column("id", String(80), primary_key=True),
    Column("username", String(80), nullable=False),
    Column("password_salt", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("role", String(24), nullable=False, server_default="member"),
    Column("created_at", Text, nullable=False),
    Column("email", String(254)),
    Column("email_verified_at", Text),
)
Index("ux_users_username_normalized", func.lower(users.c.username), unique=True)
Index("ux_users_email_normalized", func.lower(users.c.email), unique=True, sqlite_where=users.c.email.is_not(None), postgresql_where=users.c.email.is_not(None))

email_verification_tokens = Table(
    "email_verification_tokens", metadata,
    Column("id", String(80), primary_key=True),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("created_at", Text, nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("consumed_at", Text),
)
Index("ix_email_verification_user_time", email_verification_tokens.c.user_id, email_verification_tokens.c.created_at.desc())
Index("ix_email_verification_expiry", email_verification_tokens.c.expires_at)

entities = Table(
    "entities", metadata,
    Column("id", String(100), primary_key=True),
    Column("beo_id", String(100), nullable=False, index=True),
    Column("display_name", String(120), nullable=False),
    Column("entity_kind", String(40), nullable=False),
    Column("location", String(120), nullable=False, server_default=""),
    Column("visibility", String(16), nullable=False, server_default="public"),
    Column("owner_id", String(80), ForeignKey("users.id", ondelete="CASCADE")),
    Column("is_profile", Integer, nullable=False, server_default="0"),
    Column("created_at", Text, nullable=False),
    CheckConstraint("visibility IN ('public','unlisted','private')", name="ck_entities_visibility"),
    CheckConstraint("is_profile IN (0,1)", name="ck_entities_profile_flag"),
)
Index("ux_entities_one_account_profile", entities.c.owner_id, unique=True, postgresql_where=entities.c.is_profile == 1)

creations = Table(
    "creations", metadata,
    Column("id", String(100), primary_key=True),
    Column("beo_id", String(100), nullable=False, index=True),
    Column("entity_id", String(100), ForeignKey("entities.id", ondelete="CASCADE")),
    Column("title", String(110), nullable=False),
    Column("creator", String(120), nullable=False),
    Column("location", String(120), nullable=False, server_default=""),
    Column("domain", String(60), nullable=False),
    Column("entity_kind", String(40), nullable=False),
    Column("summary", Text, nullable=False),
    Column("archetype", String(60), nullable=False, server_default="Awaiting evidence"),
    Column("depth", Integer),
    Column("coherence", Float),
    Column("evidence_count", Integer, nullable=False, server_default="0"),
    Column("witnesses", Integer, nullable=False, server_default="0"),
    Column("witnessed_cents", Integer, nullable=False, server_default="0"),
    Column("accent", String(24), nullable=False, server_default="mint"),
    Column("glyph", String(12), nullable=False, server_default="✳"),
    Column("created_at", Text, nullable=False),
    Column("tags_json", Text, nullable=False, server_default="[]"),
    Column("is_sample", Integer, nullable=False, server_default="0"),
    Column("author_id", String(80), ForeignKey("users.id", ondelete="SET NULL")),
    Column("visibility", String(16), nullable=False, server_default="public"),
    Column("consent_at", Text),
    CheckConstraint("visibility IN ('public','unlisted','private')", name="ck_creations_visibility"),
)
Index("ix_creations_visibility_created", creations.c.visibility, creations.c.created_at)

sessions = Table(
    "sessions", metadata,
    Column("session_hash", String(128), primary_key=True),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("csrf_token", String(128), nullable=False),
    Column("created_at", Float, nullable=False),
    Column("expires_at", Float, nullable=False),
)
Index("ix_sessions_expiry", sessions.c.expires_at)

account_recovery_codes = Table(
    "account_recovery_codes", metadata,
    Column("id", String(100), primary_key=True),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("code_salt", String(64), nullable=False),
    Column("code_hash", String(64), nullable=False),
    Column("created_at", Text, nullable=False),
    Column("used_at", Text),
)
Index("ix_account_recovery_user_used", account_recovery_codes.c.user_id, account_recovery_codes.c.used_at)

login_attempts = Table(
    "login_attempts", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("ip_hash", String(64), nullable=False),
    Column("attempt_key", String(100), nullable=False, unique=True),
    Column("attempted_at", Float, nullable=False),
    Column("succeeded", Integer, nullable=False, server_default="0"),
)
Index("ix_login_attempts_ip_time", login_attempts.c.ip_hash, login_attempts.c.attempted_at)

audit_log = Table(
    "audit_log", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("user_id", String(80)),
    Column("event_type", String(80), nullable=False),
    Column("payload_hash", String(64), nullable=False),
    Column("previous_hash", String(64), nullable=False),
    Column("entry_hash", String(64), nullable=False),
    Column("created_at", Text, nullable=False),
)

witness_events = Table(
    "witness_events", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("created_at", DateTime(timezone=True), primary_key=True),
    Column("creation_id", String(100), ForeignKey("creations.id", ondelete="CASCADE"), nullable=False),
    Column("amount_cents", Integer, nullable=False, server_default="0"),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE")),
    Column("event_type", String(32), nullable=False, server_default="witness"),
    Column("note", Text),
    Column("payload_hash", String(64)),
    Column("protocol_version", String(24), nullable=False, server_default="world-v1"),
    CheckConstraint("amount_cents BETWEEN 0 AND 100000", name="ck_witness_amount_cents"),
)

world_events = Table(
    "world_events", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("occurred_at", DateTime(timezone=True), primary_key=True),
    Column("aggregate_type", String(32), nullable=False),
    Column("aggregate_id", String(100), nullable=False),
    Column("actor_id", String(80)),
    Column("event_type", String(48), nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("event_hash", String(64), nullable=False),
    Column("is_public", Boolean, nullable=False, server_default="false"),
    Column("protocol_version", String(24), nullable=False, server_default="world-v1"),
)
Index("ix_world_events_aggregate_time", world_events.c.aggregate_id, world_events.c.occurred_at.desc())
Index("ix_world_events_actor_time", world_events.c.actor_id, world_events.c.occurred_at.desc())

witness_relations = Table(
    "witness_relations", metadata,
    Column("id", String(100), primary_key=True),
    Column("creation_id", String(100), ForeignKey("creations.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("created_at", Text, nullable=False),
    UniqueConstraint("creation_id", "user_id", name="uq_witness_relation_actor_creation"),
)

creation_evidence = Table(
    "creation_evidence", metadata,
    Column("id", String(100), primary_key=True),
    Column("creation_id", String(100), ForeignKey("creations.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("evidence_type", String(32), nullable=False),
    Column("title", String(140), nullable=False),
    Column("detail", Text, nullable=False),
    Column("source_uri", String(1000)),
    Column("visibility", String(16), nullable=False, server_default="public"),
    Column("provenance_hash", String(64), nullable=False),
    Column("created_at", Text, nullable=False),
    CheckConstraint("visibility IN ('public','unlisted','private')", name="ck_evidence_visibility"),
)

creation_comments = Table(
    "creation_comments", metadata,
    Column("id", String(100), primary_key=True),
    Column("creation_id", String(100), ForeignKey("creations.id", ondelete="CASCADE"), nullable=False),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("body", Text, nullable=False),
    Column("created_at", Text, nullable=False),
)
Index("ix_creation_comments_creation_time", creation_comments.c.creation_id, creation_comments.c.created_at.desc())

research_claims = Table(
    "research_claims", metadata,
    Column("id", String(100), primary_key=True),
    Column("author_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("title", String(160), nullable=False),
    Column("domain", String(80), nullable=False),
    Column("claim_statement", Text, nullable=False),
    Column("method", Text, nullable=False),
    Column("falsification_criteria", Text, nullable=False),
    Column("visibility", String(16), nullable=False, server_default="private"),
    Column("status", String(16), nullable=False, server_default="open"),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    Column("published_at", Text),
    CheckConstraint("visibility IN ('public','private')", name="ck_research_claim_visibility"),
    CheckConstraint("status IN ('open','paused','archived')", name="ck_research_claim_status"),
)
Index("ix_research_claim_visibility_created", research_claims.c.visibility, research_claims.c.created_at.desc())
Index("ix_research_claim_author_created", research_claims.c.author_id, research_claims.c.created_at.desc())

research_evidence = Table(
    "research_evidence", metadata,
    Column("id", String(100), primary_key=True),
    Column("claim_id", String(100), ForeignKey("research_claims.id", ondelete="CASCADE"), nullable=False),
    Column("submitted_by", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("evidence_type", String(24), nullable=False),
    Column("reported_outcome", String(24), nullable=False),
    Column("title", String(160), nullable=False),
    Column("detail", Text, nullable=False),
    Column("source_uri", String(1000)),
    Column("visibility", String(16), nullable=False, server_default="private"),
    Column("provenance_hash", String(64), nullable=False),
    Column("created_at", Text, nullable=False),
    CheckConstraint("evidence_type IN ('observation','dataset','analysis','replication','source','other')", name="ck_research_evidence_type"),
    CheckConstraint("reported_outcome IN ('reported_supports','reported_refutes','inconclusive','not_assessed')", name="ck_research_evidence_outcome"),
    CheckConstraint("visibility IN ('public','private')", name="ck_research_evidence_visibility"),
)
Index("ix_research_evidence_claim_time", research_evidence.c.claim_id, research_evidence.c.created_at.desc())
Index("ix_research_evidence_submitter_time", research_evidence.c.submitted_by, research_evidence.c.created_at.desc())

# Raw, explicitly configured EVM observations. These records stay separate from
# Witness World claims, witness counts, formula outputs, and product decisions.
evm_chain_state = Table(
    "evm_chain_state", metadata,
    Column("chain_id", BigInteger, primary_key=True),
    Column("genesis_hash", String(66), nullable=False),
    Column("start_block", BigInteger, nullable=False),
    Column("next_block", BigInteger, nullable=False),
    Column("finalized_block", BigInteger, nullable=False, server_default="-1"),
    Column("status", String(24), nullable=False, server_default="starting"),
    Column("last_success_at", Text),
    Column("last_error_code", String(48)),
    Column("updated_at", Text, nullable=False),
)

evm_blocks = Table(
    "evm_blocks", metadata,
    Column("chain_id", BigInteger, primary_key=True),
    Column("block_number", BigInteger, primary_key=True),
    Column("block_hash", String(66), nullable=False),
    Column("parent_hash", String(66), nullable=False),
    Column("block_timestamp", DateTime(timezone=True), nullable=False),
    UniqueConstraint("chain_id", "block_hash", name="uq_evm_chain_block_hash"),
)
Index("ix_evm_blocks_time", evm_blocks.c.chain_id, evm_blocks.c.block_timestamp.desc())

evm_reorgs = Table(
    "evm_reorgs", metadata,
    Column("id", String(80), primary_key=True),
    Column("chain_id", BigInteger, nullable=False),
    Column("detected_at", DateTime(timezone=True), nullable=False),
    Column("orphan_from_block", BigInteger, nullable=False),
    Column("orphan_to_block", BigInteger, nullable=False),
    Column("common_ancestor", BigInteger, nullable=False),
    Column("old_tip_hash", String(66), nullable=False),
    Column("new_tip_hash", String(66), nullable=False),
)
Index("ix_evm_reorgs_chain_time", evm_reorgs.c.chain_id, evm_reorgs.c.detected_at.desc())

evm_logs = Table(
    "evm_logs", metadata,
    Column("chain_id", BigInteger, primary_key=True),
    Column("transaction_hash", String(66), primary_key=True),
    Column("log_index", BigInteger, primary_key=True),
    Column("block_timestamp", DateTime(timezone=True), primary_key=True),
    Column("block_number", BigInteger, nullable=False),
    Column("block_hash", String(66), nullable=False),
    Column("transaction_index", BigInteger, nullable=False),
    Column("address", String(42), nullable=False),
    Column("topics_json", Text, nullable=False),
    Column("data_hex", Text, nullable=False),
)
Index("ix_evm_logs_address_block", evm_logs.c.chain_id, evm_logs.c.address, evm_logs.c.block_number.desc())
Index("ix_evm_logs_block_hash", evm_logs.c.chain_id, evm_logs.c.block_hash)
Index("ix_evm_logs_chain_block_cursor", evm_logs.c.chain_id, evm_logs.c.block_number.desc(), evm_logs.c.transaction_index.desc(), evm_logs.c.log_index.desc())

creation_media = Table(
    "creation_media", metadata,
    Column("id", String(100), primary_key=True),
    Column("creation_id", String(100), ForeignKey("creations.id", ondelete="CASCADE"), nullable=False),
    Column("uploaded_by", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("storage_key", String(100), nullable=False, unique=True),
    Column("original_name", String(120), nullable=False),
    Column("media_type", String(16), nullable=False),
    Column("mime_type", String(64), nullable=False),
    Column("byte_size", BigInteger, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("created_at", Text, nullable=False),
    CheckConstraint("media_type IN ('image','video')", name="ck_creation_media_type"),
    CheckConstraint("byte_size BETWEEN 1 AND 20971520", name="ck_creation_media_size"),
)
Index("ix_creation_media_creation_time", creation_media.c.creation_id, creation_media.c.created_at.desc())

media_storage_usage = Table(
    "media_storage_usage", metadata,
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("used_bytes", BigInteger, nullable=False, server_default="0"),
    Column("reserved_bytes", BigInteger, nullable=False, server_default="0"),
    Column("file_count", Integer, nullable=False, server_default="0"),
    Column("reserved_files", Integer, nullable=False, server_default="0"),
    CheckConstraint("used_bytes >= 0 AND reserved_bytes >= 0", name="ck_media_usage_bytes_nonnegative"),
    CheckConstraint("file_count >= 0 AND reserved_files >= 0", name="ck_media_usage_files_nonnegative"),
)

connection_requests = Table(
    "connection_requests", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("partner_id", String(100), nullable=False),
    Column("created_at", Text, nullable=False),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE")),
    Column("status", String(16), nullable=False, server_default="pending"),
    Column("responded_at", Text),
    CheckConstraint("status IN ('pending','accepted','declined')", name="ck_connection_request_status"),
    UniqueConstraint("partner_id", "user_id", name="uq_connection_actor_target"),
)

formula_runs = Table(
    "formula_runs", metadata,
    Column("id", String(100), primary_key=True),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("formula", String(100), nullable=False),
    Column("inputs_json", Text, nullable=False),
    Column("outputs_json", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("record_hash", String(64), nullable=False),
)

derived_signals = Table(
    "derived_signals", metadata,
    Column("id", String(100), primary_key=True),
    Column("creation_id", String(100), ForeignKey("creations.id", ondelete="CASCADE"), nullable=False),
    Column("entity_id", String(100), ForeignKey("entities.id", ondelete="CASCADE"), nullable=False),
    Column("formula", String(100), nullable=False),
    Column("protocol_version", String(24), nullable=False),
    Column("inputs_json", Text, nullable=False),
    Column("outputs_json", Text, nullable=False),
    Column("status", String(32), nullable=False, server_default="research_candidate"),
    Column("created_at", Text, nullable=False),
)

funding_intents = Table(
    "funding_intents", metadata,
    Column("id", String(100), primary_key=True),
    Column("creation_id", String(100), ForeignKey("creations.id", ondelete="CASCADE"), nullable=False),
    Column("supporter_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("amount_cents", Integer, nullable=False),
    Column("currency", String(3), nullable=False, server_default="USD"),
    Column("status", String(32), nullable=False, server_default="awaiting_payment_provider"),
    Column("provider", String(32), nullable=False, server_default="unconfigured"),
    Column("provider_reference", String(100), unique=True),
    Column("checkout_url", Text),
    Column("checkout_started_at", Text),
    Column("provider_transaction_id", String(80), unique=True),
    Column("provider_fee_cents", Integer),
    Column("settled_at", Text),
    Column("idempotency_key", String(100), nullable=False),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    CheckConstraint("amount_cents BETWEEN 1 AND 10000000", name="ck_funding_intent_amount"),
    UniqueConstraint("supporter_id", "idempotency_key", name="uq_funding_supporter_idempotency"),
)

commons_ledger = Table(
    "commons_ledger", metadata,
    Column("id", String(100), primary_key=True),
    # Opaque IDs only: ledger history remains after account/creation erasure.
    Column("funding_intent_id", String(100)),
    Column("creation_id", String(100)),
    Column("currency", String(3), nullable=False),
    Column("gross_cents", Integer, nullable=False),
    Column("creator_cents", Integer, nullable=False),
    Column("commons_cents", Integer, nullable=False),
    Column("provider_transaction_id", String(80), unique=True),
    Column("provider_fee_cents", Integer, nullable=False, server_default="0"),
    Column("creator_funding_cents", Integer, nullable=False),
    Column("infrastructure_cents", Integer, nullable=False),
    Column("negative_space_cents", Integer, nullable=False),
    Column("falsifiability_cents", Integer, nullable=False),
    Column("policy_version", String(24), nullable=False),
    Column("created_at", Text, nullable=False),
    CheckConstraint("gross_cents = creator_cents + commons_cents", name="ck_ledger_gross_conservation"),
    CheckConstraint("commons_cents = creator_funding_cents + infrastructure_cents + negative_space_cents + falsifiability_cents", name="ck_ledger_commons_conservation"),
    UniqueConstraint("funding_intent_id", name="uq_ledger_one_settlement_per_intent"),
)

payment_accounts = Table(
    "payment_accounts", metadata,
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("provider", String(32), nullable=False, server_default="paystack"),
    Column("subaccount_code", String(100), unique=True),
    Column("currency", String(3), nullable=False),
    Column("account_last4", String(4), nullable=False, server_default=""),
    Column("status", String(16), nullable=False),
    Column("creation_started_at", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    CheckConstraint("status IN ('creating','ready')", name="ck_payment_account_status"),
)

payment_provider_events = Table(
    "payment_provider_events", metadata,
    Column("id", String(100), primary_key=True),
    Column("provider_event_id", String(160), nullable=False, unique=True),
    Column("event_type", String(48), nullable=False),
    Column("funding_intent_id", String(100)),
    Column("provider_transaction_id", String(80)),
    Column("payload_hash", String(64), nullable=False),
    Column("created_at", Text, nullable=False),
)

notifications = Table(
    "notifications", metadata,
    Column("id", String(100), primary_key=True),
    Column("user_id", String(80), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("event_type", String(32), nullable=False),
    Column("actor_id", String(80)),
    Column("creation_id", String(100)),
    Column("payload_json", Text, nullable=False, server_default="{}"),
    Column("is_read", Integer, nullable=False, server_default="0"),
    Column("created_at", Text, nullable=False),
)

# ---------------------------------------------------------------------------
# Institutional protocol store: Akashic Index, BEO snapshots, Genomic Keys,
# validator attestations, and USSD sessions/accounts.
# These tables are additive. Append-only tables are protected by database
# triggers, and the application role receives only the privileges it needs.
# ---------------------------------------------------------------------------

akashic_entries = Table(
    "akashic_entries", metadata,
    Column("sequence", BigInteger, primary_key=True),
    Column("beo_id", String(100), nullable=False),
    Column("kind", String(64), nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("payload_hash", String(64), nullable=False),
    Column("sense", String(64), nullable=False),
    Column("antisense", String(64), nullable=False),
    Column("information_gain", Float, nullable=False),
    Column("entropy_cost", Float, nullable=False),
    Column("depth_delta", Float, nullable=False),
    Column("occurred_at", Text, nullable=False),
    Column("actor_id", String(80)),
    Column("is_public", Boolean, nullable=False, server_default="false"),
    Column("protocol_version", String(24), nullable=False, server_default="akashic-v1"),
    Column("previous_hash", String(64), nullable=False),
    Column("entry_hash", String(64), nullable=False),
    Column("chain_hash", String(64), nullable=False),
)
Index("ix_akashic_beo_sequence", akashic_entries.c.beo_id, akashic_entries.c.sequence.desc())
Index("ix_akashic_occurred", akashic_entries.c.occurred_at.desc())
Index("ix_akashic_actor", akashic_entries.c.actor_id)

akashic_checkpoints = Table(
    "akashic_checkpoints", metadata,
    Column("id", String(80), primary_key=True),
    Column("scope", String(24), nullable=False),
    Column("scope_id", String(100), nullable=False),
    Column("start_sequence", BigInteger, nullable=False),
    Column("end_sequence", BigInteger, nullable=False),
    Column("entry_count", Integer, nullable=False),
    Column("root_hash", String(64), nullable=False),
    Column("head_hash", String(64), nullable=False),
    Column("created_at", Text, nullable=False),
    Column("signature", Text),
    Column("signer_key", String(64)),
)

beo_snapshots = Table(
    "beo_snapshots", metadata,
    Column("id", String(80), primary_key=True),
    Column("beo_id", String(100), nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("depth_accounting", Float, nullable=False, server_default="0"),
    Column("depth_integral", Float),
    Column("coherence", Float),
    Column("entropy", Float),
    Column("love_score", Float),
    Column("negative_space", Float),
    Column("archetype", String(60)),
    Column("brt_phase", String(40), nullable=False),
    Column("signal_type", String(32), nullable=False, server_default="SILENCE"),
    Column("genomic_signature", String(64)),
    Column("provenance_digest", String(64)),
    Column("reflexivity_flag", Boolean, nullable=False, server_default="false"),
    Column("availability_json", Text, nullable=False, server_default="{}"),
    Column("inputs_digest", String(64), nullable=False),
    Column("computed_at", Text, nullable=False),
    UniqueConstraint("beo_id", "sequence", name="uq_beo_snapshot_sequence"),
)
Index("ix_beo_snapshot_beo_sequence", beo_snapshots.c.beo_id, beo_snapshots.c.sequence.desc())

genomic_keys = Table(
    "genomic_keys", metadata,
    Column("beo_id", String(100), primary_key=True),
    Column("generation", Integer, primary_key=True),
    Column("key_digest", String(64), nullable=False),
    Column("previous_digest", String(64), nullable=False),
    Column("components_digest", String(64), nullable=False),
    Column("components_json", Text, nullable=False, server_default="{}"),
    Column("signature", String(128)),
    Column("created_at", Text, nullable=False),
)

security_assessments = Table(
    "security_assessments", metadata,
    Column("id", String(80), primary_key=True),
    Column("beo_id", String(100), nullable=False),
    Column("generation", Integer, nullable=False),
    Column("living_security", Float, nullable=False),
    Column("pqc_assessment", Float, nullable=False),
    Column("conventional_crypto", Float, nullable=False),
    Column("combined_score", Float, nullable=False),
    Column("inputs_digest", String(64), nullable=False),
    Column("created_at", Text, nullable=False),
)
Index("ix_security_assessment_beo_time", security_assessments.c.beo_id, security_assessments.c.created_at.desc())

validator_nodes = Table(
    "validator_nodes", metadata,
    Column("validator_id", String(80), primary_key=True),
    Column("owner_user_id", String(80), nullable=False),
    Column("public_key", String(64), nullable=False, unique=True),
    Column("display_name", String(120), nullable=False),
    Column("endpoint", String(200), nullable=False, server_default=""),
    Column("stake", Float, nullable=False, server_default="0"),
    Column("continent", String(40), nullable=False, server_default="unknown"),
    Column("region", String(80), nullable=False, server_default="unknown"),
    Column("jurisdiction", String(80), nullable=False, server_default="unknown"),
    Column("status", String(24), nullable=False, server_default="active"),
    Column("registered_at", Text, nullable=False),
    Column("last_attestation_at", Text),
    CheckConstraint("stake >= 0", name="ck_validator_stake"),
    CheckConstraint("status IN ('active','suspended','excluded')", name="ck_validator_status"),
)

validator_attestations = Table(
    "validator_attestations", metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("validator_id", String(80), nullable=False),
    Column("checkpoint_root", String(64), nullable=False),
    Column("signature", String(128), nullable=False),
    Column("signed_at", Text, nullable=False),
    Column("received_at", Text, nullable=False),
    UniqueConstraint("validator_id", "checkpoint_root", name="uq_validator_attestation_root"),
)
Index("ix_attestation_root", validator_attestations.c.checkpoint_root)

validator_incidents = Table(
    "validator_incidents", metadata,
    Column("id", String(80), primary_key=True),
    Column("validator_id", String(80), nullable=False),
    Column("condition", String(48), nullable=False),
    Column("slash_fraction", Float, nullable=False),
    Column("amount", Float, nullable=False),
    Column("evidence_json", Text, nullable=False, server_default="{}"),
    Column("status", String(24), nullable=False, server_default="pending_dispute"),
    Column("created_at", Text, nullable=False),
    Column("challenge_deadline", Text, nullable=False),
    Column("resolved_at", Text),
    CheckConstraint(
        "condition IN ('COORDINATED_ATTACK_CONFIRMED','SUSTAINED_LOW_ACCURACY',"
        "'HARDWARE_SECURITY_FAILURE','UPTIME_FAILURE','SYBIL_CLUSTER_CONFIRMED')",
        name="ck_validator_incident_condition",
    ),
    CheckConstraint("status IN ('pending_dispute','upheld','reversed')", name="ck_validator_incident_status"),
)

validator_disputes = Table(
    "validator_disputes", metadata,
    Column("id", String(80), primary_key=True),
    Column("incident_id", String(80), ForeignKey("validator_incidents.id", ondelete="CASCADE"), nullable=False),
    Column("validator_id", String(80), nullable=False),
    Column("bond", Float, nullable=False),
    Column("status", String(24), nullable=False, server_default="open"),
    Column("reviewer_json", Text, nullable=False, server_default="[]"),
    Column("created_at", Text, nullable=False),
    Column("resolved_at", Text),
    CheckConstraint("status IN ('open','upheld','rejected')", name="ck_validator_dispute_status"),
)

ussd_sessions = Table(
    "ussd_sessions", metadata,
    Column("id", String(80), primary_key=True),
    Column("phone_digest", String(64), nullable=False),
    Column("state", String(40), nullable=False),
    Column("data_json", Text, nullable=False, server_default="{}"),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    Column("expires_at", Float, nullable=False),
)
Index("ix_ussd_session_phone", ussd_sessions.c.phone_digest, ussd_sessions.c.updated_at.desc())

ussd_accounts = Table(
    "ussd_accounts", metadata,
    Column("id", String(80), primary_key=True),
    Column("phone_digest", String(64), nullable=False, unique=True),
    Column("beo_id", String(100), nullable=False, unique=True),
    Column("display_name", String(120), nullable=False),
    Column("entity_kind", String(40), nullable=False),
    Column("pin_salt", String(64), nullable=False),
    Column("pin_hash", String(128), nullable=False),
    Column("short_code", String(16), nullable=False, unique=True),
    Column("status", String(24), nullable=False, server_default="active"),
    Column("failed_attempts", Integer, nullable=False, server_default="0"),
    Column("locked_until", Float),
    Column("created_at", Text, nullable=False),
    Column("verified_at", Text),
    CheckConstraint("status IN ('active','locked','revoked')", name="ck_ussd_account_status"),
)

ussd_receipts = Table(
    "ussd_receipts", metadata,
    Column("id", String(80), primary_key=True),
    Column("account_id", String(80), nullable=False),
    Column("session_id", String(80), nullable=False),
    Column("action", String(48), nullable=False),
    Column("beo_id", String(100), nullable=False),
    Column("receipt_digest", String(64), nullable=False),
    Column("detail_json", Text, nullable=False, server_default="{}"),
    Column("created_at", Text, nullable=False),
)
Index("ix_ussd_receipt_account", ussd_receipts.c.account_id, ussd_receipts.c.created_at.desc())

ussd_callback_nonces = Table(
    "ussd_callback_nonces", metadata,
    Column("nonce", String(80), primary_key=True),
    Column("phone_digest", String(64), nullable=False),
    Column("received_at", Float, nullable=False),
    Column("expires_at", Float, nullable=False),
)
Index("ix_ussd_nonce_expiry", ussd_callback_nonces.c.expires_at)

beo_actions = Table(
    "beo_actions", metadata,
    Column("id", String(80), primary_key=True),
    Column("beo_id", String(100), nullable=False),
    Column("actor_id", String(80)),
    Column("creation_id", String(100)),
    Column("action_type", String(40), nullable=False),
    Column("title", String(140), nullable=False),
    Column("detail", Text, nullable=False, server_default=""),
    Column("source", String(24), nullable=False, server_default="web"),
    Column("features_json", Text, nullable=False),
    Column("information_gain", Float, nullable=False),
    Column("entropy_cost", Float, nullable=False),
    Column("depth_delta", Float, nullable=False),
    Column("love_score", Float),
    Column("negative_space", Float),
    Column("coherence", Float),
    Column("signal_type", String(32), nullable=False),
    Column("archetype", String(60)),
    Column("brt_phase", String(40), nullable=False),
    Column("moat_json", Text, nullable=False),
    Column("genomic_signature", String(64)),
    Column("occurred_at", Text, nullable=False),
    Column("is_public", Boolean, nullable=False, server_default="true"),
    Column("akashic_sequence", BigInteger),
)
Index("ix_beo_actions_beo_time", beo_actions.c.beo_id, beo_actions.c.occurred_at.desc())
Index("ix_beo_actions_public_time", beo_actions.c.is_public, beo_actions.c.occurred_at.desc())

beo_profiles = Table(
    "beo_profiles", metadata,
    Column("beo_id", String(100), primary_key=True),
    Column("sequence", Integer, nullable=False, server_default="0"),
    Column("depth", Float, nullable=False, server_default="0"),
    Column("coherence", Float),
    Column("love_score", Float),
    Column("negative_space", Float),
    Column("archetype", String(60)),
    Column("signal_type", String(32), nullable=False, server_default="SILENCE"),
    Column("brt_phase", String(40), nullable=False, server_default="NIGHT"),
    Column("moat_factor", Float, nullable=False, server_default="0"),
    Column("moat_multiplier", Float, nullable=False, server_default="1"),
    Column("action_count", Integer, nullable=False, server_default="0"),
    Column("funded_units", BigInteger, nullable=False, server_default="0"),
    Column("last_action_at", Text),
    Column("updated_at", Text, nullable=False),
)

beo_investments = Table(
    "beo_investments", metadata,
    Column("id", String(80), primary_key=True),
    Column("beo_id", String(100), nullable=False),
    Column("investor_id", String(80)),
    Column("creation_id", String(100)),
    Column("amount_units", BigInteger, nullable=False),
    Column("currency", String(8), nullable=False, server_default="WIT"),
    Column("status", String(32), nullable=False, server_default="recorded_local_accounting"),
    Column("creator_units", BigInteger, nullable=False),
    Column("commons_units", BigInteger, nullable=False),
    Column("creator_funding_units", BigInteger, nullable=False),
    Column("infrastructure_units", BigInteger, nullable=False),
    Column("negative_space_units", BigInteger, nullable=False),
    Column("falsifiability_units", BigInteger, nullable=False),
    Column("policy_version", String(24), nullable=False),
    Column("idempotency_key", String(100)),
    Column("created_at", Text, nullable=False),
    CheckConstraint("amount_units = creator_units + commons_units", name="ck_beo_investment_gross_conservation"),
    CheckConstraint("commons_units = creator_funding_units + infrastructure_units + negative_space_units + falsifiability_units", name="ck_beo_investment_commons_conservation"),
    UniqueConstraint("investor_id", "idempotency_key", name="uq_beo_investment_idempotency"),
)
Index("ix_beo_investments_beo_time", beo_investments.c.beo_id, beo_investments.c.created_at.desc())

love_ledger = Table(
    "love_ledger", metadata,
    Column("id", String(80), primary_key=True),
    Column("investment_id", String(80)),
    Column("beo_id", String(100), nullable=False),
    Column("destination_beo_id", String(100)),
    Column("category", String(40), nullable=False),
    Column("amount_units", BigInteger, nullable=False),
    Column("currency", String(8), nullable=False),
    Column("policy_version", String(24), nullable=False),
    Column("moat_before", Float),
    Column("moat_after", Float),
    Column("created_at", Text, nullable=False),
    CheckConstraint("amount_units >= 0", name="ck_love_ledger_amount_nonnegative"),
)
Index("ix_love_ledger_beo_time", love_ledger.c.beo_id, love_ledger.c.created_at.desc())
Index("ix_love_ledger_destination_time", love_ledger.c.destination_beo_id, love_ledger.c.created_at.desc())

love_allocations = Table(
    "love_allocations", metadata,
    Column("id", String(80), primary_key=True),
    Column("investment_id", String(80), nullable=False),
    Column("destination_beo_id", String(100), nullable=False),
    Column("amount_units", BigInteger, nullable=False),
    Column("weight", Float, nullable=False),
    Column("created_at", Text, nullable=False),
    UniqueConstraint("investment_id", "destination_beo_id", name="uq_love_allocation_investment_destination"),
)
Index("ix_love_allocations_destination", love_allocations.c.destination_beo_id, love_allocations.c.created_at.desc())

moat_snapshots = Table(
    "moat_snapshots", metadata,
    Column("id", String(80), primary_key=True),
    Column("beo_id", String(100), nullable=False),
    Column("moat_factor", Float, nullable=False),
    Column("multiplier", Float, nullable=False),
    Column("factors_json", Text, nullable=False),
    Column("elapsed_years", Float, nullable=False),
    Column("depth", Float, nullable=False),
    Column("created_at", Text, nullable=False),
)
Index("ix_moat_snapshot_beo_time", moat_snapshots.c.beo_id, moat_snapshots.c.created_at.desc())

schema_migrations = Table(
    "schema_migrations", metadata,
    Column("version", Integer, primary_key=True),
    Column("applied_at", Text, nullable=False),
)


def initialize_timescale() -> None:
    if not IS_TIMESCALE or ENGINE is None:
        raise RuntimeError("TRION_DATABASE_URL must point to PostgreSQL/TimescaleDB.")
    with ENGINE.begin() as connection:
        extension_installed = connection.exec_driver_sql(
            "SELECT 1 FROM pg_extension WHERE extname='timescaledb'"
        ).scalar()
        if not extension_installed:
            connection.exec_driver_sql("CREATE EXTENSION timescaledb")
        metadata.create_all(connection)
        # create_all creates new tables but does not evolve tables from prior
        # schema versions; these are additive, backwards-compatible migrations.
        for statement in (
            "ALTER TABLE funding_intents ADD COLUMN IF NOT EXISTS provider_reference VARCHAR(100)",
            "ALTER TABLE funding_intents ADD COLUMN IF NOT EXISTS checkout_url TEXT",
            "ALTER TABLE funding_intents ADD COLUMN IF NOT EXISTS checkout_started_at TEXT",
            "ALTER TABLE funding_intents ADD COLUMN IF NOT EXISTS provider_transaction_id VARCHAR(80)",
            "ALTER TABLE funding_intents ADD COLUMN IF NOT EXISTS provider_fee_cents INTEGER",
            "ALTER TABLE funding_intents ADD COLUMN IF NOT EXISTS settled_at TEXT",
            "ALTER TABLE commons_ledger ADD COLUMN IF NOT EXISTS provider_transaction_id VARCHAR(80)",
            "ALTER TABLE commons_ledger ADD COLUMN IF NOT EXISTS provider_fee_cents INTEGER NOT NULL DEFAULT 0",
        ):
            connection.exec_driver_sql(statement)
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_funding_provider_reference "
            "ON funding_intents (provider_reference) WHERE provider_reference IS NOT NULL"
        )
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_funding_provider_transaction "
            "ON funding_intents (provider_transaction_id) WHERE provider_transaction_id IS NOT NULL"
        )
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_ledger_provider_transaction "
            "ON commons_ledger (provider_transaction_id) WHERE provider_transaction_id IS NOT NULL"
        )
        connection.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(254)")
        connection.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified_at TEXT")
        hypertables = set(
            connection.exec_driver_sql(
                "SELECT hypertable_name FROM timescaledb_information.hypertables"
            ).scalars()
        )
        for table_name, time_column in (
            ("witness_events", "created_at"),
            ("world_events", "occurred_at"),
            ("evm_logs", "block_timestamp"),
        ):
            if table_name not in hypertables:
                connection.exec_driver_sql(
                    f"SELECT create_hypertable('{table_name}', '{time_column}')"
                )

        required_indexes = {
            "ix_witness_creation_time": "CREATE INDEX ix_witness_creation_time ON witness_events (creation_id, created_at DESC)",
            "ix_witness_actor_time": "CREATE INDEX ix_witness_actor_time ON witness_events (user_id, created_at DESC)",
            "ix_world_events_aggregate_time": "CREATE INDEX ix_world_events_aggregate_time ON world_events (aggregate_id, occurred_at DESC)",
            "ix_world_events_actor_time": "CREATE INDEX ix_world_events_actor_time ON world_events (actor_id, occurred_at DESC)",
            "ix_evidence_creation_time": "CREATE INDEX ix_evidence_creation_time ON creation_evidence (creation_id, created_at DESC)",
            "ix_evm_logs_chain_block_cursor": "CREATE INDEX ix_evm_logs_chain_block_cursor ON evm_logs (chain_id, block_number DESC, transaction_index DESC, log_index DESC)",
            "ux_users_email_normalized": "CREATE UNIQUE INDEX ux_users_email_normalized ON users (lower(email)) WHERE email IS NOT NULL",
        }
        for index_name, create_statement in required_indexes.items():
            exists = connection.execute(
                text("SELECT to_regclass(:index_name) IS NOT NULL"),
                {"index_name": index_name},
            ).scalar()
            if not exists:
                connection.exec_driver_sql(create_statement)

        function_exists = connection.execute(
            text("SELECT to_regprocedure('trion_reject_immutable_change()') IS NOT NULL")
        ).scalar()
        if not function_exists:
            connection.exec_driver_sql(
            """CREATE OR REPLACE FUNCTION trion_reject_immutable_change() RETURNS trigger AS $$
            BEGIN RAISE EXCEPTION 'TRION append-only ledger rows cannot be changed'; END;
            $$ LANGUAGE plpgsql"""
            )
        for table_name in (
            "audit_log",
            "commons_ledger",
            "akashic_entries",
            "akashic_checkpoints",
            "beo_snapshots",
            "genomic_keys",
            "security_assessments",
            "beo_actions",
            "beo_investments",
            "love_ledger",
            "moat_snapshots",
            "validator_attestations",
            "ussd_receipts",
        ):
            trigger_exists = connection.execute(
                text(
                    "SELECT EXISTS (SELECT 1 FROM pg_trigger "
                    "WHERE tgrelid=to_regclass(:table_name) "
                    "AND tgname=:trigger_name AND NOT tgisinternal)"
                ),
                {
                    "table_name": table_name,
                    "trigger_name": f"trion_{table_name}_immutable",
                },
            ).scalar()
            if not trigger_exists:
                connection.exec_driver_sql(
                    f"CREATE TRIGGER trion_{table_name}_immutable "
                    f"BEFORE UPDATE OR DELETE ON {table_name} "
                    "FOR EACH ROW EXECUTE FUNCTION trion_reject_immutable_change()"
                )
        payment_events_trigger = connection.execute(
            text("SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid=to_regclass('payment_provider_events') AND tgname='trion_payment_events_immutable' AND NOT tgisinternal)")
        ).scalar()
        if not payment_events_trigger:
            connection.exec_driver_sql(
                "CREATE TRIGGER trion_payment_events_immutable BEFORE UPDATE OR DELETE ON payment_provider_events "
                "FOR EACH ROW EXECUTE FUNCTION trion_reject_immutable_change()"
            )
        connection.execute(
            text("INSERT INTO schema_migrations(version,applied_at) VALUES (:version,:applied_at) ON CONFLICT (version) DO NOTHING"),
            {"version": 1, "applied_at": datetime.now(timezone.utc).isoformat()},
        )
        connection.execute(
            text("INSERT INTO schema_migrations(version,applied_at) VALUES (:version,:applied_at) ON CONFLICT (version) DO NOTHING"),
            {"version": 2, "applied_at": datetime.now(timezone.utc).isoformat()},
        )
        connection.execute(
            text("INSERT INTO schema_migrations(version,applied_at) VALUES (:version,:applied_at) ON CONFLICT (version) DO NOTHING"),
            {"version": 3, "applied_at": datetime.now(timezone.utc).isoformat()},
        )
        connection.execute(
            text("INSERT INTO schema_migrations(version,applied_at) VALUES (:version,:applied_at) ON CONFLICT (version) DO NOTHING"),
            {"version": 4, "applied_at": datetime.now(timezone.utc).isoformat()},
        )
        connection.execute(
            text("INSERT INTO schema_migrations(version,applied_at) VALUES (:version,:applied_at) ON CONFLICT (version) DO NOTHING"),
            {"version": 5, "applied_at": datetime.now(timezone.utc).isoformat()},
        )
        connection.execute(
            text("INSERT INTO schema_migrations(version,applied_at) VALUES (:version,:applied_at) ON CONFLICT (version) DO NOTHING"),
            {"version": 6, "applied_at": datetime.now(timezone.utc).isoformat()},
        )
        connection.execute(
            text("INSERT INTO schema_migrations(version,applied_at) VALUES (:version,:applied_at) ON CONFLICT (version) DO NOTHING"),
            {"version": 7, "applied_at": datetime.now(timezone.utc).isoformat()},
        )


@contextmanager
def database_probe() -> Iterator[Connection | None]:
    if ENGINE is None:
        yield None
        return
    with ENGINE.connect() as connection:
        yield connection
