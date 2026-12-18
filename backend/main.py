"""Witness World product API.

Only explicit account actions are recorded. Public events and evidence are
separated from private drafts; support requests remain unprocessed intents.
"""

from __future__ import annotations

import json
import hashlib
import hmac
import math
import os
import re
import sqlite3
import unicodedata
import secrets
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError as SQLAlchemyIntegrityError

from . import akashic_store
from . import action_economy
from . import anima
from . import bft
from . import calibration
from . import entity_resolution
from . import fitness
from . import beo as beo_registry
from . import commons
from . import database
from . import evm_indexer
from . import email_auth
from . import love_protocol
from . import living_security
from . import media_storage
from . import payments
from . import protocol
from . import readings
from . import rust_integrity
from . import signal_processing
from . import ussd
from . import validators
from .database import DB_PATH, DATABASE_KIND, IS_TIMESCALE, db, media_storage_write_lock
from .security import PASSWORD_MIN_LENGTH, new_token, password_hash, password_matches, token_digest, validate_new_password


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend" / "dist"
DATA_DIR = Path(os.getenv("TRION_DATA_DIR", ROOT / "data"))
MEDIA_DIR = Path(os.getenv("TRION_MEDIA_DIR", DATA_DIR / "media"))
MAX_MEDIA_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_MEDIA_REQUEST_BYTES = MAX_MEDIA_UPLOAD_BYTES + 128 * 1024
MAX_MEDIA_BYTES_PER_USER = 512 * 1024 * 1024
MAX_MEDIA_FILES_PER_USER = 100
MEDIA_UPLOAD_SLOTS = threading.BoundedSemaphore(2)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def make_beo_id(value: str) -> str:
    """Return a stable claim-derived key; it is not proof of identity."""
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").lower()
    normalized = re.sub(r"[^a-z0-9]+", "_", normalized).strip("_") or "entity"
    return "beo_" + hashlib.sha3_256(normalized.encode("utf-8")).hexdigest()


SAMPLE_CREATIONS = [
    {
        "id": "work-01", "title": "A solar pump rebuilt from salvage", "creator": "Mai Nguyen",
        "location": "Da Nang, Vietnam", "domain": "Water", "entity_kind": "Person",
        "summary": "A repairable irrigation pump made from recovered motors and locally available parts. The latest field note compares flow rate, repair time, and cost across three builds.",
        "archetype": "Awaiting evidence", "depth": None, "coherence": None, "evidence_count": 0,
        "witnesses": 0, "witnessed_cents": 0, "accent": "mint", "glyph": "◒", "created_at": "2026-12-05T09:20:00+00:00",
        "tags": ["solar", "repairable", "irrigation"],
    },
    {
        "id": "work-02", "title": "Intercropping through a longer dry spell", "creator": "Amina Yusuf",
        "location": "Katsina, Nigeria", "domain": "Food systems", "entity_kind": "Person",
        "summary": "Season notes from a small maize and legume trial: planting dates, soil cover, and what changed after an unusually dry start to the season.",
        "archetype": "Awaiting evidence", "depth": None, "coherence": None, "evidence_count": 0,
        "witnesses": 0, "witnessed_cents": 0, "accent": "gold", "glyph": "✳", "created_at": "2026-12-04T13:10:00+00:00",
        "tags": ["soil", "maize", "field notes"],
    },
    {
        "id": "work-03", "title": "A place for shade to return", "creator": "Aruá restoration circle",
        "location": "Pará, Brazil", "domain": "Living systems", "entity_kind": "Collective",
        "summary": "A community-led restoration log tracking native seedlings, canopy cover, and the care work needed to keep a riverbank corridor alive.",
        "archetype": "Awaiting evidence", "depth": None, "coherence": None, "evidence_count": 0,
        "witnesses": 0, "witnessed_cents": 0, "accent": "leaf", "glyph": "❋", "created_at": "2026-12-03T08:45:00+00:00",
        "tags": ["restoration", "riverbank", "native species"],
    },
    {
        "id": "work-04", "title": "The Kuroshio, observed together", "creator": "Open Current Lab",
        "location": "North Pacific", "domain": "Living systems", "entity_kind": "Ecosystem",
        "summary": "A public collection of surface temperature readings and migration observations around a major current. This record points to community science sources; its sample BEO values are not scientific measurements.",
        "archetype": "Awaiting evidence", "depth": None, "coherence": None, "evidence_count": 0,
        "witnesses": 0, "witnessed_cents": 0, "accent": "blue", "glyph": "≈", "created_at": "2026-12-02T17:30:00+00:00",
        "tags": ["ocean", "observation", "climate"],
    },
    {
        "id": "work-05", "title": "A filter that can be made nearby", "creator": "Lagos Clean Water Lab",
        "location": "Lagos, Nigeria", "domain": "Water", "entity_kind": "Collective",
        "summary": "A low-cost filter prototype and an open test log. The team is looking for local material advice and partners to review water-quality testing before a wider trial.",
        "archetype": "Awaiting evidence", "depth": None, "coherence": None, "evidence_count": 0,
        "witnesses": 0, "witnessed_cents": 0, "accent": "coral", "glyph": "⌁", "created_at": "2026-12-01T11:15:00+00:00",
        "tags": ["prototype", "water quality", "open design"],
    },
    {
        "id": "work-06", "title": "A machine imagined at the school workshop", "creator": "Kano community workshop",
        "location": "Kano, Nigeria", "domain": "Learning", "entity_kind": "Collective",
        "summary": "A supervised, anonymized workshop record: learners sketched a device for separating plastic from water, then tested the idea with a tabletop model. No child profiles or direct contact details are shown.",
        "archetype": "Awaiting evidence", "depth": None, "coherence": None, "evidence_count": 0,
        "witnesses": 0, "witnessed_cents": 0, "accent": "violet", "glyph": "✎", "created_at": "2026-11-30T15:00:00+00:00",
        "tags": ["learning", "water", "supervised"],
    },
]

def serialize_creation(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["tags"] = json.loads(item.pop("tags_json"))
    item.pop("author_id", None)
    item.pop("consent_at", None)
    item["witnesses"] = int(item["witnesses"])
    item["witnessed_cents"] = int(item["witnessed_cents"])
    item["evidence_count"] = int(item["evidence_count"])
    item["is_sample"] = bool(item["is_sample"])
    return item


def _seed_demo_enabled() -> bool:
    return os.environ.get("TRION_SEED_DEMO_DATA", "true").strip().lower() not in {"false", "0", "no", "off"}


def initialize_database() -> None:
    if IS_TIMESCALE:
        with db() as connection:
            schema_version = connection.execute(
                "SELECT MAX(version) AS version FROM schema_migrations"
            ).fetchone()
            if schema_version is None or int(schema_version["version"] or 0) < 7:
                raise RuntimeError("TimescaleDB schema is not ready; apply the administrator migration before starting the API.")
            ensure_profile_entities(connection)
            if _seed_demo_enabled():
                existing = connection.execute("SELECT COUNT(*) AS n FROM creations").fetchone()["n"]
                if existing == 0:
                    for item in SAMPLE_CREATIONS:
                        connection.execute(
                            """INSERT INTO creations
                            (id,beo_id,title,creator,location,domain,entity_kind,summary,archetype,depth,coherence,evidence_count,witnesses,witnessed_cents,accent,glyph,created_at,tags_json,is_sample)
                            VALUES (:id,:beo_id,:title,:creator,:location,:domain,:entity_kind,:summary,:archetype,:depth,:coherence,:evidence_count,:witnesses,:witnessed_cents,:accent,:glyph,:created_at,:tags_json,1)""",
                            {**item, "beo_id": make_beo_id(f"{item['entity_kind']} {item['creator']}"), "tags_json": json.dumps(item["tags"])},
                        )
                connection.execute("UPDATE creations SET depth=NULL,coherence=NULL,evidence_count=0,witnesses=0,witnessed_cents=0 WHERE is_sample=1")
        return
    with db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS creations (
                id TEXT PRIMARY KEY,
                beo_id TEXT NOT NULL,
                title TEXT NOT NULL,
                creator TEXT NOT NULL,
                location TEXT NOT NULL DEFAULT '',
                domain TEXT NOT NULL,
                entity_kind TEXT NOT NULL,
                summary TEXT NOT NULL,
                archetype TEXT NOT NULL DEFAULT 'Awaiting evidence',
                depth INTEGER,
                coherence REAL,
                evidence_count INTEGER NOT NULL DEFAULT 0,
                witnesses INTEGER NOT NULL DEFAULT 0,
                witnessed_cents INTEGER NOT NULL DEFAULT 0,
                accent TEXT NOT NULL DEFAULT 'mint',
                glyph TEXT NOT NULL DEFAULT '✳',
                created_at TEXT NOT NULL,
                tags_json TEXT NOT NULL DEFAULT '[]',
                is_sample INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS witness_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creation_id TEXT NOT NULL REFERENCES creations(id) ON DELETE CASCADE,
                amount_cents INTEGER NOT NULL CHECK(amount_cents BETWEEN 0 AND 100000),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS connection_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                partner_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                user_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','declined')),
                responded_at TEXT,
                UNIQUE(partner_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',
                created_at TEXT NOT NULL,
                email TEXT,
                email_verified_at TEXT
            );
            CREATE TABLE IF NOT EXISTS sessions (
                session_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf_token TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS account_recovery_codes (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                code_salt TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                used_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_account_recovery_user_used ON account_recovery_codes(user_id,used_at);
            CREATE TABLE IF NOT EXISTS email_verification_tokens (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at REAL NOT NULL,
                consumed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_email_verification_user_time ON email_verification_tokens(user_id,created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_email_verification_expiry ON email_verification_tokens(expires_at);
            CREATE TABLE IF NOT EXISTS login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ip_hash TEXT NOT NULL,
                attempted_at REAL NOT NULL,
                succeeded INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_login_attempts_ip_time ON login_attempts(ip_hash, attempted_at);
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                event_type TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                previous_hash TEXT NOT NULL,
                entry_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
            CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
            CREATE TABLE IF NOT EXISTS formula_runs (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id),
                formula TEXT NOT NULL,
                inputs_json TEXT NOT NULL,
                outputs_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                record_hash TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS entities (
                id TEXT PRIMARY KEY,
                beo_id TEXT NOT NULL,
                display_name TEXT NOT NULL,
                entity_kind TEXT NOT NULL,
                location TEXT NOT NULL DEFAULT '',
                visibility TEXT NOT NULL DEFAULT 'public' CHECK(visibility IN ('public','unlisted','private')),
                owner_id TEXT REFERENCES users(id) ON DELETE CASCADE,
                is_profile INTEGER NOT NULL DEFAULT 0 CHECK(is_profile IN (0,1)),
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_entities_beo ON entities(beo_id);
            CREATE UNIQUE INDEX IF NOT EXISTS ux_entities_one_account_profile ON entities(owner_id) WHERE is_profile=1 AND owner_id IS NOT NULL;
            CREATE TABLE IF NOT EXISTS creation_evidence (
                id TEXT PRIMARY KEY,
                creation_id TEXT NOT NULL REFERENCES creations(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                evidence_type TEXT NOT NULL,
                title TEXT NOT NULL,
                detail TEXT NOT NULL,
                source_uri TEXT,
                visibility TEXT NOT NULL DEFAULT 'public' CHECK(visibility IN ('public','unlisted','private')),
                provenance_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_evidence_creation_time ON creation_evidence(creation_id,created_at DESC);
            CREATE TABLE IF NOT EXISTS creation_comments (
                id TEXT PRIMARY KEY,
                creation_id TEXT NOT NULL REFERENCES creations(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_creation_comments_creation_time ON creation_comments(creation_id,created_at DESC);
            CREATE TABLE IF NOT EXISTS research_claims (
                id TEXT PRIMARY KEY,
                author_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                domain TEXT NOT NULL,
                claim_statement TEXT NOT NULL,
                method TEXT NOT NULL,
                falsification_criteria TEXT NOT NULL,
                visibility TEXT NOT NULL DEFAULT 'private' CHECK(visibility IN ('public','private')),
                status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','paused','archived')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                published_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_research_claim_visibility_created ON research_claims(visibility,created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_research_claim_author_created ON research_claims(author_id,created_at DESC);
            CREATE TABLE IF NOT EXISTS research_evidence (
                id TEXT PRIMARY KEY,
                claim_id TEXT NOT NULL REFERENCES research_claims(id) ON DELETE CASCADE,
                submitted_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                evidence_type TEXT NOT NULL CHECK(evidence_type IN ('observation','dataset','analysis','replication','source','other')),
                reported_outcome TEXT NOT NULL CHECK(reported_outcome IN ('reported_supports','reported_refutes','inconclusive','not_assessed')),
                title TEXT NOT NULL,
                detail TEXT NOT NULL,
                source_uri TEXT,
                visibility TEXT NOT NULL DEFAULT 'private' CHECK(visibility IN ('public','private')),
                provenance_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_research_evidence_claim_time ON research_evidence(claim_id,created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_research_evidence_submitter_time ON research_evidence(submitted_by,created_at DESC);
            CREATE TABLE IF NOT EXISTS creation_media (
                id TEXT PRIMARY KEY,
                creation_id TEXT NOT NULL REFERENCES creations(id) ON DELETE CASCADE,
                uploaded_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                storage_key TEXT NOT NULL UNIQUE,
                original_name TEXT NOT NULL,
                media_type TEXT NOT NULL CHECK(media_type IN ('image','video')),
                mime_type TEXT NOT NULL,
                byte_size INTEGER NOT NULL CHECK(byte_size BETWEEN 1 AND 20971520),
                sha256 TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_creation_media_creation_time ON creation_media(creation_id,created_at DESC);
            CREATE TABLE IF NOT EXISTS media_storage_usage (
                user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                used_bytes INTEGER NOT NULL DEFAULT 0 CHECK(used_bytes >= 0),
                reserved_bytes INTEGER NOT NULL DEFAULT 0 CHECK(reserved_bytes >= 0),
                file_count INTEGER NOT NULL DEFAULT 0 CHECK(file_count >= 0),
                reserved_files INTEGER NOT NULL DEFAULT 0 CHECK(reserved_files >= 0)
            );
            CREATE TABLE IF NOT EXISTS witness_relations (
                id TEXT PRIMARY KEY,
                creation_id TEXT NOT NULL REFERENCES creations(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                UNIQUE(creation_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS funding_intents (
                id TEXT PRIMARY KEY,
                creation_id TEXT NOT NULL REFERENCES creations(id) ON DELETE CASCADE,
                supporter_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                amount_cents INTEGER NOT NULL CHECK(amount_cents BETWEEN 1 AND 10000000),
                currency TEXT NOT NULL DEFAULT 'USD',
                status TEXT NOT NULL DEFAULT 'awaiting_payment_provider',
                provider TEXT NOT NULL DEFAULT 'unconfigured',
                provider_reference TEXT UNIQUE,
                checkout_url TEXT,
                checkout_started_at TEXT,
                provider_transaction_id TEXT UNIQUE,
                provider_fee_cents INTEGER,
                settled_at TEXT,
                idempotency_key TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(supporter_id,idempotency_key)
            );
            CREATE TABLE IF NOT EXISTS commons_ledger (
                id TEXT PRIMARY KEY,
                funding_intent_id TEXT,
                creation_id TEXT,
                currency TEXT NOT NULL,
                gross_cents INTEGER NOT NULL,
                creator_cents INTEGER NOT NULL,
                commons_cents INTEGER NOT NULL,
                provider_transaction_id TEXT UNIQUE,
                provider_fee_cents INTEGER NOT NULL DEFAULT 0,
                creator_funding_cents INTEGER NOT NULL,
                infrastructure_cents INTEGER NOT NULL,
                negative_space_cents INTEGER NOT NULL,
                falsifiability_cents INTEGER NOT NULL,
                policy_version TEXT NOT NULL,
                created_at TEXT NOT NULL,
                CHECK(gross_cents=creator_cents+commons_cents),
                CHECK(commons_cents=creator_funding_cents+infrastructure_cents+negative_space_cents+falsifiability_cents),
                UNIQUE(funding_intent_id)
            );
            CREATE TRIGGER IF NOT EXISTS commons_ledger_no_update BEFORE UPDATE ON commons_ledger BEGIN SELECT RAISE(ABORT, 'commons ledger is append-only'); END;
            CREATE TRIGGER IF NOT EXISTS commons_ledger_no_delete BEFORE DELETE ON commons_ledger BEGIN SELECT RAISE(ABORT, 'commons ledger is append-only'); END;
            CREATE TABLE IF NOT EXISTS payment_accounts (
                user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                provider TEXT NOT NULL DEFAULT 'paystack',
                subaccount_code TEXT UNIQUE,
                currency TEXT NOT NULL,
                account_last4 TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK(status IN ('creating','ready')),
                creation_started_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payment_provider_events (
                id TEXT PRIMARY KEY,
                provider_event_id TEXT NOT NULL UNIQUE,
                event_type TEXT NOT NULL,
                funding_intent_id TEXT,
                provider_transaction_id TEXT,
                payload_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TRIGGER IF NOT EXISTS payment_provider_events_no_update BEFORE UPDATE ON payment_provider_events BEGIN SELECT RAISE(ABORT, 'payment provider event log is append-only'); END;
            CREATE TRIGGER IF NOT EXISTS payment_provider_events_no_delete BEFORE DELETE ON payment_provider_events BEGIN SELECT RAISE(ABORT, 'payment provider event log is append-only'); END;
            CREATE TABLE IF NOT EXISTS derived_signals (
                id TEXT PRIMARY KEY,
                creation_id TEXT NOT NULL REFERENCES creations(id) ON DELETE CASCADE,
                entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                formula TEXT NOT NULL,
                protocol_version TEXT NOT NULL,
                inputs_json TEXT NOT NULL,
                outputs_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'research_candidate',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                event_type TEXT NOT NULL,
                actor_id TEXT,
                creation_id TEXT,
                payload_json TEXT NOT NULL DEFAULT '{}',
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS world_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                occurred_at TEXT NOT NULL,
                aggregate_type TEXT NOT NULL,
                aggregate_id TEXT NOT NULL,
                actor_id TEXT,
                event_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                event_hash TEXT NOT NULL,
                is_public INTEGER NOT NULL DEFAULT 0 CHECK(is_public IN (0,1)),
                protocol_version TEXT NOT NULL DEFAULT 'world-v1'
            );
            CREATE INDEX IF NOT EXISTS idx_world_events_aggregate_time ON world_events(aggregate_id,occurred_at DESC);
            CREATE INDEX IF NOT EXISTS idx_world_events_actor_time ON world_events(actor_id,occurred_at DESC);
            CREATE TABLE IF NOT EXISTS evm_chain_state (
                chain_id INTEGER PRIMARY KEY,
                genesis_hash TEXT NOT NULL,
                start_block INTEGER NOT NULL,
                next_block INTEGER NOT NULL,
                finalized_block INTEGER NOT NULL DEFAULT -1,
                status TEXT NOT NULL DEFAULT 'starting',
                last_success_at TEXT,
                last_error_code TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS evm_blocks (
                chain_id INTEGER NOT NULL,
                block_number INTEGER NOT NULL,
                block_hash TEXT NOT NULL,
                parent_hash TEXT NOT NULL,
                block_timestamp TEXT NOT NULL,
                PRIMARY KEY(chain_id, block_number),
                UNIQUE(chain_id, block_hash)
            );
            CREATE INDEX IF NOT EXISTS idx_evm_blocks_time ON evm_blocks(chain_id,block_timestamp DESC);
            CREATE TABLE IF NOT EXISTS evm_reorgs (
                id TEXT PRIMARY KEY,
                chain_id INTEGER NOT NULL,
                detected_at TEXT NOT NULL,
                orphan_from_block INTEGER NOT NULL,
                orphan_to_block INTEGER NOT NULL,
                common_ancestor INTEGER NOT NULL,
                old_tip_hash TEXT NOT NULL,
                new_tip_hash TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_evm_reorgs_chain_time ON evm_reorgs(chain_id,detected_at DESC);
            CREATE TABLE IF NOT EXISTS evm_logs (
                chain_id INTEGER NOT NULL,
                transaction_hash TEXT NOT NULL,
                log_index INTEGER NOT NULL,
                block_timestamp TEXT NOT NULL,
                block_number INTEGER NOT NULL,
                block_hash TEXT NOT NULL,
                transaction_index INTEGER NOT NULL,
                address TEXT NOT NULL,
                topics_json TEXT NOT NULL,
                data_hex TEXT NOT NULL,
                PRIMARY KEY(chain_id,transaction_hash,log_index,block_timestamp)
            );
            CREATE INDEX IF NOT EXISTS idx_evm_logs_address_block ON evm_logs(chain_id,address,block_number DESC);
            CREATE INDEX IF NOT EXISTS idx_evm_logs_block_hash ON evm_logs(chain_id,block_hash);
            CREATE INDEX IF NOT EXISTS idx_evm_logs_chain_block_cursor ON evm_logs(chain_id,block_number DESC,transaction_index DESC,log_index DESC);
            CREATE TABLE IF NOT EXISTS akashic_entries (
                sequence INTEGER PRIMARY KEY,
                beo_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                sense TEXT NOT NULL,
                antisense TEXT NOT NULL,
                information_gain REAL NOT NULL,
                entropy_cost REAL NOT NULL,
                depth_delta REAL NOT NULL,
                occurred_at TEXT NOT NULL,
                actor_id TEXT,
                is_public INTEGER NOT NULL DEFAULT 0 CHECK(is_public IN (0,1)),
                protocol_version TEXT NOT NULL DEFAULT 'akashic-v1',
                previous_hash TEXT NOT NULL,
                entry_hash TEXT NOT NULL,
                chain_hash TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_akashic_beo_sequence ON akashic_entries(beo_id,sequence DESC);
            CREATE INDEX IF NOT EXISTS ix_akashic_occurred ON akashic_entries(occurred_at DESC);
            CREATE INDEX IF NOT EXISTS ix_akashic_actor ON akashic_entries(actor_id);
            CREATE TRIGGER IF NOT EXISTS akashic_no_update BEFORE UPDATE ON akashic_entries BEGIN SELECT RAISE(ABORT, 'akashic index is append-only'); END;
            CREATE TRIGGER IF NOT EXISTS akashic_no_delete BEFORE DELETE ON akashic_entries BEGIN SELECT RAISE(ABORT, 'akashic index is append-only'); END;
            CREATE TABLE IF NOT EXISTS akashic_checkpoints (
                id TEXT PRIMARY KEY,
                scope TEXT NOT NULL,
                scope_id TEXT NOT NULL,
                start_sequence INTEGER NOT NULL,
                end_sequence INTEGER NOT NULL,
                entry_count INTEGER NOT NULL,
                root_hash TEXT NOT NULL,
                head_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                signature TEXT,
                signer_key TEXT
            );
            CREATE TRIGGER IF NOT EXISTS akashic_checkpoints_no_update BEFORE UPDATE ON akashic_checkpoints BEGIN SELECT RAISE(ABORT, 'akashic checkpoints are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS akashic_checkpoints_no_delete BEFORE DELETE ON akashic_checkpoints BEGIN SELECT RAISE(ABORT, 'akashic checkpoints are append-only'); END;
            CREATE TABLE IF NOT EXISTS beo_snapshots (
                id TEXT PRIMARY KEY,
                beo_id TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                depth_accounting REAL NOT NULL DEFAULT 0,
                depth_integral REAL,
                coherence REAL,
                entropy REAL,
                love_score REAL,
                negative_space REAL,
                archetype TEXT,
                brt_phase TEXT NOT NULL,
                signal_type TEXT NOT NULL DEFAULT 'SILENCE',
                genomic_signature TEXT,
                provenance_digest TEXT,
                reflexivity_flag INTEGER NOT NULL DEFAULT 0 CHECK(reflexivity_flag IN (0,1)),
                availability_json TEXT NOT NULL DEFAULT '{}',
                inputs_digest TEXT NOT NULL,
                computed_at TEXT NOT NULL,
                UNIQUE(beo_id,sequence)
            );
            CREATE INDEX IF NOT EXISTS ix_beo_snapshot_beo_sequence ON beo_snapshots(beo_id,sequence DESC);
            CREATE TRIGGER IF NOT EXISTS beo_snapshots_no_update BEFORE UPDATE ON beo_snapshots BEGIN SELECT RAISE(ABORT, 'BEO snapshots are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS beo_snapshots_no_delete BEFORE DELETE ON beo_snapshots BEGIN SELECT RAISE(ABORT, 'BEO snapshots are append-only'); END;
            CREATE TABLE IF NOT EXISTS genomic_keys (
                beo_id TEXT NOT NULL,
                generation INTEGER NOT NULL,
                key_digest TEXT NOT NULL,
                previous_digest TEXT NOT NULL,
                components_digest TEXT NOT NULL,
                components_json TEXT NOT NULL DEFAULT '{}',
                signature TEXT,
                created_at TEXT NOT NULL,
                PRIMARY KEY(beo_id,generation)
            );
            CREATE TRIGGER IF NOT EXISTS genomic_keys_no_update BEFORE UPDATE ON genomic_keys BEGIN SELECT RAISE(ABORT, 'genomic key history is append-only'); END;
            CREATE TRIGGER IF NOT EXISTS genomic_keys_no_delete BEFORE DELETE ON genomic_keys BEGIN SELECT RAISE(ABORT, 'genomic key history is append-only'); END;
            CREATE TABLE IF NOT EXISTS security_assessments (
                id TEXT PRIMARY KEY,
                beo_id TEXT NOT NULL,
                generation INTEGER NOT NULL,
                living_security REAL NOT NULL,
                pqc_assessment REAL NOT NULL,
                conventional_crypto REAL NOT NULL,
                combined_score REAL NOT NULL,
                inputs_digest TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_security_assessment_beo_time ON security_assessments(beo_id,created_at DESC);
            CREATE TRIGGER IF NOT EXISTS security_assessments_no_update BEFORE UPDATE ON security_assessments BEGIN SELECT RAISE(ABORT, 'security assessments are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS security_assessments_no_delete BEFORE DELETE ON security_assessments BEGIN SELECT RAISE(ABORT, 'security assessments are append-only'); END;
            CREATE TABLE IF NOT EXISTS beo_actions (
                id TEXT PRIMARY KEY,
                beo_id TEXT NOT NULL,
                actor_id TEXT,
                creation_id TEXT,
                action_type TEXT NOT NULL,
                title TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'web',
                features_json TEXT NOT NULL,
                information_gain REAL NOT NULL,
                entropy_cost REAL NOT NULL,
                depth_delta REAL NOT NULL,
                love_score REAL,
                negative_space REAL,
                coherence REAL,
                signal_type TEXT NOT NULL,
                archetype TEXT,
                brt_phase TEXT NOT NULL,
                moat_json TEXT NOT NULL,
                genomic_signature TEXT,
                occurred_at TEXT NOT NULL,
                is_public INTEGER NOT NULL DEFAULT 1 CHECK(is_public IN (0,1)),
                akashic_sequence INTEGER
            );
            CREATE INDEX IF NOT EXISTS ix_beo_actions_beo_time ON beo_actions(beo_id,occurred_at DESC);
            CREATE INDEX IF NOT EXISTS ix_beo_actions_public_time ON beo_actions(is_public,occurred_at DESC);
            CREATE TRIGGER IF NOT EXISTS beo_actions_no_update BEFORE UPDATE ON beo_actions BEGIN SELECT RAISE(ABORT, 'witness actions are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS beo_actions_no_delete BEFORE DELETE ON beo_actions BEGIN SELECT RAISE(ABORT, 'witness actions are append-only'); END;
            CREATE TABLE IF NOT EXISTS beo_profiles (
                beo_id TEXT PRIMARY KEY,
                sequence INTEGER NOT NULL DEFAULT 0,
                depth REAL NOT NULL DEFAULT 0,
                coherence REAL,
                love_score REAL,
                negative_space REAL,
                archetype TEXT,
                signal_type TEXT NOT NULL DEFAULT 'SILENCE',
                brt_phase TEXT NOT NULL DEFAULT 'NIGHT',
                moat_factor REAL NOT NULL DEFAULT 0,
                moat_multiplier REAL NOT NULL DEFAULT 1,
                action_count INTEGER NOT NULL DEFAULT 0,
                funded_units INTEGER NOT NULL DEFAULT 0,
                last_action_at TEXT,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS beo_investments (
                id TEXT PRIMARY KEY,
                beo_id TEXT NOT NULL,
                investor_id TEXT,
                creation_id TEXT,
                amount_units INTEGER NOT NULL CHECK(amount_units > 0),
                currency TEXT NOT NULL DEFAULT 'WIT',
                status TEXT NOT NULL DEFAULT 'recorded_local_accounting',
                creator_units INTEGER NOT NULL,
                commons_units INTEGER NOT NULL,
                creator_funding_units INTEGER NOT NULL,
                infrastructure_units INTEGER NOT NULL,
                negative_space_units INTEGER NOT NULL,
                falsifiability_units INTEGER NOT NULL,
                policy_version TEXT NOT NULL,
                idempotency_key TEXT,
                created_at TEXT NOT NULL,
                CHECK(amount_units=creator_units+commons_units),
                CHECK(commons_units=creator_funding_units+infrastructure_units+negative_space_units+falsifiability_units),
                UNIQUE(investor_id,idempotency_key)
            );
            CREATE INDEX IF NOT EXISTS ix_beo_investments_beo_time ON beo_investments(beo_id,created_at DESC);
            CREATE TRIGGER IF NOT EXISTS beo_investments_no_update BEFORE UPDATE ON beo_investments BEGIN SELECT RAISE(ABORT, 'investment ledger is append-only'); END;
            CREATE TRIGGER IF NOT EXISTS beo_investments_no_delete BEFORE DELETE ON beo_investments BEGIN SELECT RAISE(ABORT, 'investment ledger is append-only'); END;
            CREATE TABLE IF NOT EXISTS love_ledger (
                id TEXT PRIMARY KEY,
                investment_id TEXT,
                beo_id TEXT NOT NULL,
                destination_beo_id TEXT,
                category TEXT NOT NULL,
                amount_units INTEGER NOT NULL CHECK(amount_units >= 0),
                currency TEXT NOT NULL,
                policy_version TEXT NOT NULL,
                moat_before REAL,
                moat_after REAL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_love_ledger_beo_time ON love_ledger(beo_id,created_at DESC);
            CREATE INDEX IF NOT EXISTS ix_love_ledger_destination_time ON love_ledger(destination_beo_id,created_at DESC);
            CREATE TRIGGER IF NOT EXISTS love_ledger_no_update BEFORE UPDATE ON love_ledger BEGIN SELECT RAISE(ABORT, 'love ledger is append-only'); END;
            CREATE TRIGGER IF NOT EXISTS love_ledger_no_delete BEFORE DELETE ON love_ledger BEGIN SELECT RAISE(ABORT, 'love ledger is append-only'); END;
            CREATE TABLE IF NOT EXISTS love_allocations (
                id TEXT PRIMARY KEY,
                investment_id TEXT NOT NULL,
                destination_beo_id TEXT NOT NULL,
                amount_units INTEGER NOT NULL CHECK(amount_units >= 0),
                weight REAL NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(investment_id,destination_beo_id)
            );
            CREATE INDEX IF NOT EXISTS ix_love_allocations_destination ON love_allocations(destination_beo_id,created_at DESC);
            CREATE TABLE IF NOT EXISTS moat_snapshots (
                id TEXT PRIMARY KEY,
                beo_id TEXT NOT NULL,
                moat_factor REAL NOT NULL,
                multiplier REAL NOT NULL,
                factors_json TEXT NOT NULL,
                elapsed_years REAL NOT NULL,
                depth REAL NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_moat_snapshot_beo_time ON moat_snapshots(beo_id,created_at DESC);
            CREATE TRIGGER IF NOT EXISTS moat_snapshots_no_update BEFORE UPDATE ON moat_snapshots BEGIN SELECT RAISE(ABORT, 'moat snapshots are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS moat_snapshots_no_delete BEFORE DELETE ON moat_snapshots BEGIN SELECT RAISE(ABORT, 'moat snapshots are append-only'); END;
            CREATE TABLE IF NOT EXISTS ussd_sessions (
                id TEXT PRIMARY KEY,
                phone_digest TEXT NOT NULL,
                state TEXT NOT NULL,
                data_json TEXT NOT NULL DEFAULT '{}',
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                expires_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_ussd_session_phone ON ussd_sessions(phone_digest,updated_at DESC);
            CREATE TABLE IF NOT EXISTS ussd_accounts (
                id TEXT PRIMARY KEY,
                phone_digest TEXT NOT NULL UNIQUE,
                beo_id TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                entity_kind TEXT NOT NULL,
                pin_salt TEXT NOT NULL,
                pin_hash TEXT NOT NULL,
                short_code TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','locked','revoked')),
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until REAL,
                created_at TEXT NOT NULL,
                verified_at TEXT
            );
            CREATE TABLE IF NOT EXISTS ussd_receipts (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                session_id TEXT NOT NULL,
                action TEXT NOT NULL,
                beo_id TEXT NOT NULL,
                receipt_digest TEXT NOT NULL,
                detail_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_ussd_receipt_account ON ussd_receipts(account_id,created_at DESC);
            CREATE TRIGGER IF NOT EXISTS ussd_receipts_no_update BEFORE UPDATE ON ussd_receipts BEGIN SELECT RAISE(ABORT, 'USSD receipts are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS ussd_receipts_no_delete BEFORE DELETE ON ussd_receipts BEGIN SELECT RAISE(ABORT, 'USSD receipts are append-only'); END;
            CREATE TABLE IF NOT EXISTS ussd_callback_nonces (
                nonce TEXT PRIMARY KEY,
                phone_digest TEXT NOT NULL,
                received_at REAL NOT NULL,
                expires_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_ussd_nonce_expiry ON ussd_callback_nonces(expires_at);
            CREATE TABLE IF NOT EXISTS validator_nodes (
                validator_id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                public_key TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                endpoint TEXT NOT NULL DEFAULT '',
                stake REAL NOT NULL DEFAULT 0 CHECK(stake >= 0),
                continent TEXT NOT NULL DEFAULT 'unknown',
                region TEXT NOT NULL DEFAULT 'unknown',
                jurisdiction TEXT NOT NULL DEFAULT 'unknown',
                status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','suspended','excluded')),
                registered_at TEXT NOT NULL,
                last_attestation_at TEXT
            );
            CREATE TABLE IF NOT EXISTS validator_attestations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                validator_id TEXT NOT NULL,
                checkpoint_root TEXT NOT NULL,
                signature TEXT NOT NULL,
                signed_at TEXT NOT NULL,
                received_at TEXT NOT NULL,
                UNIQUE(validator_id,checkpoint_root)
            );
            CREATE INDEX IF NOT EXISTS ix_attestation_root ON validator_attestations(checkpoint_root);
            CREATE TRIGGER IF NOT EXISTS validator_attestations_no_update BEFORE UPDATE ON validator_attestations BEGIN SELECT RAISE(ABORT, 'validator attestations are append-only'); END;
            CREATE TRIGGER IF NOT EXISTS validator_attestations_no_delete BEFORE DELETE ON validator_attestations BEGIN SELECT RAISE(ABORT, 'validator attestations are append-only'); END;
            CREATE TABLE IF NOT EXISTS validator_incidents (
                id TEXT PRIMARY KEY,
                validator_id TEXT NOT NULL,
                condition TEXT NOT NULL CHECK(condition IN (
                    'COORDINATED_ATTACK_CONFIRMED','SUSTAINED_LOW_ACCURACY',
                    'HARDWARE_SECURITY_FAILURE','UPTIME_FAILURE','SYBIL_CLUSTER_CONFIRMED'
                )),
                slash_fraction REAL NOT NULL,
                amount REAL NOT NULL,
                evidence_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending_dispute' CHECK(status IN ('pending_dispute','upheld','reversed')),
                created_at TEXT NOT NULL,
                challenge_deadline TEXT NOT NULL,
                resolved_at TEXT
            );
            CREATE TABLE IF NOT EXISTS validator_disputes (
                id TEXT PRIMARY KEY,
                incident_id TEXT NOT NULL REFERENCES validator_incidents(id) ON DELETE CASCADE,
                validator_id TEXT NOT NULL,
                bond REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','upheld','rejected')),
                reviewer_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                resolved_at TEXT
            );
            """
        )
        # Additive local migrations keep data from earlier desktop previews.
        funding_columns = {row["name"] for row in connection.execute("PRAGMA table_info(funding_intents)")}
        for name, declaration in (
            ("provider_reference", "TEXT"),
            ("checkout_url", "TEXT"),
            ("checkout_started_at", "TEXT"),
            ("provider_transaction_id", "TEXT"),
            ("provider_fee_cents", "INTEGER"),
            ("settled_at", "TEXT"),
        ):
            if name not in funding_columns:
                connection.execute(f"ALTER TABLE funding_intents ADD COLUMN {name} {declaration}")
        genomic_columns = {row["name"] for row in connection.execute("PRAGMA table_info(genomic_keys)")}
        if "components_json" not in genomic_columns:
            connection.execute("ALTER TABLE genomic_keys ADD COLUMN components_json TEXT NOT NULL DEFAULT '{}'")
        ledger_columns = {row["name"] for row in connection.execute("PRAGMA table_info(commons_ledger)")}
        for name, declaration in (("provider_transaction_id", "TEXT"), ("provider_fee_cents", "INTEGER NOT NULL DEFAULT 0")):
            if name not in ledger_columns:
                connection.execute(f"ALTER TABLE commons_ledger ADD COLUMN {name} {declaration}")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_funding_provider_reference ON funding_intents(provider_reference) WHERE provider_reference IS NOT NULL")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_funding_provider_transaction ON funding_intents(provider_transaction_id) WHERE provider_transaction_id IS NOT NULL")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_ledger_provider_transaction ON commons_ledger(provider_transaction_id) WHERE provider_transaction_id IS NOT NULL")
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(creations)")}
        user_columns = {row["name"] for row in connection.execute("PRAGMA table_info(users)")}
        if "email" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN email TEXT")
        if "email_verified_at" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN email_verified_at TEXT")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_users_email_normalized ON users(lower(email)) WHERE email IS NOT NULL")
        if "beo_id" not in columns:
            connection.execute("ALTER TABLE creations ADD COLUMN beo_id TEXT")
            for row in connection.execute("SELECT id,title,creator,entity_kind FROM creations"):
                connection.execute("UPDATE creations SET beo_id=? WHERE id=?", (make_beo_id(f"{row['entity_kind']} {row['creator']}"), row["id"]))
        if "author_id" not in columns:
            connection.execute("ALTER TABLE creations ADD COLUMN author_id TEXT")
        if "entity_id" not in columns:
            connection.execute("ALTER TABLE creations ADD COLUMN entity_id TEXT")
        if "visibility" not in columns:
            connection.execute("ALTER TABLE creations ADD COLUMN visibility TEXT NOT NULL DEFAULT 'public'")
        if "consent_at" not in columns:
            connection.execute("ALTER TABLE creations ADD COLUMN consent_at TEXT")
        entity_columns = {row["name"] for row in connection.execute("PRAGMA table_info(entities)")}
        if "is_profile" not in entity_columns:
            connection.execute("ALTER TABLE entities ADD COLUMN is_profile INTEGER NOT NULL DEFAULT 0")
        witness_columns = {row["name"] for row in connection.execute("PRAGMA table_info(witness_events)")}
        if "user_id" not in witness_columns:
            connection.execute("ALTER TABLE witness_events ADD COLUMN user_id TEXT")
        if "event_type" not in witness_columns:
            connection.execute("ALTER TABLE witness_events ADD COLUMN event_type TEXT NOT NULL DEFAULT 'witness'")
        if "note" not in witness_columns:
            connection.execute("ALTER TABLE witness_events ADD COLUMN note TEXT")
        if "payload_hash" not in witness_columns:
            connection.execute("ALTER TABLE witness_events ADD COLUMN payload_hash TEXT")
        if "protocol_version" not in witness_columns:
            connection.execute("ALTER TABLE witness_events ADD COLUMN protocol_version TEXT NOT NULL DEFAULT 'world-v1'")
        login_columns = {row["name"] for row in connection.execute("PRAGMA table_info(login_attempts)")}
        if "attempt_key" not in login_columns:
            connection.execute("ALTER TABLE login_attempts ADD COLUMN attempt_key TEXT")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_login_attempt_key ON login_attempts(attempt_key)")
        request_columns = {row["name"] for row in connection.execute("PRAGMA table_info(connection_requests)")}
        if "user_id" not in request_columns:
            connection.execute("ALTER TABLE connection_requests ADD COLUMN user_id TEXT")
        unique_partner = False
        for index in connection.execute("PRAGMA index_list(connection_requests)"):
            if int(index["unique"]) == 1:
                index_columns = [column["name"] for column in connection.execute(f"PRAGMA index_info('{index['name']}')")]
                unique_partner = unique_partner or index_columns == ["partner_id"]
        if unique_partner:
            connection.execute("CREATE TABLE connection_requests_v2 (id INTEGER PRIMARY KEY AUTOINCREMENT, partner_id TEXT NOT NULL, created_at TEXT NOT NULL, user_id TEXT, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','declined')), responded_at TEXT, UNIQUE(partner_id,user_id))")
            connection.execute("INSERT INTO connection_requests_v2(id,partner_id,created_at,user_id) SELECT id,partner_id,created_at,user_id FROM connection_requests")
            connection.execute("DROP TABLE connection_requests")
            connection.execute("ALTER TABLE connection_requests_v2 RENAME TO connection_requests")
        request_columns = {row["name"] for row in connection.execute("PRAGMA table_info(connection_requests)")}
        if "status" not in request_columns:
            connection.execute("ALTER TABLE connection_requests ADD COLUMN status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','declined'))")
        if "responded_at" not in request_columns:
            connection.execute("ALTER TABLE connection_requests ADD COLUMN responded_at TEXT")
        world_event_columns = {row["name"] for row in connection.execute("PRAGMA table_info(world_events)")}
        if "is_public" not in world_event_columns:
            connection.execute("ALTER TABLE world_events ADD COLUMN is_public INTEGER NOT NULL DEFAULT 0 CHECK(is_public IN (0,1))")
        existing = connection.execute("SELECT COUNT(*) AS n FROM creations").fetchone()["n"]
        if existing == 0 and _seed_demo_enabled():
            for item in SAMPLE_CREATIONS:
                connection.execute(
                    """INSERT INTO creations
                    (id,beo_id,title,creator,location,domain,entity_kind,summary,archetype,depth,coherence,evidence_count,witnesses,witnessed_cents,accent,glyph,created_at,tags_json,is_sample)
                    VALUES (:id,:beo_id,:title,:creator,:location,:domain,:entity_kind,:summary,:archetype,:depth,:coherence,:evidence_count,:witnesses,:witnessed_cents,:accent,:glyph,:created_at,:tags_json,1)""",
                    {**item, "beo_id": make_beo_id(f"{item['entity_kind']} {item['creator']}"), "tags_json": json.dumps(item["tags"])}
                )
        # The pre-existing demo shipped with illustrative score and support
        # totals. Clear them so no demo value can be mistaken for observed data.
        connection.execute("UPDATE creations SET depth=NULL,coherence=NULL,evidence_count=0,witnesses=0,witnessed_cents=0 WHERE is_sample=1")
        for row in connection.execute("SELECT id,beo_id,creator,entity_kind,location,author_id,created_at FROM creations").fetchall():
            entity_id = f"entity-{row['id']}"
            connection.execute(
                "INSERT OR IGNORE INTO entities(id,beo_id,display_name,entity_kind,location,visibility,owner_id,created_at) VALUES(?,?,?,?,?,'public',?,?)",
                (entity_id, row["beo_id"], row["creator"], row["entity_kind"], row["location"], row["author_id"], row["created_at"]),
            )
            connection.execute("UPDATE creations SET entity_id=? WHERE id=? AND entity_id IS NULL", (entity_id, row["id"]))
        ensure_profile_entities(connection)


def ensure_profile_entities(connection) -> None:
    """Backfill private profile BEO records for accounts created by older builds."""
    users = connection.execute("SELECT id,username,created_at FROM users").fetchall()
    for user in users:
        exists = connection.execute("SELECT id FROM entities WHERE owner_id=? AND is_profile=1", (user["id"],)).fetchone()
        if exists:
            continue
        profile_id = f"profile-{uuid.uuid4().hex}"
        profile_beo_id = make_beo_id(f"profile:{uuid.uuid4().hex}")
        connection.execute("INSERT INTO entities(id,beo_id,display_name,entity_kind,location,visibility,owner_id,is_profile,created_at) VALUES(?,?,?,'Person','', 'private',?,1,?)", (profile_id, profile_beo_id, user["username"], user["id"], user["created_at"]))


EVM_INDEXER: evm_indexer.EVMIndexer | None = None
EVM_INDEXER_CONFIG_ERROR = False
EVM_INDEXER_REQUIRES_TIMESCALE = False
EMAIL_AUTH_CONFIG: email_auth.SMTPConfig | None = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    global EVM_INDEXER, EVM_INDEXER_CONFIG_ERROR, EVM_INDEXER_REQUIRES_TIMESCALE, EMAIL_AUTH_CONFIG
    EMAIL_AUTH_CONFIG = email_auth.config_from_env()
    # Native accelerators are optional: the Rust digest path has a pure-Python
    # fallback and the C++ core serves only the sensor endpoint. Missing
    # libraries are reported by /api/health instead of blocking startup.
    try:
        rust_integrity.ensure_available()
    except Exception:
        pass
    try:
        signal_processing.ensure_available()
    except Exception:
        pass
    initialize_database()
    with media_storage_write_lock():
        reconcile_media_storage()
    EVM_INDEXER = None
    EVM_INDEXER_CONFIG_ERROR = False
    EVM_INDEXER_REQUIRES_TIMESCALE = False
    try:
        indexer_config = evm_indexer.config_from_env()
    except evm_indexer.ConfigurationError:
        indexer_config = None
        EVM_INDEXER_CONFIG_ERROR = True
    if indexer_config is not None and not IS_TIMESCALE:
        EVM_INDEXER_REQUIRES_TIMESCALE = True
    elif indexer_config is not None:
        EVM_INDEXER = evm_indexer.EVMIndexer(indexer_config)
        EVM_INDEXER.start()
    try:
        yield
    finally:
        if EVM_INDEXER is not None:
            EVM_INDEXER.stop()
        EVM_INDEXER = None


app = FastAPI(title="TRION · Witness the work", version="0.1.0", lifespan=lifespan)
fastapi_app = app


class RequestBodyTooLarge(Exception):
    pass


class APIRequestSafetyMiddleware:
    """Apply response security headers and enforce a streaming API body limit."""

    def __init__(self, app, max_body_bytes: int = 1_000_000):
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        is_api = scope.get("path", "").startswith("/api/")
        is_media_upload = (
            scope.get("method") == "POST"
            and re.fullmatch(r"/api/creations/[A-Za-z0-9_-]{1,160}/media", scope.get("path", "")) is not None
            and headers.get(b"content-type", b"").lower().startswith(b"multipart/form-data")
        )
        body_limit = MAX_MEDIA_REQUEST_BYTES if is_media_upload else self.max_body_bytes
        response_started = False
        received_bytes = 0
        upload_slot_acquired = False

        async def secure_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                policy = {
                    b"x-content-type-options": b"nosniff",
                    b"x-frame-options": b"DENY",
                    b"referrer-policy": b"no-referrer",
                    b"permissions-policy": b"camera=(), microphone=(), geolocation=()",
                    b"content-security-policy": b"default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
                }
                if scope.get("path", "").startswith("/api/media/"):
                    policy[b"content-security-policy"] = b"default-src 'none'; img-src 'self'; media-src 'self'; sandbox; base-uri 'none'; form-action 'none'"
                    policy[b"cross-origin-resource-policy"] = b"same-origin"
                if is_api:
                    policy[b"cache-control"] = b"no-store"
                if scope.get("scheme") == "https":
                    policy[b"strict-transport-security"] = b"max-age=31536000; includeSubDomains"
                policy_keys = set(policy)
                message = {
                    **message,
                    "headers": [(key, value) for key, value in message.get("headers", []) if key.lower() not in policy_keys]
                    + list(policy.items()),
                }
            await send(message)

        async def limited_receive():
            nonlocal received_bytes
            message = await receive()
            if is_api and message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > body_limit:
                    raise RequestBodyTooLarge()
            return message

        declared_length = headers.get(b"content-length", b"")
        try:
            too_large_by_header = is_api and int(declared_length) > body_limit
        except (TypeError, ValueError):
            too_large_by_header = False

        try:
            if is_media_upload:
                upload_slot_acquired = MEDIA_UPLOAD_SLOTS.acquire(blocking=False)
                if not upload_slot_acquired:
                    await Response(
                        status_code=429,
                        content="Media uploads are busy. Wait briefly and try again.",
                        headers={"Retry-After": "2"},
                    )(scope, receive, secure_send)
                    return
            if too_large_by_header:
                await Response(status_code=413, content="Request body too large.")(scope, receive, secure_send)
            else:
                await self.app(scope, limited_receive, secure_send)
        except RequestBodyTooLarge:
            if not response_started:
                await Response(status_code=413, content="Request body too large.")(scope, receive, secure_send)
        finally:
            if upload_slot_acquired:
                MEDIA_UPLOAD_SLOTS.release()


SESSION_COOKIE = "trion_session"
CSRF_COOKIE = "trion_csrf"
SESSION_TTL_SECONDS = 12 * 60 * 60
RECOVERY_CODE_COUNT = 10
MAX_CONCURRENT_PASSWORD_OPERATIONS = 2
PASSWORD_WORK_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_PASSWORD_OPERATIONS)
LOGIN_WINDOW_SECONDS = 15 * 60
MAX_FAILED_LOGINS_PER_IP = 5
MAX_FAILED_LOGINS_PER_ACCOUNT = 20
MAX_REGISTRATIONS_PER_IP = 5
MAX_EMAIL_VERIFICATION_REQUESTS_PER_ADDRESS = 3
MAX_EMAIL_CHANGES_PER_ACCOUNT = 3
MAX_PAYMENT_ACTIONS_PER_IP = 12
DUMMY_PASSWORD_SALT = "00" * 16
DUMMY_PASSWORD_DIGEST = "00" * 32


def audit(connection: sqlite3.Connection, user_id: str | None, event_type: str, payload: object) -> str:
    if IS_TIMESCALE:
        # Keep the local hash chain linear when concurrent API workers write.
        connection.execute("SELECT pg_advisory_xact_lock(?)", (72184960872656,))
    payload_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()
    previous = connection.execute("SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    previous_hash = previous["entry_hash"] if previous else "0" * 64
    created_at = utc_now()
    entry_hash = hashlib.sha3_256(f"{previous_hash}|{event_type}|{payload_hash}|{created_at}".encode("utf-8")).hexdigest()
    connection.execute("INSERT INTO audit_log(user_id,event_type,payload_hash,previous_hash,entry_hash,created_at) VALUES(?,?,?,?,?,?)", (user_id, event_type, payload_hash, previous_hash, entry_hash, created_at))
    return entry_hash


def record_world_event(
    connection,
    *,
    aggregate_type: str,
    aggregate_id: str,
    event_type: str,
    actor_id: str | None,
    payload: dict,
    creation_id: str | None = None,
    entity_id: str | None = None,
    is_public: bool = False,
) -> str:
    """Persist an explicit user action and its protocol-derived integrity digest."""
    created_at = utc_now()
    payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    strands = protocol.complementary_strands(payload_json)
    event_hash = strands["sense"]
    connection.execute(
        "INSERT INTO world_events(occurred_at,aggregate_type,aggregate_id,actor_id,event_type,payload_json,event_hash,is_public,protocol_version) VALUES(?,?,?,?,?,?,?,?,?)",
        (created_at, aggregate_type, aggregate_id, actor_id, event_type, payload_json, event_hash, bool(is_public), "world-v1"),
    )
    if creation_id and entity_id:
        signal_id = uuid.uuid4().hex
        outputs = {**strands, "formula": "complementary_strands", "integrity_only": True}
        connection.execute(
            "INSERT INTO derived_signals(id,creation_id,entity_id,formula,protocol_version,inputs_json,outputs_json,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (signal_id, creation_id, entity_id, "complementary_strands", "world-v1", payload_json, json.dumps(outputs, sort_keys=True, separators=(",", ":")), "integrity_only", created_at),
        )
    return event_hash


def request_user(request: Request) -> dict | None:
    raw_token = request.cookies.get(SESSION_COOKIE)
    if not raw_token:
        return None
    with db() as connection:
        row = connection.execute("SELECT u.id,u.username,u.role,u.created_at,u.email,u.email_verified_at,s.csrf_token,s.expires_at,s.session_hash FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.session_hash=?", (token_digest(raw_token),)).fetchone()
        if row is None:
            return None
        if row["expires_at"] <= time.time():
            connection.execute("DELETE FROM sessions WHERE session_hash=?", (row["session_hash"],))
            return None
    record = dict(row)
    record["role"] = effective_role(record["username"], record["role"])
    return record


def local_admin_usernames() -> set[str]:
    """Local reviewer usernames from TRION_LOCAL_ADMIN_USERNAMES (comma separated).

    This is a local-machine convenience only. It is not a remote authorization
    boundary and does not create a distributed governance role.
    """
    raw = os.getenv("TRION_LOCAL_ADMIN_USERNAMES", "")
    return {part.strip().casefold() for part in raw.split(",") if part.strip()}


def effective_role(username: str, role: str) -> str:
    if isinstance(username, str) and username.casefold() in local_admin_usernames():
        return "admin"
    return role


def require_user(request: Request) -> dict:
    user = request_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to make changes. Your account stays on this computer.")
    return user


def require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin:
        raise HTTPException(status_code=403, detail="A same-origin request is required.")
    try:
        parsed = urlsplit(origin)
        expected = f"{request.url.scheme}://{request.headers.get('host', '')}"
        actual = f"{parsed.scheme}://{parsed.netloc}"
    except ValueError:
        raise HTTPException(status_code=403, detail="Invalid request origin.")
    if actual.lower() != expected.lower() or parsed.scheme not in {"http", "https"}:
        raise HTTPException(status_code=403, detail="Cross-origin changes are not allowed.")


def require_csrf(request: Request) -> None:
    require_same_origin(request)
    user = request_user(request)
    cookie_token = request.cookies.get(CSRF_COOKIE, "")
    header_token = request.headers.get("x-csrf-token", "")
    if user is None or not cookie_token or not header_token or not secrets.compare_digest(cookie_token, header_token) or not secrets.compare_digest(cookie_token, user["csrf_token"]):
        raise HTTPException(status_code=403, detail="The security token is missing or expired. Refresh and sign in again.")


def _dependency_tree_uses(dependant, dependency) -> bool:
    return dependant.call is dependency or any(
        _dependency_tree_uses(child, dependency) for child in dependant.dependencies
    )


def witness_world_openapi():
    """Publish the custom session-cookie and double-submit CSRF contract."""
    if fastapi_app.openapi_schema is not None:
        return fastapi_app.openapi_schema
    schema = get_openapi(title=fastapi_app.title, version=fastapi_app.version, routes=fastapi_app.routes)
    components = schema.setdefault("components", {}).setdefault("securitySchemes", {})
    components.update({
        "WitnessSessionCookie": {
            "type": "apiKey", "in": "cookie", "name": SESSION_COOKIE,
            "description": "Opaque 12-hour session cookie. HttpOnly and SameSite=Strict.",
        },
        "WitnessCsrfCookie": {
            "type": "apiKey", "in": "cookie", "name": CSRF_COOKIE,
            "description": "Readable double-submit value tied to the active session.",
        },
        "WitnessCsrfHeader": {
            "type": "apiKey", "in": "header", "name": "X-CSRF-Token",
            "description": "Must match the trion_csrf cookie and active session value.",
        },
    })
    for route in fastapi_app.routes:
        dependant = getattr(route, "dependant", None)
        path = getattr(route, "path_format", None)
        if dependant is None or path not in schema.get("paths", {}):
            continue
        uses_session = _dependency_tree_uses(dependant, require_user)
        uses_csrf = _dependency_tree_uses(dependant, require_csrf)
        if not uses_session and not uses_csrf:
            continue
        for method in getattr(route, "methods", set()):
            operation = schema["paths"][path].get(method.lower())
            if operation is None:
                continue
            requirement = {"WitnessSessionCookie": []} if (uses_session or uses_csrf) else {}
            if uses_csrf:
                requirement.update({"WitnessCsrfCookie": [], "WitnessCsrfHeader": []})
                parameters = operation.setdefault("parameters", [])
                if not any(item.get("in") == "header" and item.get("name", "").lower() == "origin" for item in parameters):
                    parameters.append({
                        "name": "Origin", "in": "header", "required": True,
                        "description": "Must match the request's scheme and Host; cross-origin writes are rejected.",
                        "schema": {"type": "string"},
                    })
            operation["security"] = [requirement]
    fastapi_app.openapi_schema = schema
    return fastapi_app.openapi_schema


fastapi_app.openapi = witness_world_openapi


def require_password_capacity():
    """Bound concurrent memory-hard password work in each API process."""
    if not PASSWORD_WORK_SLOTS.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Authentication is busy. Wait briefly and try again.",
            headers={"Retry-After": "2"},
        )
    try:
        yield
    finally:
        PASSWORD_WORK_SLOTS.release()


def require_media_write_lock():
    with media_storage_write_lock():
        yield


def ip_key(request: Request) -> str:
    address = request.client.host if request.client else "unknown"
    return hashlib.sha256(address.encode("utf-8")).hexdigest()


def reserve_payment_provider_action(request: Request) -> None:
    bucket = hashlib.sha256(("payment-provider:" + ip_key(request)).encode("ascii")).hexdigest()
    with db() as connection:
        attempt = reserve_limited_auth_attempt(connection, bucket, MAX_PAYMENT_ACTIONS_PER_IP)
    if attempt is None:
        raise HTTPException(status_code=429, detail="Payment requests are temporarily limited. Try again later.")


def account_attempt_key(username: str) -> str:
    """Return a non-plaintext stable bucket for a normalized username."""
    normalized = unicodedata.normalize("NFKC", username).strip().casefold()
    return hashlib.sha256(("account:" + normalized).encode("utf-8")).hexdigest()


def registration_attempt_key(address_hash: str) -> str:
    return hashlib.sha256(("registration:" + address_hash).encode("ascii")).hexdigest()


def email_verification_attempt_key(email: str) -> str:
    normalized = email.strip().casefold()
    return hashlib.sha256(("email-verification:" + normalized).encode("utf-8")).hexdigest()


def normalize_recovery_code(value: str) -> str | None:
    compact = re.sub(r"[-\s]", "", value).upper()
    return compact if re.fullmatch(r"[0-9A-F]{32}", compact) else None


def generate_recovery_codes() -> tuple[list[str], list[dict[str, str]]]:
    codes: list[str] = []
    records: list[dict[str, str]] = []
    created_at = utc_now()
    for _ in range(RECOVERY_CODE_COUNT):
        raw_code = secrets.token_hex(16).upper()
        code = "-".join(raw_code[index:index + 4] for index in range(0, len(raw_code), 4))
        salt = secrets.token_bytes(16)
        codes.append(code)
        records.append({
            "id": uuid.uuid4().hex,
            "code_salt": salt.hex(),
            "code_hash": hashlib.sha256(salt + raw_code.encode("ascii")).hexdigest(),
            "created_at": created_at,
        })
    return codes, records


def store_recovery_codes(connection, user_id: str, records: list[dict[str, str]]) -> None:
    for record in records:
        connection.execute(
            "INSERT INTO account_recovery_codes(id,user_id,code_salt,code_hash,created_at,used_at) "
            "VALUES(?,?,?,?,?,NULL)",
            (record["id"], user_id, record["code_salt"], record["code_hash"], record["created_at"]),
        )


EMAIL_VERIFICATION_TTL_SECONDS = 24 * 60 * 60


def issue_email_verification(connection, user_id: str) -> str:
    raw_token = new_token()
    now = time.time()
    connection.execute("DELETE FROM email_verification_tokens WHERE user_id=?", (user_id,))
    connection.execute(
        "INSERT INTO email_verification_tokens(id,user_id,token_hash,created_at,expires_at,consumed_at) "
        "VALUES(?,?,?,?,?,NULL)",
        (uuid.uuid4().hex, user_id, token_digest(raw_token), utc_now(), now + EMAIL_VERIFICATION_TTL_SECONDS),
    )
    return raw_token


def deliver_verification_email(recipient: str, username: str, token: str) -> None:
    if EMAIL_AUTH_CONFIG is None:
        raise RuntimeError("Email verification delivery was requested without SMTP configuration.")
    email_auth.send_verification_email(EMAIL_AUTH_CONFIG, recipient, username, token)


def matching_recovery_code(code: str, rows: list[dict]) -> str | None:
    normalized = normalize_recovery_code(code)
    candidate = normalized or ("0" * 32)
    matched_id = None
    for row in rows:
        salt = bytes.fromhex(row["code_salt"])
        calculated = hashlib.sha256(salt + candidate.encode("ascii")).hexdigest()
        if normalized is not None and secrets.compare_digest(calculated, row["code_hash"]):
            matched_id = row["id"]
    if not rows:
        secrets.compare_digest(
            hashlib.sha256(bytes(16) + candidate.encode("ascii")).hexdigest(),
            "0" * 64,
        )
    return matched_id


def lock_rate_limit_buckets(connection, bucket_hashes: list[str]) -> None:
    """Serialize counter checks and reservations on all active rate-limit buckets."""
    if not IS_TIMESCALE:
        return
    lock_ids = {
        int.from_bytes(
            hashlib.sha256(("trion-auth-rate:" + bucket_hash).encode("ascii")).digest()[:8],
            "big",
            signed=True,
        )
        for bucket_hash in bucket_hashes
    }
    for lock_id in sorted(lock_ids):
        connection.execute("SELECT pg_advisory_xact_lock(?)", (lock_id,))


def reserve_registration_attempt(connection, registration_hash: str) -> str | None:
    return reserve_limited_auth_attempt(connection, registration_hash, MAX_REGISTRATIONS_PER_IP)


def reserve_limited_auth_attempt(connection, bucket_hash: str, limit: int) -> str | None:
    lock_rate_limit_buckets(connection, [bucket_hash])
    since = time.time() - LOGIN_WINDOW_SECONDS
    connection.execute("DELETE FROM login_attempts WHERE attempted_at < ?", (since - 86400,))
    count = connection.execute(
        "SELECT COUNT(*) AS n FROM login_attempts WHERE ip_hash=? AND attempted_at>=?",
        (bucket_hash, since),
    ).fetchone()["n"]
    if count >= limit:
        return None
    attempt_key = uuid.uuid4().hex
    connection.execute(
        "INSERT INTO login_attempts(ip_hash,attempted_at,succeeded,attempt_key) VALUES(?,?,0,?)",
        (bucket_hash, time.time(), attempt_key),
    )
    return attempt_key


def reserve_login_attempt(
    connection,
    address_hash: str,
    account_hash: str,
) -> str | None:
    lock_rate_limit_buckets(connection, [address_hash, account_hash])
    since = time.time() - LOGIN_WINDOW_SECONDS
    connection.execute("DELETE FROM login_attempts WHERE attempted_at < ?", (since - 86400,))
    ip_count = connection.execute(
        "SELECT COUNT(*) AS n FROM login_attempts "
        "WHERE ip_hash=? AND succeeded=0 AND attempted_at>=?",
        (address_hash, since),
    ).fetchone()["n"]
    if ip_count >= MAX_FAILED_LOGINS_PER_IP:
        return None
    account_count = connection.execute(
        "SELECT COUNT(*) AS n FROM login_attempts "
        "WHERE ip_hash=? AND succeeded=0 AND attempted_at>=?",
        (account_hash, since),
    ).fetchone()["n"]
    if account_count >= MAX_FAILED_LOGINS_PER_ACCOUNT:
        return None

    attempt_key = uuid.uuid4().hex
    now = time.time()
    for bucket, suffix in ((address_hash, "ip"), (account_hash, "account")):
        connection.execute(
            "INSERT INTO login_attempts(ip_hash,attempted_at,succeeded,attempt_key) VALUES(?,?,0,?)",
            (bucket, now, f"{attempt_key}-{suffix}"),
        )
    return attempt_key


def record_login_attempt(
    connection,
    address_hash: str,
    account_hash: str,
    attempt_key: str,
    succeeded: bool,
) -> None:
    """Clear hashed failure buckets after a verified account login."""
    if succeeded:
        lock_rate_limit_buckets(connection, [address_hash, account_hash])
        connection.execute(
            "UPDATE login_attempts SET succeeded=1 WHERE attempt_key IN (?,?)",
            (f"{attempt_key}-ip", f"{attempt_key}-account"),
        )
        connection.execute(
            "DELETE FROM login_attempts WHERE ip_hash IN (?,?) AND succeeded=0",
            (address_hash, account_hash),
        )


def start_session(connection: sqlite3.Connection, user_id: str) -> tuple[str, str]:
    raw = new_token()
    csrf = new_token()
    now = time.time()
    connection.execute("INSERT INTO sessions(session_hash,user_id,csrf_token,created_at,expires_at) VALUES(?,?,?,?,?)", (token_digest(raw), user_id, csrf, now, now + SESSION_TTL_SECONDS))
    return raw, csrf


def set_auth_cookies(response: Response, request: Request, raw: str, csrf: str) -> None:
    secure = request.url.scheme == "https"
    response.set_cookie(SESSION_COOKIE, raw, max_age=SESSION_TTL_SECONDS, httponly=True, secure=secure, samesite="strict", path="/")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=SESSION_TTL_SECONDS, httponly=False, secure=secure, samesite="strict", path="/")


def clear_auth_cookies(response: Response, request: Request) -> None:
    secure = request.url.scheme == "https"
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=secure, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/", httponly=False, secure=secure, samesite="strict")


class RegisterInput(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[\w .'-]+$")
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)
    email: str | None = Field(default=None, min_length=3, max_length=254)


class EmailVerificationInput(BaseModel):
    token: str = Field(min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class EmailResendInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class EmailChangeInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    current_password: str = Field(min_length=1, max_length=128)


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=128)


class RecoveryInput(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    recovery_code: str = Field(min_length=8, max_length=64)
    new_password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


class RecoveryCodesInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)


class PasswordChangeInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)


class AccountDeleteInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)


def _trim_required_text(value):
    if isinstance(value, str):
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
    return value


class ProfileInput(BaseModel):
    display_name: str = Field(min_length=2, max_length=80)
    location: str = Field(default="", max_length=100)
    visibility: Literal["private", "unlisted", "public"] = "private"

    @field_validator("display_name", mode="before")
    @classmethod
    def trim_display_name(cls, value):
        return _trim_required_text(value)


class FormulaInput(BaseModel):
    formula: str = Field(min_length=2, max_length=80)
    inputs: dict = Field(default_factory=dict)


class SensorFrameInput(BaseModel):
    sample_rate_hz: float = Field(gt=0, le=1_000_000_000)
    samples: list[float] = Field(min_length=2, max_length=16_384)

    @field_validator("sample_rate_hz")
    @classmethod
    def finite_sample_rate(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("sample_rate_hz must be finite")
        return value

    @field_validator("samples")
    @classmethod
    def bounded_finite_power_of_two_frame(cls, values: list[float]) -> list[float]:
        if len(values) < 2 or len(values) & (len(values) - 1):
            raise ValueError("samples must contain a power-of-two frame of at least 2 values")
        if not all(math.isfinite(value) for value in values):
            raise ValueError("samples must contain only finite numbers")
        return values


class SpectralAnalysisResponse(BaseModel):
    sample_count: int
    sample_rate_hz: float
    rms_amplitude: float
    dominant_frequency_hz: float
    normalized_spectral_entropy: float
    positive_frequency_power: float
    sensor_calibration_verified: bool
    status: Literal["research_candidate"]
    source: Literal["caller_supplied_frame"]
    persisted: Literal[False]
    notice: str


class FormulaOperationResponse(BaseModel):
    name: str
    required_inputs: list[str]
    optional_inputs: list[str]


class FormulaLayerResponse(BaseModel):
    formula_id: str
    status: str
    implemented: bool
    limitation: str


class FormulaCatalogResponse(BaseModel):
    specification: str
    formula_count_claimed_by_source: int
    callable_operation_count: int
    formula_count_note: str
    operations: list[FormulaOperationResponse]
    calculators: list[str]
    signal_types: list[str]
    weight_profiles: list[str]
    asset_profiles: list[str]
    layers: list[FormulaLayerResponse]
    proofs_claimed_by_source: int
    proofs_independently_verified: int
    deployment_state: str


class FormulaCalculationResponse(BaseModel):
    id: str
    formula: str
    result: Any
    record_hash: str
    status: Literal["research_candidate"]
    notice: str


class FormulaHistoryItemResponse(BaseModel):
    id: str
    formula: str
    inputs: dict[str, Any]
    result: Any
    created_at: str
    record_hash: str


class CreationInput(BaseModel):
    title: str = Field(min_length=4, max_length=110)
    creator: str = Field(min_length=2, max_length=70)
    location: str = Field(default="", max_length=80)
    domain: str = Field(min_length=2, max_length=50)
    entity_kind: Literal["Person", "Collective", "Plant", "Animal", "Ecosystem", "Nation", "AI Agent", "Object", "Place", "Other"] = "Person"
    summary: str = Field(min_length=20, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=8)
    public: bool = False

    @field_validator("title", "creator", "domain", "summary", mode="before")
    @classmethod
    def trim_required_creation_text(cls, value):
        return _trim_required_text(value)


class WitnessInput(BaseModel):
    note: str = Field(default="", max_length=280)


class CommentInput(BaseModel):
    body: str = Field(min_length=2, max_length=1000)

    @field_validator("body", mode="before")
    @classmethod
    def trim_required_comment_text(cls, value):
        return _trim_required_text(value)


class ActionInput(BaseModel):
    beo_id: str | None = None
    action_type: str
    title: str = Field(min_length=3, max_length=140)
    detail: str = Field(default="", max_length=5000)
    creation_id: str | None = None
    source: Literal["web", "ussd", "android", "api", "system"] = "web"
    evidence_uri: str | None = Field(default=None, max_length=1000)
    is_public: bool = True


class ReadingInput(BaseModel):
    kind: Literal[
        "biological_capital", "liquidity", "energy", "sovereign", "species", "rhythm"
    ]
    inputs: dict[str, Any] = Field(default_factory=dict)
    note: str = Field(default="", max_length=500)
    is_public: bool = True
    calibration: dict[str, Any] | None = None


class EntityResolutionInput(BaseModel):
    addresses: list[dict[str, Any]] = Field(min_length=2, max_length=500)


class FitnessOutcomeInput(BaseModel):
    predicted: float
    realized: float
    note: str = Field(default="", max_length=500)


class AnimaDocumentsInput(BaseModel):
    documents: list[dict[str, Any]] = Field(min_length=1, max_length=20)


class AnimaSourceEventInput(BaseModel):
    source: str = Field(min_length=1, max_length=120)
    event: Literal["verified", "falsified", "manipulation_detected", "conflict_of_interest"]
    note: str = Field(default="", max_length=500)


class ConsensusObservationInput(BaseModel):
    validator_id: str = Field(min_length=5, max_length=80)
    prediction: float
    correlation_to_median: float = Field(ge=-1, le=1)


class ConsensusRoundInput(BaseModel):
    checkpoint_root: str = Field(min_length=64, max_length=64)
    observations: list[ConsensusObservationInput] = Field(min_length=2, max_length=200)
    reference_value: float
    delta_base: float = Field(default=0.05, ge=0)
    volatility: float = Field(default=0.0, ge=0, le=1)


class TrajectoryReviewInput(BaseModel):
    decision: Literal["clear", "maintain"]
    note: str = Field(default="", max_length=500)


class ValidatorRegistrationInput(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)
    public_key_hex: str = Field(min_length=64, max_length=64)
    stake: float = Field(ge=0)
    continent: str = Field(min_length=1, max_length=40)
    region: str = Field(min_length=1, max_length=80)
    jurisdiction: str = Field(min_length=1, max_length=80)
    endpoint: str = Field(default="", max_length=200)


class ValidatorAttestationInput(BaseModel):
    validator_id: str = Field(min_length=5, max_length=80)
    checkpoint_root: str = Field(min_length=64, max_length=64)
    signature_hex: str = Field(min_length=128, max_length=128)
    signed_at: str = Field(min_length=10, max_length=64)


class ValidatorIncidentInput(BaseModel):
    validator_id: str = Field(min_length=5, max_length=80)
    condition: Literal[
        "COORDINATED_ATTACK_CONFIRMED",
        "SUSTAINED_LOW_ACCURACY",
        "HARDWARE_SECURITY_FAILURE",
        "UPTIME_FAILURE",
        "SYBIL_CLUSTER_CONFIRMED",
    ]
    evidence: dict[str, Any] = Field(default_factory=dict)
    below_threshold_days: float = Field(default=0.0, ge=0)
    uptime_shortfall_days: float = Field(default=0.0, ge=0)


class DisputeInput(BaseModel):
    bond: float = Field(gt=0)
    reviewers: list[str] = Field(default_factory=list, max_length=20)


class DisputeResolutionInput(BaseModel):
    outcome: Literal["upheld", "rejected"]
    reviewers: list[str] = Field(default_factory=list, max_length=20)


class EvidenceInput(BaseModel):
    evidence_type: Literal["observation", "field_note", "measurement", "design", "learning", "source"] = "field_note"
    title: str = Field(min_length=4, max_length=140)
    detail: str = Field(min_length=12, max_length=5000)
    source_uri: str | None = Field(default=None, max_length=1000)
    visibility: Literal["public", "unlisted", "private"] = "private"

    @field_validator("title", "detail", mode="before")
    @classmethod
    def trim_required_evidence_text(cls, value):
        return _trim_required_text(value)


class ResearchClaimInput(BaseModel):
    title: str = Field(min_length=4, max_length=160)
    domain: str = Field(min_length=2, max_length=80)
    claim_statement: str = Field(min_length=20, max_length=3000)
    method: str = Field(min_length=20, max_length=5000)
    falsification_criteria: str = Field(min_length=20, max_length=3000)

    @field_validator("title", "domain", "claim_statement", "method", "falsification_criteria", mode="before")
    @classmethod
    def trim_required_claim_text(cls, value):
        return _trim_required_text(value)


class ResearchClaimStatusInput(BaseModel):
    status: Literal["open", "paused", "archived"]


class ResearchEvidenceInput(BaseModel):
    evidence_type: Literal["observation", "dataset", "analysis", "replication", "source", "other"] = "observation"
    reported_outcome: Literal["reported_supports", "reported_refutes", "inconclusive", "not_assessed"]
    title: str = Field(min_length=4, max_length=160)
    detail: str = Field(min_length=12, max_length=5000)
    source_uri: str | None = Field(default=None, max_length=1000)
    visibility: Literal["private", "public"] = "private"

    @field_validator("title", "detail", mode="before")
    @classmethod
    def trim_required_report_text(cls, value):
        return _trim_required_text(value)


class FundingIntentInput(BaseModel):
    amount_cents: int = Field(ge=1, le=10000000)
    currency: str = Field(default="USD", min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    idempotency_key: str = Field(min_length=16, max_length=100)


class InvestmentInput(BaseModel):
    beo_id: str
    amount_units: int = Field(ge=1, le=10_000_000)
    idempotency_key: str | None = Field(default=None, min_length=16, max_length=100)
    creation_id: str | None = None


class PayoutAccountResolveInput(BaseModel):
    settlement_bank: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    account_number: str = Field(min_length=6, max_length=20, pattern=r"^\d{6,20}$")
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")


class PayoutAccountInput(PayoutAccountResolveInput):
    confirm_account_name: str = Field(min_length=1, max_length=120)


class PayoutAccountResolutionResponse(BaseModel):
    account_name: str
    bank_code: str
    last4: str
    currency: str
    confirmation_required: Literal[True]


class PayoutAccountResponse(BaseModel):
    provider: Literal["paystack"]
    status: Literal["ready"]
    currency: str
    account_last4: str
    connected: Literal[True]


class PayoutAccountStatusResponse(BaseModel):
    payment_processing: Literal["ready", "not_configured", "misconfigured"]
    connected: bool
    currency: str | None
    account_last4: str | None


class SupportCheckoutResponse(BaseModel):
    id: str
    creation_id: str
    amount_cents: int
    currency: str
    status: str
    payment_processed: bool
    checkout_url: str | None = None
    allocation_preview: dict[str, Any]
    message: str


class PaymentReturnResponse(BaseModel):
    reference: str
    status: Literal["settled", "pending", "failed"]
    payment_processed: bool
    message: str


class PaymentIntegrationStatusResponse(BaseModel):
    provider: Literal["paystack"]
    status: Literal["ready", "not_configured", "misconfigured"]
    currency: str | None
    hosted_checkout: bool
    verified_webhooks: bool
    creator_split: dict[str, int]
    notice: str


class PaymentBankResponse(BaseModel):
    name: str
    code: str


class ConnectionInput(BaseModel):
    partner_id: str = Field(min_length=1, max_length=40)


class ConnectionResponseInput(BaseModel):
    decision: Literal["accepted", "declined"]


class ResonanceResponse(BaseModel):
    formula: Literal["L0.3"]
    communicates: bool


class ConnectionCandidateResponse(BaseModel):
    id: str
    entity_id: str
    name: str
    role: str
    location: str
    domain: str
    creation_title: str
    why: str
    initials: str
    color: Literal["peach", "lilac", "mint", "gold", "blue"]
    shared_topics: list[str]
    resonance: ResonanceResponse
    requested: bool


class CreationIntegrityEventResponse(BaseModel):
    event_type: str
    occurred_at: datetime
    digest: str
    protocol_version: str
    matches: bool


class CreationIntegrityEvidenceResponse(BaseModel):
    title: str
    visibility: Literal["public", "unlisted", "private"]
    created_at: str
    digest: str
    matches: bool


class CreationIntegrityResponse(BaseModel):
    creation_id: str
    scope: Literal["owner", "public", "illustrative_example"]
    status: Literal["consistent", "mismatch", "partial", "no_history", "illustrative_example"]
    events: list[CreationIntegrityEventResponse]
    evidence: list[CreationIntegrityEvidenceResponse]
    truncated: bool = False
    notice: str


class TimelineBucketResponse(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    event_type: str
    count: int = Field(ge=0)


class WorldTimelineResponse(BaseModel):
    database: Literal["sqlite_local", "timescaledb"]
    days: int = Field(ge=1, le=180)
    buckets: list[TimelineBucketResponse]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    app: Literal["witness-world"]
    database: Literal["sqlite_local", "timescaledb"]
    timescaledb_version: str | None
    timescale_schema_version: int | None
    rust_integrity_core: Literal["ready"]
    signal_processing_core: Literal["ready"]
    payment_processing: Literal["ready", "not_configured", "misconfigured"]


class AuthenticatedUserStatusResponse(BaseModel):
    id: str
    username: str
    role: str
    email: str | None
    email_verified: bool


class AuthenticationStatusResponse(BaseModel):
    authenticated: bool
    user: AuthenticatedUserStatusResponse | None
    registration_available: bool
    email_verification_required: bool
    account_count: int = Field(ge=0)
    session_hours: int = Field(ge=1)
    database: Literal["sqlite_local", "timescaledb"]
    local_only: bool


class ProfileResponse(BaseModel):
    id: str
    beo_id: str
    display_name: str
    entity_kind: str
    location: str
    visibility: Literal["private", "unlisted", "public"]
    created_at: str


@app.get("/api/health", response_model=HealthResponse)
def health():
    try:
        try:
            rust_integrity.ensure_available()
            rust_status = "ready"
        except Exception:
            rust_status = "unavailable_python_fallback"
        try:
            signal_processing.ensure_available()
            signal_status = "ready"
        except Exception:
            signal_status = "unavailable_sensor_only"
        with db() as connection:
            connection.execute("SELECT 1 AS database_ok").fetchone()
            version = None
            reported_schema_version = None
            if IS_TIMESCALE:
                extension = connection.execute("SELECT extversion FROM pg_extension WHERE extname='timescaledb'").fetchone()
                hypertables = {
                    row["hypertable_name"]
                    for row in connection.execute(
                        "SELECT hypertable_name FROM timescaledb_information.hypertables"
                    ).fetchall()
                }
                schema_version = connection.execute(
                    "SELECT MAX(version) AS version FROM schema_migrations"
                ).fetchone()
                reported_schema_version = int(schema_version["version"] or 0) if schema_version else 0
                privileges = connection.execute(
                    "SELECT r.rolsuper,r.rolcreaterole,r.rolcreatedb,r.rolreplication,r.rolbypassrls, "
                    "has_database_privilege(current_user,current_database(),'CREATE') AS db_create, "
                    "has_schema_privilege(current_user,'public','CREATE') AS schema_create, "
                    "has_table_privilege(current_user,'audit_log','UPDATE') AS audit_update, "
                    "has_table_privilege(current_user,'audit_log','DELETE') AS audit_delete, "
                    "has_table_privilege(current_user,'commons_ledger','UPDATE') AS commons_update, "
                    "has_table_privilege(current_user,'commons_ledger','DELETE') AS commons_delete, "
                    "has_table_privilege(current_user,'payment_provider_events','UPDATE') AS payment_events_update, "
                    "has_table_privilege(current_user,'payment_provider_events','DELETE') AS payment_events_delete, "
                    "has_table_privilege(current_user,'evm_reorgs','UPDATE') AS reorg_update, "
                    "has_table_privilege(current_user,'evm_reorgs','DELETE') AS reorg_delete, "
                    "has_table_privilege(current_user,'akashic_entries','UPDATE') AS akashic_update, "
                    "has_table_privilege(current_user,'akashic_entries','DELETE') AS akashic_delete, "
                    "has_table_privilege(current_user,'genomic_keys','UPDATE') AS genomic_update, "
                    "has_table_privilege(current_user,'genomic_keys','DELETE') AS genomic_delete, "
                    "has_table_privilege(current_user,'validator_attestations','UPDATE') AS attestation_update, "
                    "has_table_privilege(current_user,'validator_attestations','DELETE') AS attestation_delete, "
                    "has_table_privilege(current_user,'ussd_receipts','UPDATE') AS ussd_receipt_update, "
                    "has_table_privilege(current_user,'ussd_receipts','DELETE') AS ussd_receipt_delete "
                    "FROM pg_roles r WHERE r.rolname=current_user"
                ).fetchone()
                email_token_privileges = connection.execute(
                    "SELECT has_table_privilege(current_user,'email_verification_tokens','SELECT') AS can_select, "
                    "has_table_privilege(current_user,'email_verification_tokens','INSERT') AS can_insert, "
                    "has_table_privilege(current_user,'email_verification_tokens','UPDATE') AS can_update, "
                    "has_table_privilege(current_user,'email_verification_tokens','DELETE') AS can_delete"
                ).fetchone()
                expected_hypertables = {"world_events", "witness_events", "evm_logs"}
                if (
                    extension is None
                    or not expected_hypertables.issubset(hypertables)
                    or schema_version is None
                    or int(schema_version["version"] or 0) < 7
                    or privileges is None
                    or any(bool(value) for value in privileges.values())
                    or email_token_privileges is None
                    or not all(bool(value) for value in email_token_privileges.values())
                ):
                    raise RuntimeError("TimescaleDB schema is not ready")
                version = extension["extversion"]
        return {
            "status": "ok",
            "app": "witness-world",
            "database": DATABASE_KIND,
            "timescaledb_version": version,
            "timescale_schema_version": reported_schema_version,
            "rust_integrity_core": rust_status,
            "signal_processing_core": signal_status,
            "payment_processing": payment_runtime_status(),
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail="The Witness World database is not ready.") from exc


@app.get("/api/integrations/evm/status")
def evm_integration_status(_: dict = Depends(require_user)):
    if EVM_INDEXER_CONFIG_ERROR:
        return {"enabled": False, "status": "misconfigured", "error_code": "configuration_invalid"}
    if EVM_INDEXER_REQUIRES_TIMESCALE:
        return {"enabled": False, "status": "disabled", "reason_code": "timescale_required"}
    if EVM_INDEXER is None:
        return {"enabled": False, "status": "disabled", "reason_code": "not_configured"}
    return EVM_INDEXER.status()


@app.post(
    "/api/integrations/sensors/analyze",
    response_model=SpectralAnalysisResponse,
    tags=["Research integrations"],
)
def analyze_sensor_frame(
    payload: SensorFrameInput,
    _: dict = Depends(require_user),
    _csrf: None = Depends(require_csrf),
):
    """Analyze caller-supplied samples without saving the frame or its result."""
    try:
        return signal_processing.analyze_frame(payload.samples, payload.sample_rate_hz)
    except signal_processing.SignalProcessingUnavailable as exc:
        raise HTTPException(status_code=503, detail="Signal-processing service is unavailable.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/integrations/evm/logs")
def evm_integration_logs(
    address: str | None = Query(default=None, min_length=42, max_length=42),
    from_block: int = Query(default=0, ge=0),
    to_block: int | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    cursor_block: int | None = Query(default=None, ge=0),
    cursor_transaction_index: int | None = Query(default=None, ge=0),
    cursor_log_index: int | None = Query(default=None, ge=0),
    _: dict = Depends(require_user),
):
    if EVM_INDEXER is None:
        raise HTTPException(status_code=409, detail="EVM chain ingestion is not configured.")
    if (cursor_block is None) != (cursor_transaction_index is None) or (cursor_block is None) != (cursor_log_index is None):
        raise HTTPException(status_code=400, detail="All three cursor values must be provided together.")
    configured_addresses = EVM_INDEXER.config.addresses
    normalized_address = address.lower() if address is not None else None
    if normalized_address is not None and normalized_address not in configured_addresses:
        raise HTTPException(status_code=400, detail="The requested address is not in the configured ingestion allowlist.")

    with db() as connection:
        state = connection.execute(
            "SELECT finalized_block FROM evm_chain_state WHERE chain_id=?",
            (EVM_INDEXER.config.chain_id,),
        ).fetchone()
        finalized_block = int(state["finalized_block"]) if state is not None else -1
        effective_to_block = finalized_block if to_block is None else min(to_block, finalized_block)
        if from_block > effective_to_block:
            return {
                "chain_id": EVM_INDEXER.config.chain_id,
                "finalized_block": finalized_block,
                "items": [],
                "next_cursor": None,
            }
        conditions = ["chain_id=?", "block_number>=?", "block_number<=?"]
        values: list[object] = [EVM_INDEXER.config.chain_id, from_block, effective_to_block]
        if normalized_address is not None:
            conditions.append("address=?")
            values.append(normalized_address)
        if cursor_block is not None:
            conditions.append(
                "(block_number<? OR (block_number=? AND transaction_index<?) "
                "OR (block_number=? AND transaction_index=? AND log_index<?))"
            )
            values.extend((cursor_block, cursor_block, cursor_transaction_index, cursor_block, cursor_transaction_index, cursor_log_index))
        rows = connection.execute(
            "SELECT block_number,block_timestamp,block_hash,transaction_hash,transaction_index,log_index,address,topics_json,data_hex "
            f"FROM evm_logs WHERE {' AND '.join(conditions)} "
            "ORDER BY block_number DESC,transaction_index DESC,log_index DESC LIMIT ?",
            (*values, limit + 1),
        ).fetchall()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    items = []
    for row in page_rows:
        item = dict(row)
        item["block_number"] = int(item["block_number"])
        item["transaction_index"] = int(item["transaction_index"])
        item["log_index"] = int(item["log_index"])
        item["topics"] = json.loads(item.pop("topics_json"))
        items.append(item)
    next_cursor = None
    if has_more and page_rows:
        last = page_rows[-1]
        next_cursor = {
            "block_number": int(last["block_number"]),
            "transaction_index": int(last["transaction_index"]),
            "log_index": int(last["log_index"]),
        }
    return {
        "chain_id": EVM_INDEXER.config.chain_id,
        "finalized_block": finalized_block,
        "items": items,
        "next_cursor": next_cursor,
    }


@app.get("/api/auth/status", response_model=AuthenticationStatusResponse)
def auth_status(request: Request):
    user = request_user(request)
    with db() as connection:
        account_count = connection.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    return {
        "authenticated": user is not None,
        "user": {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"],
            "email": user.get("email"),
            "email_verified": bool(user and user.get("email_verified_at")),
        } if user else None,
        "registration_available": True,
        "email_verification_required": EMAIL_AUTH_CONFIG is not None,
        "account_count": account_count,
        "session_hours": SESSION_TTL_SECONDS // 3600,
        "database": DATABASE_KIND,
        "local_only": True,
    }


@app.get("/api/profile", response_model=ProfileResponse)
def get_profile(user: dict = Depends(require_user)):
    with db() as connection:
        profile = connection.execute("SELECT id,beo_id,display_name,entity_kind,location,visibility,created_at FROM entities WHERE owner_id=? AND is_profile=1", (user["id"],)).fetchone()
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile record not found.")
    return dict(profile)


@app.put("/api/profile", response_model=ProfileResponse)
def update_profile(payload: ProfileInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        profile = connection.execute("SELECT id,visibility FROM entities WHERE owner_id=? AND is_profile=1", (user["id"],)).fetchone()
        if profile is None:
            raise HTTPException(status_code=404, detail="Profile record not found.")
        display_name = payload.display_name.strip()
        location = payload.location.strip()
        connection.execute("UPDATE entities SET display_name=?,location=?,visibility=? WHERE id=?", (display_name, location, payload.visibility, profile["id"]))
        record_world_event(connection, aggregate_type="profile", aggregate_id=profile["id"], actor_id=user["id"], event_type="account.profile_updated", payload={"profile_id": profile["id"], "visibility": payload.visibility, "location_shared": bool(location) and payload.visibility == "public"}, is_public=payload.visibility == "public")
        audit(connection, user["id"], "account.profile_updated", {"visibility": payload.visibility, "location_shared": bool(location) and payload.visibility == "public"})
        updated = connection.execute("SELECT id,beo_id,display_name,entity_kind,location,visibility,created_at FROM entities WHERE id=?", (profile["id"],)).fetchone()
    return dict(updated)


@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterInput, request: Request, response: Response, _password_slot: None = Depends(require_password_capacity)):
    require_same_origin(request)
    username = payload.username.strip()
    if len(username) < 3:
        raise HTTPException(status_code=422, detail="Use a username of at least 3 characters.")
    try:
        validate_new_password(payload.password, username=username)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    normalized_email = None
    if EMAIL_AUTH_CONFIG is not None:
        if not payload.email:
            raise HTTPException(status_code=422, detail="An email address is required on this server.")
        try:
            normalized_email = email_auth.normalize_email(payload.email)
        except ValueError as error:
            raise HTTPException(status_code=422, detail="Enter a valid email address.") from error
    elif payload.email:
        raise HTTPException(status_code=409, detail="Email verification is not configured on this server.")
    ip_hash = registration_attempt_key(ip_key(request))
    with db() as connection:
        attempt_key = reserve_registration_attempt(connection, ip_hash)
        if attempt_key is None:
            raise HTTPException(status_code=429, detail="Too many account attempts. Try again in 15 minutes.")
    recovery_codes, recovery_records = generate_recovery_codes()
    verification_token = None
    with db() as connection:
        salt, digest = password_hash(payload.password)
        user_id = uuid.uuid4().hex
        role = effective_role(username, "member")
        try:
            connection.execute(
                "INSERT INTO users(id,username,password_salt,password_hash,role,created_at,email,email_verified_at) "
                "VALUES(?,?,?,?,?,?,?,NULL)",
                (user_id, username, salt, digest, role, utc_now(), normalized_email),
            )
        except (sqlite3.IntegrityError, SQLAlchemyIntegrityError):
            raise HTTPException(status_code=409, detail="That username or email is already in use on this server.")
        store_recovery_codes(connection, user_id, recovery_records)
        if normalized_email is not None:
            verification_token = issue_email_verification(connection, user_id)
        profile_id = f"profile-{uuid.uuid4().hex}"
        profile_beo_id = make_beo_id(f"profile:{uuid.uuid4().hex}")
        profile_created_at = utc_now()
        connection.execute("INSERT INTO entities(id,beo_id,display_name,entity_kind,location,visibility,owner_id,is_profile,created_at) VALUES(?,?,?,'Person','', 'private',?,1,?)", (profile_id, profile_beo_id, username, user_id, profile_created_at))
        record_world_event(connection, aggregate_type="profile", aggregate_id=profile_id, actor_id=user_id, event_type="account.profile_created", payload={"profile_id": profile_id, "visibility": "private"})
        connection.execute("UPDATE login_attempts SET succeeded=1 WHERE attempt_key=?", (attempt_key,))
        raw = csrf = None
        if normalized_email is None:
            raw, csrf = start_session(connection, user_id)
        audit(connection, user_id, "account.register", {"role": role, "email_verification_required": normalized_email is not None})
    verification_email_sent = None
    if normalized_email is None:
        set_auth_cookies(response, request, raw, csrf)
    else:
        try:
            deliver_verification_email(normalized_email, username, verification_token)
            verification_email_sent = True
        except email_auth.EmailDeliveryError:
            # Keep the response successful so the one-time recovery codes are
            # delivered to the member even if SMTP is temporarily unavailable.
            verification_email_sent = False
    return {
        "authenticated": normalized_email is None,
        "email_verification_required": normalized_email is not None,
        "verification_email_sent": verification_email_sent,
        "user": {"id": user_id, "username": username, "role": role, "profile_id": profile_id, "email": normalized_email, "email_verified": normalized_email is None},
        "recovery_codes": recovery_codes,
    }


@app.post("/api/auth/email/verify")
def verify_email(payload: EmailVerificationInput, request: Request):
    require_same_origin(request)
    now = time.time()
    token_hash = token_digest(payload.token)
    with db() as connection:
        connection.execute("DELETE FROM email_verification_tokens WHERE expires_at<?", (now - 86400,))
        row = connection.execute(
            "SELECT t.id,t.user_id,t.expires_at,u.email,u.email_verified_at "
            "FROM email_verification_tokens t JOIN users u ON u.id=t.user_id "
            "WHERE t.token_hash=? AND t.consumed_at IS NULL",
            (token_hash,),
        ).fetchone()
        if row is None or row["expires_at"] <= now or row["email"] is None:
            raise HTTPException(status_code=400, detail="This email verification link is invalid or expired.")
        if row["email_verified_at"] is not None:
            raise HTTPException(status_code=400, detail="This email verification link is invalid or expired.")
        consumed_at = utc_now()
        consumed = connection.execute(
            "UPDATE email_verification_tokens SET consumed_at=? WHERE id=? AND consumed_at IS NULL AND expires_at>?",
            (consumed_at, row["id"], now),
        )
        if consumed.rowcount != 1:
            raise HTTPException(status_code=400, detail="This email verification link is invalid or expired.")
        verified = connection.execute(
            "UPDATE users SET email_verified_at=? WHERE id=? AND email_verified_at IS NULL",
            (consumed_at, row["user_id"]),
        )
        if verified.rowcount != 1:
            raise HTTPException(status_code=400, detail="This email verification link is invalid or expired.")
        connection.execute("DELETE FROM email_verification_tokens WHERE user_id=? AND id<>?", (row["user_id"], row["id"]))
        audit(connection, row["user_id"], "account.email_verified", {})
    return {"verified": True, "authenticated": False, "message": "Your email is verified. You can now sign in."}


@app.post("/api/auth/email/resend")
def resend_email_verification(payload: EmailResendInput, request: Request):
    require_same_origin(request)
    if EMAIL_AUTH_CONFIG is None:
        raise HTTPException(status_code=409, detail="Email verification is not configured on this server.")
    try:
        normalized_email = email_auth.normalize_email(payload.email)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Enter a valid email address.") from error
    with db() as connection:
        attempt_key = reserve_registration_attempt(connection, registration_attempt_key(ip_key(request)))
        if attempt_key is None:
            raise HTTPException(status_code=429, detail="Too many verification requests. Try again in 15 minutes.")
        email_attempt_key = email_verification_attempt_key(normalized_email)
        if reserve_limited_auth_attempt(connection, email_attempt_key, MAX_EMAIL_VERIFICATION_REQUESTS_PER_ADDRESS) is None:
            return {"message": "If this address can be verified, a verification email will be sent."}
        row = connection.execute(
            "SELECT id,username FROM users WHERE lower(email)=lower(?) AND email_verified_at IS NULL",
            (normalized_email,),
        ).fetchone()
        token = issue_email_verification(connection, row["id"]) if row else None
        if row:
            audit(connection, row["id"], "account.email_verification_resent", {})
    if row and token:
        try:
            deliver_verification_email(normalized_email, row["username"], token)
        except email_auth.EmailDeliveryError:
            pass
    return {"message": "If this address can be verified, a verification email will be sent."}


@app.put("/api/auth/email")
def change_account_email(
    payload: EmailChangeInput,
    request: Request,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
    _password_slot: None = Depends(require_password_capacity),
):
    if EMAIL_AUTH_CONFIG is None:
        raise HTTPException(status_code=409, detail="Email verification is not configured on this server.")
    try:
        normalized_email = email_auth.normalize_email(payload.email)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="Enter a valid email address.") from error
    with db() as connection:
        credentials = connection.execute(
            "SELECT username,password_salt,password_hash,email,email_verified_at FROM users WHERE id=?",
            (user["id"],),
        ).fetchone()
        if not credentials or not password_matches(
            payload.current_password,
            credentials["password_salt"],
            credentials["password_hash"],
        ):
            raise HTTPException(status_code=401, detail="Current password was not recognized.")
        if credentials["email"] and credentials["email"].casefold() == normalized_email.casefold() and credentials["email_verified_at"]:
            return {"email": credentials["email"], "email_verified": True, "verification_required": False}
        account_email_bucket = account_attempt_key("email-change:" + user["id"])
        if reserve_limited_auth_attempt(connection, account_email_bucket, MAX_EMAIL_CHANGES_PER_ACCOUNT) is None:
            raise HTTPException(status_code=429, detail="Too many email changes. Try again in 15 minutes.")
        try:
            connection.execute(
                "UPDATE users SET email=?,email_verified_at=NULL WHERE id=?",
                (normalized_email, user["id"]),
            )
        except (sqlite3.IntegrityError, SQLAlchemyIntegrityError) as error:
            raise HTTPException(status_code=409, detail="That email address is already in use.") from error
        connection.execute(
            "DELETE FROM sessions WHERE user_id=? AND session_hash<>?",
            (user["id"], user["session_hash"]),
        )
        token = issue_email_verification(connection, user["id"])
        audit(connection, user["id"], "account.email_changed", {})
        username = credentials["username"]
    verification_email_sent = True
    try:
        deliver_verification_email(normalized_email, username, token)
    except email_auth.EmailDeliveryError:
        verification_email_sent = False
    return {"email": normalized_email, "email_verified": False, "verification_required": True, "verification_email_sent": verification_email_sent}


@app.post("/api/auth/login")
def login(payload: LoginInput, request: Request, response: Response, _password_slot: None = Depends(require_password_capacity)):
    require_same_origin(request)
    address_hash = ip_key(request)
    normalized_username = payload.username.strip()
    account_hash = account_attempt_key(normalized_username)
    with db() as connection:
        attempt_key = reserve_login_attempt(connection, address_hash, account_hash)
        if attempt_key is None:
            raise HTTPException(status_code=429, detail="Too many sign-in attempts. Try again in 15 minutes.")
        row = connection.execute("SELECT id,username,password_salt,password_hash,role,email,email_verified_at FROM users WHERE lower(username)=lower(?)", (normalized_username,)).fetchone()
    password_valid = password_matches(
        payload.password,
        row["password_salt"] if row else DUMMY_PASSWORD_SALT,
        row["password_hash"] if row else DUMMY_PASSWORD_DIGEST,
    )
    valid = bool(row and password_valid)
    if not valid:
        raise HTTPException(status_code=401, detail="Username or password was not recognized.")
    if EMAIL_AUTH_CONFIG is not None and row["email"] is not None and row["email_verified_at"] is None:
        raise HTTPException(status_code=403, detail="Verify the email address for this account before signing in.")
    with db() as connection:
        record_login_attempt(connection, address_hash, account_hash, attempt_key, valid)
        raw, csrf = start_session(connection, row["id"])
        audit(connection, row["id"], "account.login", {})
    set_auth_cookies(response, request, raw, csrf)
    return {"authenticated": True, "user": {"id": row["id"], "username": row["username"], "role": effective_role(row["username"], row["role"])}}


@app.post("/api/auth/recover")
def recover_account(payload: RecoveryInput, request: Request, response: Response, _password_slot: None = Depends(require_password_capacity)):
    require_same_origin(request)
    address_hash = ip_key(request)
    username = payload.username.strip()
    try:
        validate_new_password(payload.new_password, username=username)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    account_hash = account_attempt_key(username)
    with db() as connection:
        attempt_key = reserve_login_attempt(connection, address_hash, account_hash)
        if attempt_key is None:
            raise HTTPException(status_code=429, detail="Too many account recovery attempts. Try again in 15 minutes.")
        user = connection.execute(
            "SELECT id,username,role,email,email_verified_at FROM users WHERE lower(username)=lower(?)",
            (username,),
        ).fetchone()
        recovery_rows = []
        if user:
            recovery_rows = connection.execute(
                "SELECT id,code_salt,code_hash FROM account_recovery_codes "
                "WHERE user_id=? AND used_at IS NULL ORDER BY created_at",
                (user["id"],),
            ).fetchall()

    recovery_code_id = matching_recovery_code(payload.recovery_code, recovery_rows)
    if (
        user is None
        or recovery_code_id is None
        or (EMAIL_AUTH_CONFIG is not None and user["email"] is not None and user["email_verified_at"] is None)
    ):
        raise HTTPException(status_code=401, detail="The username or recovery code was not recognized.")

    password_salt, password_digest = password_hash(payload.new_password)
    with db() as connection:
        used_at = utc_now()
        consumed = connection.execute(
            "UPDATE account_recovery_codes SET used_at=? "
            "WHERE id=? AND user_id=? AND used_at IS NULL",
            (used_at, recovery_code_id, user["id"]),
        )
        if consumed.rowcount != 1:
            raise HTTPException(status_code=401, detail="The username or recovery code was not recognized.")
        updated = connection.execute(
            "UPDATE users SET password_salt=?,password_hash=? WHERE id=?",
            (password_salt, password_digest, user["id"]),
        )
        if updated.rowcount != 1:
            raise HTTPException(status_code=401, detail="The username or recovery code was not recognized.")
        connection.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        record_login_attempt(connection, address_hash, account_hash, attempt_key, True)
        raw, csrf = start_session(connection, user["id"])
        audit(connection, user["id"], "account.password_recovered", {"recovery_code_consumed": True})
    set_auth_cookies(response, request, raw, csrf)
    return {
        "authenticated": True,
        "password_recovered": True,
        "user": {"id": user["id"], "username": user["username"], "role": effective_role(user["username"], user["role"])},
    }


@app.post("/api/auth/recovery-codes")
def regenerate_recovery_codes(
    payload: RecoveryCodesInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
    _password_slot: None = Depends(require_password_capacity),
):
    recovery_codes, recovery_records = generate_recovery_codes()
    with db() as connection:
        credentials = connection.execute(
            "SELECT password_salt,password_hash FROM users WHERE id=?",
            (user["id"],),
        ).fetchone()
        if not credentials or not password_matches(
            payload.current_password,
            credentials["password_salt"],
            credentials["password_hash"],
        ):
            raise HTTPException(status_code=401, detail="Current password was not recognized.")
        connection.execute("DELETE FROM account_recovery_codes WHERE user_id=?", (user["id"],))
        store_recovery_codes(connection, user["id"], recovery_records)
        audit(connection, user["id"], "account.recovery_codes_rotated", {"code_count": len(recovery_codes)})
    return {"recovery_codes": recovery_codes, "count": len(recovery_codes)}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        connection.execute("DELETE FROM sessions WHERE session_hash=?", (user["session_hash"],))
        audit(connection, user["id"], "account.logout", {})
    clear_auth_cookies(response, request)
    return {"authenticated": False}


@app.post("/api/auth/password")
def change_password(payload: PasswordChangeInput, request: Request, response: Response, user: dict = Depends(require_user), _: None = Depends(require_csrf), _password_slot: None = Depends(require_password_capacity)):
    try:
        validate_new_password(payload.new_password, username=user["username"])
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    with db() as connection:
        row = connection.execute("SELECT password_salt,password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
        if not row or not password_matches(payload.current_password, row["password_salt"], row["password_hash"]):
            raise HTTPException(status_code=401, detail="Current password was not recognized.")
        salt, digest = password_hash(payload.new_password)
        connection.execute("UPDATE users SET password_salt=?,password_hash=? WHERE id=?", (salt, digest, user["id"]))
        connection.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        raw, csrf = start_session(connection, user["id"])
        audit(connection, user["id"], "account.password_change", {})
    set_auth_cookies(response, request, raw, csrf)
    return {"authenticated": True, "password_changed": True}


@app.get("/api/privacy/export")
def export_account_data(user: dict = Depends(require_user)):
    with db() as connection:
        creations_rows = connection.execute("SELECT * FROM creations WHERE author_id=? ORDER BY created_at", (user["id"],)).fetchall()
        entity_rows = connection.execute("SELECT id,beo_id,display_name,entity_kind,location,visibility,is_profile,created_at FROM entities WHERE owner_id=? ORDER BY created_at", (user["id"],)).fetchall()
        evidence_rows = connection.execute("SELECT id,creation_id,evidence_type,title,detail,source_uri,visibility,provenance_hash,created_at FROM creation_evidence WHERE user_id=? ORDER BY created_at", (user["id"],)).fetchall()
        media_rows = connection.execute("SELECT id,creation_id,original_name,media_type,mime_type,byte_size,sha256,created_at FROM creation_media WHERE uploaded_by=? ORDER BY created_at", (user["id"],)).fetchall()
        media_usage = connection.execute("SELECT used_bytes,file_count FROM media_storage_usage WHERE user_id=?", (user["id"],)).fetchone()
        event_rows = connection.execute("SELECT aggregate_type,aggregate_id,event_type,payload_json,event_hash,is_public,occurred_at FROM world_events WHERE actor_id=? ORDER BY occurred_at", (user["id"],)).fetchall()
        run_rows = connection.execute("SELECT formula,inputs_json,outputs_json,created_at,record_hash FROM formula_runs WHERE user_id=? ORDER BY created_at", (user["id"],)).fetchall()
        connection_rows = connection.execute("SELECT partner_id,created_at FROM connection_requests WHERE user_id=? ORDER BY created_at", (user["id"],)).fetchall()
        funding_rows = connection.execute("SELECT id,creation_id,amount_cents,currency,status,provider,provider_reference,provider_transaction_id,provider_fee_cents,settled_at,created_at FROM funding_intents WHERE supporter_id=? ORDER BY created_at", (user["id"],)).fetchall()
        research_claim_rows = connection.execute("SELECT id,title,domain,claim_statement,method,falsification_criteria,visibility,status,created_at,updated_at,published_at FROM research_claims WHERE author_id=? ORDER BY created_at", (user["id"],)).fetchall()
        research_evidence_rows = connection.execute("SELECT id,claim_id,evidence_type,reported_outcome,title,detail,source_uri,visibility,provenance_hash,created_at FROM research_evidence WHERE submitted_by=? ORDER BY created_at", (user["id"],)).fetchall()
        action_rows = connection.execute("SELECT * FROM beo_actions WHERE actor_id=? ORDER BY occurred_at", (user["id"],)).fetchall()
        investment_rows = connection.execute("SELECT * FROM beo_investments WHERE investor_id=? ORDER BY created_at", (user["id"],)).fetchall()
        ledger_rows = connection.execute("SELECT * FROM love_ledger WHERE beo_id IN (SELECT beo_id FROM entities WHERE owner_id=?) ORDER BY created_at", (user["id"],)).fetchall()
        moat_rows = connection.execute("SELECT * FROM moat_snapshots WHERE beo_id IN (SELECT beo_id FROM entities WHERE owner_id=?) ORDER BY created_at", (user["id"],)).fetchall()
        profile_rows = connection.execute("SELECT * FROM beo_profiles WHERE beo_id IN (SELECT beo_id FROM entities WHERE owner_id=?) ORDER BY beo_id", (user["id"],)).fetchall()
    return {"account": {"username": user["username"], "email": user.get("email"), "email_verified_at": user.get("email_verified_at"), "created_at": user["created_at"]}, "entities": [dict(row) for row in entity_rows], "creations": [serialize_creation(row) for row in creations_rows], "evidence": [dict(row) for row in evidence_rows], "research_claims": [dict(row) for row in research_claim_rows], "research_evidence": [dict(row) for row in research_evidence_rows], "media": [dict(row) for row in media_rows], "media_storage": {"used_bytes": int(media_usage["used_bytes"]), "file_count": int(media_usage["file_count"])} if media_usage else {"used_bytes": 0, "file_count": 0}, "world_events": [{**dict(row), "payload": json.loads(row["payload_json"])} for row in event_rows], "funding_intents": [dict(row) for row in funding_rows], "formula_runs": [{"formula": row["formula"], "inputs": json.loads(row["inputs_json"]), "result": json.loads(row["outputs_json"]), "created_at": row["created_at"], "record_hash": row["record_hash"]} for row in run_rows], "connection_requests": [dict(row) for row in connection_rows], "witness_actions": [dict(row) for row in action_rows], "investments": [dict(row) for row in investment_rows], "love_ledger": [dict(row) for row in ledger_rows], "moat_snapshots": [dict(row) for row in moat_rows], "beo_profiles": [dict(row) for row in profile_rows]}


@app.delete("/api/auth/account")
def delete_account(payload: AccountDeleteInput, request: Request, response: Response, user: dict = Depends(require_user), _: None = Depends(require_csrf), _media_lock: None = Depends(require_media_write_lock), _password_slot: None = Depends(require_password_capacity)):
    media_storage_keys = []
    with db() as connection:
        row = connection.execute("SELECT password_salt,password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
        if not row or not password_matches(payload.current_password, row["password_salt"], row["password_hash"]):
            raise HTTPException(status_code=401, detail="Current password was not recognized.")
        media_storage_keys = [
            item["storage_key"]
            for item in connection.execute(
                "SELECT storage_key FROM creation_media WHERE uploaded_by=?",
                (user["id"],),
            ).fetchall()
        ]
        audit(connection, user["id"], "account.delete", {})
        connection.execute("DELETE FROM world_events WHERE actor_id=?", (user["id"],))
        connection.execute("DELETE FROM world_events WHERE aggregate_id IN (SELECT id FROM creations WHERE author_id=?)", (user["id"],))
        connection.execute("DELETE FROM world_events WHERE aggregate_type='research_claim' AND aggregate_id IN (SELECT id FROM research_claims WHERE author_id=?)", (user["id"],))
        connection.execute("DELETE FROM connection_requests WHERE partner_id IN (SELECT id FROM entities WHERE owner_id=?)", (user["id"],))
        connection.execute("DELETE FROM notifications WHERE user_id=?", (user["id"],))
        connection.execute("DELETE FROM notifications WHERE actor_id=?", (user["id"],))
        connection.execute("DELETE FROM creation_evidence WHERE user_id=?", (user["id"],))
        connection.execute("DELETE FROM witness_relations WHERE user_id=?", (user["id"],))
        connection.execute("DELETE FROM funding_intents WHERE supporter_id=?", (user["id"],))
        connection.execute("DELETE FROM creations WHERE author_id=?", (user["id"],))
        connection.execute("DELETE FROM entities WHERE owner_id=?", (user["id"],))
        connection.execute("DELETE FROM witness_events WHERE user_id=?", (user["id"],))
        connection.execute("DELETE FROM connection_requests WHERE user_id=?", (user["id"],))
        connection.execute("DELETE FROM formula_runs WHERE user_id=?", (user["id"],))
        connection.execute("DELETE FROM users WHERE id=?", (user["id"],))
    for storage_key in media_storage_keys:
        try:
            media_storage.storage_path(MEDIA_DIR, storage_key).unlink(missing_ok=True)
        except (OSError, ValueError):
            # Startup reconciliation removes orphan files if the volume is temporarily unavailable.
            pass
    clear_auth_cookies(response, request)
    return {"deleted": True, "message": "Account data was removed from this local database. Minimal pseudonymous audit entries remain."}


@app.get("/api/protocol/catalog", response_model=FormulaCatalogResponse)
def protocol_catalog():
    result = protocol.formula_catalog()
    result["calculators"] = sorted(protocol.CALCULATORS)
    return result


@app.post("/api/protocol/calculate", response_model=FormulaCalculationResponse)
def calculate_protocol(payload: FormulaInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    calculator = protocol.CALCULATORS.get(payload.formula)
    if calculator is None:
        raise HTTPException(status_code=404, detail="Formula is not available in this prototype.")
    try:
        result = calculator(**payload.inputs)
        inputs_json = json.dumps(payload.inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        outputs_json = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except TypeError as exc:
        raise HTTPException(status_code=422, detail=f"Input fields do not match this formula: {exc}")
    except (ValueError, KeyError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail=f"Formula input could not be calculated: {exc}")
    run_id = uuid.uuid4().hex
    with db() as connection:
        record_hash = audit(connection, user["id"], "protocol.calculate", {"formula": payload.formula, "inputs": payload.inputs, "outputs": result})
        connection.execute("INSERT INTO formula_runs(id,user_id,formula,inputs_json,outputs_json,created_at,record_hash) VALUES(?,?,?,?,?,?,?)", (run_id, user["id"], payload.formula, inputs_json, outputs_json, utc_now(), record_hash))
    return {"id": run_id, "formula": payload.formula, "result": result, "record_hash": record_hash, "status": "research_candidate", "notice": "Calculated from user-supplied inputs only. This is not a verified oracle signal."}


@app.get("/api/protocol/history", response_model=list[FormulaHistoryItemResponse])
def protocol_history(user: dict = Depends(require_user)):
    with db() as connection:
        rows = connection.execute("SELECT id,formula,inputs_json,outputs_json,created_at,record_hash FROM formula_runs WHERE user_id=? ORDER BY created_at DESC LIMIT 100", (user["id"],)).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["inputs"] = json.loads(item.pop("inputs_json"))
        item["result"] = json.loads(item.pop("outputs_json"))
        items.append(item)
    return items


@app.get("/api/audit/verify")
def verify_audit_chain():
    with db() as connection:
        rows = connection.execute("SELECT id,event_type,payload_hash,previous_hash,entry_hash,created_at FROM audit_log ORDER BY id").fetchall()
    previous = "0" * 64
    scope = f"{DATABASE_KIND} audit hash chain; a database administrator can still rewrite it"
    for row in rows:
        if row["previous_hash"] != previous:
            return {"valid": False, "checked_entries": row["id"] - 1, "failed_at": row["id"], "integrity_scope": scope}
        expected = hashlib.sha3_256(f"{previous}|{row['event_type']}|{row['payload_hash']}|{row['created_at']}".encode("utf-8")).hexdigest()
        if row["entry_hash"] != expected:
            return {"valid": False, "checked_entries": row["id"] - 1, "failed_at": row["id"], "integrity_scope": scope}
        previous = row["entry_hash"]
    return {"valid": True, "checked_entries": len(rows), "head": previous, "integrity_scope": scope}


@app.get("/api/dashboard")
def dashboard(request: Request):
    user = request_user(request)
    with db() as connection:
        stats = connection.execute(
            "SELECT COUNT(*) AS records, COALESCE(SUM(witnesses),0) AS witnesses, "
            "SUM(CASE WHEN is_sample=1 THEN 1 ELSE 0 END) AS sample_records FROM creations WHERE visibility='public'"
        ).fetchone()
        world_events = connection.execute("SELECT COUNT(*) AS n FROM world_events WHERE is_public=TRUE").fetchone()["n"]
        settled = connection.execute("SELECT COALESCE(SUM(gross_cents),0) AS gross,COALESCE(SUM(commons_cents),0) AS commons FROM commons_ledger").fetchone()
        allocations = connection.execute("SELECT COALESCE(SUM(creator_funding_cents),0) AS creator_funding,COALESCE(SUM(infrastructure_cents),0) AS infrastructure,COALESCE(SUM(negative_space_cents),0) AS negative_space,COALESCE(SUM(falsifiability_cents),0) AS falsifiability FROM commons_ledger").fetchone()
        profile = None
        if user:
            profile_row = connection.execute("SELECT id,beo_id,display_name,entity_kind,location,visibility FROM entities WHERE owner_id=? AND is_profile=1", (user["id"],)).fetchone()
            own = connection.execute("SELECT COUNT(*) AS n FROM creations WHERE author_id=?", (user["id"],)).fetchone()["n"]
            witnessed = connection.execute("SELECT COUNT(*) AS n FROM witness_relations WHERE user_id=?", (user["id"],)).fetchone()["n"]
            received = connection.execute("SELECT COUNT(*) AS n FROM witness_relations w JOIN creations c ON c.id=w.creation_id WHERE c.author_id=?", (user["id"],)).fetchone()["n"]
            evidence = connection.execute("SELECT COUNT(*) AS n FROM creation_evidence WHERE user_id=?", (user["id"],)).fetchone()["n"]
            profile = {**dict(profile_row), "username": user["username"], "creations": int(own), "witnesses_given": int(witnessed), "witnesses_received": int(received), "evidence_records": int(evidence), "scores": None} if profile_row else {"username": user["username"], "creations": int(own), "witnesses_given": int(witnessed), "witnesses_received": int(received), "evidence_records": int(evidence), "scores": None}
    return {
        "profile": profile,
        "commons": {"creator_funding_pct": 40, "infrastructure_pct": 30, "negative_space_pct": 20, "falsifiability_pct": 10, "settled_gross_cents": int(settled["gross"]), "settled_commons_cents": int(settled["commons"]), "creator_funding_cents": int(allocations["creator_funding"]), "infrastructure_cents": int(allocations["infrastructure"]), "negative_space_cents": int(allocations["negative_space"]), "falsifiability_cents": int(allocations["falsifiability"]), "payment_provider": payment_runtime_status(), "payment_currency": _settlement_display_currency()},
        "network": {"records": int(stats["records"] or 0), "witnesses": int(stats["witnesses"] or 0), "settled_support_cents": int(settled["gross"]), "world_events": int(world_events), "sample_records": int(stats["sample_records"] or 0)},
        "notice": "Witness counts describe explicit in-app actions. Locally computed BEO scores are research records, not identity verification or a measure of worth; Love Protocol allocations use local accounting units only and do not move money. Demo records are fictional.",
    }


@app.get("/api/creations")
def creations(request: Request, domain: str | None = None, q: str | None = Query(default=None, max_length=80)):
    user = request_user(request)
    visibility_clause = "(visibility='public'"
    params: list[str] = []
    if user:
        visibility_clause += " OR author_id=?"
        params.append(user["id"])
    sql = f"SELECT * FROM creations WHERE {visibility_clause})"
    if domain and domain.lower() != "all":
        sql += " AND lower(domain)=lower(?)"
        params.append(domain)
    if q:
        sql += " AND (lower(title) LIKE ? OR lower(summary) LIKE ? OR lower(creator) LIKE ? OR lower(location) LIKE ?)"
        term = f"%{q.lower()}%"
        params.extend([term, term, term, term])
    sql += " ORDER BY created_at DESC"
    with db() as connection:
        rows = connection.execute(sql, params).fetchall()
        payout_ready_ids = {
            row["user_id"]
            for row in connection.execute(
                "SELECT user_id FROM payment_accounts WHERE status='ready'"
            ).fetchall()
        }
        creation_ids = [row["id"] for row in rows]
        media_by_creation: dict[str, list[dict[str, Any]]] = {}
        comment_counts: dict[str, int] = {}
        if creation_ids:
            placeholders = ",".join("?" * len(creation_ids))
            media_rows = connection.execute(
                "SELECT id,creation_id,original_name,media_type,mime_type,byte_size,sha256,created_at "
                f"FROM creation_media WHERE creation_id IN ({placeholders}) ORDER BY created_at ASC,id ASC",
                creation_ids,
            ).fetchall()
            for media_row in media_rows:
                media_by_creation.setdefault(media_row["creation_id"], []).append(serialize_media(media_row))
            comment_rows = connection.execute(
                "SELECT creation_id,COUNT(*) AS n FROM creation_comments "
                f"WHERE creation_id IN ({placeholders}) GROUP BY creation_id",
                creation_ids,
            ).fetchall()
            comment_counts = {row["creation_id"]: int(row["n"]) for row in comment_rows}
    return [
        {
            **serialize_creation(row),
            "is_owner": bool(user and row["author_id"] == user["id"]),
            "payout_ready": row["author_id"] in payout_ready_ids,
            "comment_count": comment_counts.get(row["id"], 0),
            "media_count": len(media_by_creation.get(row["id"], [])),
            "preview_media": media_by_creation.get(row["id"], [])[:3],
        }
        for row in rows
    ]


@app.post("/api/creations", status_code=201)
def create_creation(payload: CreationInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    creation_id = f"work-{uuid.uuid4().hex}"
    entity_id = f"entity-{uuid.uuid4().hex}"
    created_at = utc_now()
    values = {
        "id": creation_id, "entity_id": entity_id, "beo_id": make_beo_id(f"{payload.entity_kind.strip()} {payload.creator.strip()}"), "title": payload.title.strip(), "creator": payload.creator.strip(),
        "location": payload.location.strip(), "domain": payload.domain.strip(),
        "entity_kind": payload.entity_kind.strip(), "summary": payload.summary.strip(),
        "tags_json": json.dumps([tag.strip()[:28] for tag in payload.tags if tag.strip()][:8]),
        "created_at": created_at,
    }
    with db() as connection:
        connection.execute(
            "INSERT INTO entities(id,beo_id,display_name,entity_kind,location,visibility,owner_id,created_at) VALUES(:id,:beo_id,:display_name,:entity_kind,:location,:visibility,:owner_id,:created_at)",
            {"id": entity_id, "beo_id": values["beo_id"], "display_name": values["creator"], "entity_kind": values["entity_kind"], "location": values["location"], "visibility": "public" if payload.public else "private", "owner_id": user["id"], "created_at": created_at},
        )
        connection.execute(
            """INSERT INTO creations (id,beo_id,entity_id,title,creator,location,domain,entity_kind,summary,archetype,depth,coherence,evidence_count,witnesses,witnessed_cents,accent,glyph,created_at,tags_json,is_sample,author_id,visibility,consent_at)
            VALUES (:id,:beo_id,:entity_id,:title,:creator,:location,:domain,:entity_kind,:summary,'Awaiting evidence',NULL,NULL,0,0,0,'mint','✳',:created_at,:tags_json,0,:author_id,:visibility,:consent_at)""",
            {**values, "author_id": user["id"], "visibility": "public" if payload.public else "private", "consent_at": created_at if payload.public else None},
        )
        visibility = "public" if payload.public else "private"
        event_hash = record_world_event(connection, aggregate_type="creation", aggregate_id=creation_id, actor_id=user["id"], event_type="creation.published" if payload.public else "creation.saved_privately", creation_id=creation_id, entity_id=entity_id, payload={"creation_id": creation_id, "entity_id": entity_id, "title": values["title"], "domain": values["domain"], "entity_kind": values["entity_kind"], "tags": json.loads(values["tags_json"]), "visibility": visibility, "consent_at": created_at if payload.public else None}, is_public=payload.public)
        audit(connection, user["id"], "creation.publish" if payload.public else "creation.save_private", {"creation_id": creation_id, "beo_id": values["beo_id"], "public": payload.public})
        action_economy.rotate_genesis_snapshot(connection, values["beo_id"], created_at)
        row = connection.execute("SELECT * FROM creations WHERE id=?", (creation_id,)).fetchone()
    return {**serialize_creation(row), "event_hash": event_hash, "record_status": "public_by_explicit_consent" if payload.public else "private_by_creator_choice", "is_owner": True}


@app.get("/api/creations/{creation_id}/evidence")
def list_creation_evidence(creation_id: str, request: Request):
    user = request_user(request)
    with db() as connection:
        creation = connection.execute("SELECT author_id,visibility FROM creations WHERE id=?", (creation_id,)).fetchone()
        if creation is None or (creation["visibility"] != "public" and (user is None or user["id"] != creation["author_id"])):
            raise HTTPException(status_code=404, detail="Creation not found.")
        visibility_sql = "" if user and user["id"] == creation["author_id"] else " AND visibility='public'"
        rows = connection.execute(f"SELECT id,evidence_type,title,detail,source_uri,visibility,provenance_hash,created_at FROM creation_evidence WHERE creation_id=?{visibility_sql} ORDER BY created_at DESC LIMIT 100", (creation_id,)).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/creations/{creation_id}/evidence", status_code=201)
def create_creation_evidence(creation_id: str, payload: EvidenceInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    if payload.source_uri:
        parsed = urlsplit(payload.source_uri)
        if parsed.scheme not in {"https", "http"} or not parsed.netloc:
            raise HTTPException(status_code=422, detail="Evidence links must use an http or https URL.")
    with db() as connection:
        creation = connection.execute("SELECT id,entity_id,author_id,visibility FROM creations WHERE id=?", (creation_id,)).fetchone()
        if creation is None or creation["author_id"] != user["id"]:
            raise HTTPException(status_code=404, detail="Only the creator can add evidence to this record.")
        evidence_id = f"evidence-{uuid.uuid4().hex}"
        created_at = utc_now()
        record = {"id": evidence_id, "creation_id": creation_id, "type": payload.evidence_type, "title": payload.title.strip(), "detail": payload.detail.strip(), "source_uri": payload.source_uri, "visibility": payload.visibility, "submitted_by": user["id"], "created_at": created_at}
        provenance = protocol.complementary_strands(json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False))["sense"]
        connection.execute("INSERT INTO creation_evidence(id,creation_id,user_id,evidence_type,title,detail,source_uri,visibility,provenance_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)", (evidence_id, creation_id, user["id"], payload.evidence_type, record["title"], record["detail"], payload.source_uri, payload.visibility, provenance, created_at))
        connection.execute("UPDATE creations SET evidence_count=evidence_count+1 WHERE id=?", (creation_id,))
        event_hash = record_world_event(connection, aggregate_type="creation", aggregate_id=creation_id, actor_id=user["id"], event_type="evidence.added", creation_id=creation_id, entity_id=creation["entity_id"], payload={"evidence_id": evidence_id, "evidence_type": payload.evidence_type, "visibility": payload.visibility, "provenance_hash": provenance}, is_public=creation["visibility"] == "public" and payload.visibility == "public")
        audit(connection, user["id"], "creation.evidence_added", {"creation_id": creation_id, "evidence_id": evidence_id, "visibility": payload.visibility})
        try:
            creation_beo = connection.execute("SELECT beo_id FROM creations WHERE id=?", (creation_id,)).fetchone()
            if creation_beo is not None:
                akashic_store.append_entry(
                    connection,
                    beo_id=creation_beo["beo_id"],
                    kind="evidence.recorded",
                    payload={"evidence_id": evidence_id, "creation_id": creation_id, "evidence_type": payload.evidence_type},
                    information_gain=0.1,
                    entropy_cost=0.04,
                    actor_id=user["id"],
                    is_public=creation["visibility"] == "public" and payload.visibility == "public",
                    occurred_at=created_at,
                )
        except (ValueError, TypeError):
            pass
    return {"id": evidence_id, "provenance_hash": provenance, "event_hash": event_hash, "visibility": payload.visibility}


@app.get("/api/creations/{creation_id}/integrity", response_model=CreationIntegrityResponse)
def creation_integrity(creation_id: str, request: Request):
    """Recompute stored record and evidence digests within the viewer's scope."""
    user = request_user(request)
    with db() as connection:
        creation = connection.execute(
            "SELECT id,author_id,visibility,is_sample FROM creations WHERE id=?",
            (creation_id,),
        ).fetchone()
        if creation is None or (
            creation["visibility"] != "public"
            and (user is None or user["id"] != creation["author_id"])
        ):
            raise HTTPException(status_code=404, detail="Creation not found.")
        is_owner = bool(user and user["id"] == creation["author_id"])
        if creation["is_sample"]:
            return {
                "creation_id": creation_id,
                "scope": "illustrative_example",
                "status": "illustrative_example",
                "events": [],
                "evidence": [],
                "notice": "Illustrative examples are not member-submitted records and have no contributor integrity history.",
            }

        public_event_filter = "" if is_owner else " AND is_public=TRUE"
        event_rows = connection.execute(
            "SELECT event_type,occurred_at,event_hash,protocol_version,payload_json "
            "FROM world_events WHERE aggregate_type='creation' AND aggregate_id=?"
            + public_event_filter
            + " ORDER BY occurred_at ASC LIMIT 501",
            (creation_id,),
        ).fetchall()
        public_evidence_filter = "" if is_owner else " AND visibility='public'"
        evidence_rows = connection.execute(
            "SELECT id,creation_id,evidence_type,title,detail,source_uri,visibility,user_id,provenance_hash,created_at "
            "FROM creation_evidence WHERE creation_id=?"
            + public_evidence_filter
            + " ORDER BY created_at ASC LIMIT 501",
            (creation_id,),
        ).fetchall()

    truncated = len(event_rows) > 500 or len(evidence_rows) > 500
    event_rows = event_rows[:500]
    evidence_rows = evidence_rows[:500]
    events = []
    for row in event_rows:
        try:
            recomputed = protocol.complementary_strands(row["payload_json"])["sense"]
            matches = secrets.compare_digest(recomputed, row["event_hash"])
        except (KeyError, TypeError, ValueError, OverflowError):
            matches = False
        events.append({
            "event_type": row["event_type"],
            "occurred_at": row["occurred_at"],
            "digest": row["event_hash"],
            "protocol_version": row["protocol_version"],
            "matches": matches,
        })

    evidence = []
    for row in evidence_rows:
        record = {
            "id": row["id"],
            "creation_id": row["creation_id"],
            "type": row["evidence_type"],
            "title": row["title"],
            "detail": row["detail"],
            "source_uri": row["source_uri"],
            "visibility": row["visibility"],
            "submitted_by": row["user_id"],
            "created_at": row["created_at"],
        }
        try:
            encoded = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
            recomputed = protocol.complementary_strands(encoded)["sense"]
            matches = secrets.compare_digest(recomputed, row["provenance_hash"])
        except (TypeError, ValueError, OverflowError):
            matches = False
        evidence.append({
            "title": row["title"],
            "visibility": row["visibility"],
            "created_at": row["created_at"],
            "digest": row["provenance_hash"],
            "matches": matches,
        })

    checks = [item["matches"] for item in events] + [item["matches"] for item in evidence]
    if any(not check for check in checks):
        status = "mismatch"
    elif truncated:
        status = "partial"
    elif not checks:
        status = "no_history"
    else:
        status = "consistent"
    return {
        "creation_id": creation_id,
        "scope": "owner" if is_owner else "public",
        "status": status,
        "events": events,
        "evidence": evidence,
        "truncated": truncated,
        "notice": "Matching digests show consistency with the stored content. They do not establish authorship, truth, or protection from a database administrator.",
    }


def clean_research_text(value: str, field_name: str, minimum: int) -> str:
    cleaned = value.strip()
    if len(cleaned) < minimum:
        raise HTTPException(status_code=422, detail=f"{field_name} must contain at least {minimum} non-space characters.")
    return cleaned


def validate_research_source_uri(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    cleaned = value.strip()
    try:
        parsed = urlsplit(cleaned)
        host = parsed.hostname
        _ = parsed.port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Evidence source link is invalid.") from exc
    if parsed.scheme.lower() not in {"http", "https"} or not host or parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail="Evidence sources must be http or https links without embedded credentials.")
    return cleaned


def serialize_research_claim(connection, row, user: dict | None) -> dict:
    owner = bool(user and row["author_id"] == user["id"])
    if user:
        count = connection.execute(
            "SELECT COUNT(*) AS n FROM research_evidence WHERE claim_id=? AND (visibility='public' OR submitted_by=?)",
            (row["id"], user["id"]),
        ).fetchone()["n"]
    else:
        count = connection.execute(
            "SELECT COUNT(*) AS n FROM research_evidence WHERE claim_id=? AND visibility='public'",
            (row["id"],),
        ).fetchone()["n"]
    return {
        "id": row["id"],
        "title": row["title"],
        "domain": row["domain"],
        "claim_statement": row["claim_statement"],
        "method": row["method"],
        "falsification_criteria": row["falsification_criteria"],
        "author_name": row["author_name"],
        "visibility": row["visibility"],
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "published_at": row["published_at"],
        "evidence_count": int(count),
        "is_owner": owner,
    }


def serialize_research_evidence(row, user: dict | None) -> dict:
    return {
        "id": row["id"],
        "evidence_type": row["evidence_type"],
        "reported_outcome": row["reported_outcome"],
        "title": row["title"],
        "detail": row["detail"],
        "source_uri": row["source_uri"],
        "visibility": row["visibility"],
        "provenance_hash": row["provenance_hash"],
        "created_at": row["created_at"],
        "can_withdraw": bool(user and row["submitted_by"] == user["id"]),
    }


@app.get("/api/research/claims")
def list_research_claims(
    request: Request,
    q: str | None = Query(default=None, max_length=100),
    domain: str | None = Query(default=None, max_length=80),
    status: Literal["open", "paused", "archived"] | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
):
    user = request_user(request)
    visibility_clause = "c.visibility='public'"
    params: list[object] = []
    if user:
        visibility_clause += " OR c.author_id=?"
        params.append(user["id"])
    sql = "SELECT c.*,u.username AS author_name FROM research_claims c JOIN users u ON u.id=c.author_id WHERE (" + visibility_clause + ")"
    if q:
        sql += " AND (lower(c.title) LIKE ? OR lower(c.claim_statement) LIKE ? OR lower(c.domain) LIKE ?)"
        term = f"%{q.strip().lower()}%"
        params.extend([term, term, term])
    if domain:
        sql += " AND lower(c.domain)=lower(?)"
        params.append(domain.strip())
    if status:
        sql += " AND c.status=?"
        params.append(status)
    sql += " ORDER BY COALESCE(c.published_at,c.created_at) DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with db() as connection:
        rows = connection.execute(sql, params).fetchall()
        return [serialize_research_claim(connection, row, user) for row in rows]


@app.post("/api/research/claims", status_code=201)
def create_research_claim(payload: ResearchClaimInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    claim_id = f"claim-{uuid.uuid4().hex}"
    created_at = utc_now()
    values = {
        "title": clean_research_text(payload.title, "Title", 4),
        "domain": clean_research_text(payload.domain, "Domain", 2),
        "claim_statement": clean_research_text(payload.claim_statement, "Claim statement", 20),
        "method": clean_research_text(payload.method, "Method", 20),
        "falsification_criteria": clean_research_text(payload.falsification_criteria, "Falsification criteria", 20),
    }
    with db() as connection:
        connection.execute(
            "INSERT INTO research_claims(id,author_id,title,domain,claim_statement,method,falsification_criteria,visibility,status,created_at,updated_at,published_at) VALUES(?,?,?,?,?,?,?,'private','open',?,?,NULL)",
            (claim_id, user["id"], values["title"], values["domain"], values["claim_statement"], values["method"], values["falsification_criteria"], created_at, created_at),
        )
        record_world_event(connection, aggregate_type="research_claim", aggregate_id=claim_id, actor_id=user["id"], event_type="research.claim.drafted", payload={"claim_id": claim_id, "visibility": "private"})
        audit(connection, user["id"], "research.claim_drafted", {"claim_id": claim_id})
        row = connection.execute("SELECT c.*,u.username AS author_name FROM research_claims c JOIN users u ON u.id=c.author_id WHERE c.id=?", (claim_id,)).fetchone()
        return serialize_research_claim(connection, row, user)


@app.get("/api/research/claims/{claim_id}")
def get_research_claim(claim_id: str, request: Request):
    user = request_user(request)
    with db() as connection:
        row = connection.execute(
            "SELECT c.*,u.username AS author_name FROM research_claims c JOIN users u ON u.id=c.author_id WHERE c.id=? AND (c.visibility='public' OR c.author_id=?)",
            (claim_id, user["id"] if user else None),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research claim not found.")
        claim = serialize_research_claim(connection, row, user)
        evidence_sql = "SELECT * FROM research_evidence WHERE claim_id=? AND visibility='public'"
        evidence_params: list[object] = [claim_id]
        if user:
            evidence_sql += " OR (claim_id=? AND submitted_by=?)"
            evidence_params.extend([claim_id, user["id"]])
        evidence_sql += " ORDER BY created_at DESC LIMIT 100"
        evidence_rows = connection.execute(evidence_sql, evidence_params).fetchall()
        return {"claim": claim, "evidence": [serialize_research_evidence(item, user) for item in evidence_rows]}


@app.put("/api/research/claims/{claim_id}")
def update_research_draft(claim_id: str, payload: ResearchClaimInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    values = {
        "title": clean_research_text(payload.title, "Title", 4),
        "domain": clean_research_text(payload.domain, "Domain", 2),
        "claim_statement": clean_research_text(payload.claim_statement, "Claim statement", 20),
        "method": clean_research_text(payload.method, "Method", 20),
        "falsification_criteria": clean_research_text(payload.falsification_criteria, "Falsification criteria", 20),
    }
    with db() as connection:
        row = connection.execute("SELECT visibility FROM research_claims WHERE id=? AND author_id=?", (claim_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research claim not found.")
        if row["visibility"] != "private":
            raise HTTPException(status_code=409, detail="Unpublish this claim before editing its draft.")
        updated_at = utc_now()
        connection.execute("UPDATE research_claims SET title=?,domain=?,claim_statement=?,method=?,falsification_criteria=?,updated_at=? WHERE id=?", (values["title"], values["domain"], values["claim_statement"], values["method"], values["falsification_criteria"], updated_at, claim_id))
        record_world_event(connection, aggregate_type="research_claim", aggregate_id=claim_id, actor_id=user["id"], event_type="research.claim.updated", payload={"claim_id": claim_id, "visibility": "private"})
        audit(connection, user["id"], "research.claim_updated", {"claim_id": claim_id})
        updated = connection.execute("SELECT c.*,u.username AS author_name FROM research_claims c JOIN users u ON u.id=c.author_id WHERE c.id=?", (claim_id,)).fetchone()
        return serialize_research_claim(connection, updated, user)


@app.post("/api/research/claims/{claim_id}/publish")
def publish_research_claim(claim_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        row = connection.execute("SELECT * FROM research_claims WHERE id=? AND author_id=?", (claim_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research claim not found.")
        if row["visibility"] != "public":
            published_at = utc_now()
            connection.execute("UPDATE research_claims SET visibility='public',updated_at=?,published_at=? WHERE id=?", (published_at, published_at, claim_id))
            record_world_event(connection, aggregate_type="research_claim", aggregate_id=claim_id, actor_id=user["id"], event_type="research.claim.published", payload={"claim_id": claim_id, "title": row["title"], "domain": row["domain"], "visibility": "public"}, is_public=True)
            audit(connection, user["id"], "research.claim_published", {"claim_id": claim_id})
        public_row = connection.execute("SELECT c.*,u.username AS author_name FROM research_claims c JOIN users u ON u.id=c.author_id WHERE c.id=?", (claim_id,)).fetchone()
        return serialize_research_claim(connection, public_row, user)


@app.post("/api/research/claims/{claim_id}/unpublish")
def unpublish_research_claim(claim_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        row = connection.execute("SELECT visibility FROM research_claims WHERE id=? AND author_id=?", (claim_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research claim not found.")
        if row["visibility"] == "public":
            updated_at = utc_now()
            connection.execute("UPDATE research_claims SET visibility='private',updated_at=?,published_at=NULL WHERE id=?", (updated_at, claim_id))
            record_world_event(connection, aggregate_type="research_claim", aggregate_id=claim_id, actor_id=user["id"], event_type="research.claim.unpublished", payload={"claim_id": claim_id, "visibility": "private"})
            audit(connection, user["id"], "research.claim_unpublished", {"claim_id": claim_id})
        private_row = connection.execute("SELECT c.*,u.username AS author_name FROM research_claims c JOIN users u ON u.id=c.author_id WHERE c.id=?", (claim_id,)).fetchone()
        return serialize_research_claim(connection, private_row, user)


@app.put("/api/research/claims/{claim_id}/status")
def update_research_claim_status(claim_id: str, payload: ResearchClaimStatusInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        row = connection.execute("SELECT visibility,status FROM research_claims WHERE id=? AND author_id=?", (claim_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research claim not found.")
        if row["status"] != payload.status:
            updated_at = utc_now()
            connection.execute("UPDATE research_claims SET status=?,updated_at=? WHERE id=?", (payload.status, updated_at, claim_id))
            record_world_event(connection, aggregate_type="research_claim", aggregate_id=claim_id, actor_id=user["id"], event_type="research.claim.status_changed", payload={"claim_id": claim_id, "status": payload.status}, is_public=row["visibility"] == "public")
            audit(connection, user["id"], "research.claim_status_changed", {"claim_id": claim_id, "status": payload.status})
        updated = connection.execute("SELECT c.*,u.username AS author_name FROM research_claims c JOIN users u ON u.id=c.author_id WHERE c.id=?", (claim_id,)).fetchone()
        return serialize_research_claim(connection, updated, user)


@app.delete("/api/research/claims/{claim_id}")
def delete_research_claim(claim_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        row = connection.execute("SELECT visibility FROM research_claims WHERE id=? AND author_id=?", (claim_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research claim not found.")
        if row["visibility"] == "public":
            raise HTTPException(status_code=409, detail="Unpublish the claim before deleting it.")
        others = connection.execute("SELECT COUNT(*) AS n FROM research_evidence WHERE claim_id=? AND submitted_by<>?", (claim_id, user["id"])).fetchone()["n"]
        if int(others):
            raise HTTPException(status_code=409, detail="This claim has reports from other contributors. Archive it instead; contributors can withdraw their own reports.")
        audit(connection, user["id"], "research.claim_deleted", {"claim_id": claim_id})
        connection.execute("DELETE FROM world_events WHERE aggregate_type='research_claim' AND aggregate_id=?", (claim_id,))
        connection.execute("DELETE FROM research_claims WHERE id=?", (claim_id,))
    return {"deleted": True, "id": claim_id}


@app.post("/api/research/claims/{claim_id}/evidence", status_code=201)
def create_research_evidence(claim_id: str, payload: ResearchEvidenceInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    source_uri = validate_research_source_uri(payload.source_uri)
    title = clean_research_text(payload.title, "Title", 4)
    detail = clean_research_text(payload.detail, "Evidence detail", 12)
    with db() as connection:
        claim = connection.execute("SELECT id,visibility,status FROM research_claims WHERE id=? AND (visibility='public' OR author_id=?)", (claim_id, user["id"])).fetchone()
        if claim is None:
            raise HTTPException(status_code=404, detail="Research claim not found.")
        if claim["status"] != "open":
            raise HTTPException(status_code=409, detail="This claim is paused or archived and is not accepting new reports.")
        if payload.visibility == "public" and claim["visibility"] != "public":
            raise HTTPException(status_code=409, detail="Evidence on a private claim must stay private.")
        evidence_id = f"research-evidence-{uuid.uuid4().hex}"
        created_at = utc_now()
        evidence_record = {
            "id": evidence_id,
            "claim_id": claim_id,
            "evidence_type": payload.evidence_type,
            "reported_outcome": payload.reported_outcome,
            "title": title,
            "detail": detail,
            "source_uri": source_uri,
            "submitted_by": user["id"],
            "created_at": created_at,
        }
        evidence_json = json.dumps(evidence_record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        provenance = protocol.complementary_strands(evidence_json)["sense"]
        connection.execute(
            "INSERT INTO research_evidence(id,claim_id,submitted_by,evidence_type,reported_outcome,title,detail,source_uri,visibility,provenance_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (evidence_id, claim_id, user["id"], payload.evidence_type, payload.reported_outcome, title, detail, source_uri, payload.visibility, provenance, created_at),
        )
        record_world_event(connection, aggregate_type="research_claim", aggregate_id=claim_id, actor_id=user["id"], event_type="research.evidence.submitted", payload={"claim_id": claim_id, "evidence_id": evidence_id, "evidence_type": payload.evidence_type, "reported_outcome": payload.reported_outcome, "visibility": payload.visibility, "provenance_hash": provenance}, is_public=claim["visibility"] == "public" and payload.visibility == "public")
        audit(connection, user["id"], "research.evidence_submitted", {"claim_id": claim_id, "evidence_id": evidence_id, "visibility": payload.visibility})
        row = connection.execute("SELECT * FROM research_evidence WHERE id=?", (evidence_id,)).fetchone()
        return serialize_research_evidence(row, user)


@app.post("/api/research/evidence/{evidence_id}/publish")
def publish_research_evidence(evidence_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        row = connection.execute("SELECT e.*,c.visibility AS claim_visibility FROM research_evidence e JOIN research_claims c ON c.id=e.claim_id WHERE e.id=? AND e.submitted_by=?", (evidence_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research evidence not found.")
        if row["claim_visibility"] != "public":
            raise HTTPException(status_code=409, detail="Publish the claim before publishing evidence about it.")
        if row["visibility"] != "public":
            connection.execute("UPDATE research_evidence SET visibility='public' WHERE id=?", (evidence_id,))
            record_world_event(connection, aggregate_type="research_claim", aggregate_id=row["claim_id"], actor_id=user["id"], event_type="research.evidence.published", payload={"claim_id": row["claim_id"], "evidence_id": evidence_id, "reported_outcome": row["reported_outcome"], "provenance_hash": row["provenance_hash"]}, is_public=True)
            audit(connection, user["id"], "research.evidence_published", {"claim_id": row["claim_id"], "evidence_id": evidence_id})
            row = connection.execute("SELECT * FROM research_evidence WHERE id=?", (evidence_id,)).fetchone()
        return serialize_research_evidence(row, user)


@app.post("/api/research/evidence/{evidence_id}/unpublish")
def unpublish_research_evidence(evidence_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        row = connection.execute("SELECT * FROM research_evidence WHERE id=? AND submitted_by=?", (evidence_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research evidence not found.")
        if row["visibility"] == "public":
            connection.execute("UPDATE research_evidence SET visibility='private' WHERE id=?", (evidence_id,))
            record_world_event(connection, aggregate_type="research_claim", aggregate_id=row["claim_id"], actor_id=user["id"], event_type="research.evidence.unpublished", payload={"claim_id": row["claim_id"], "evidence_id": evidence_id}, is_public=False)
            audit(connection, user["id"], "research.evidence_unpublished", {"claim_id": row["claim_id"], "evidence_id": evidence_id})
            row = connection.execute("SELECT * FROM research_evidence WHERE id=?", (evidence_id,)).fetchone()
        return serialize_research_evidence(row, user)


@app.delete("/api/research/evidence/{evidence_id}")
def delete_research_evidence(evidence_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        row = connection.execute("SELECT claim_id FROM research_evidence WHERE id=? AND submitted_by=?", (evidence_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research evidence not found.")
        audit(connection, user["id"], "research.evidence_withdrawn", {"claim_id": row["claim_id"], "evidence_id": evidence_id})
        connection.execute("DELETE FROM research_evidence WHERE id=?", (evidence_id,))
    return {"deleted": True, "id": evidence_id}


def reconcile_media_storage() -> None:
    """Remove interrupted uploads and orphan files after DB startup succeeds."""
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    with db() as connection:
        known = {
            row["storage_key"]
            for row in connection.execute("SELECT storage_key FROM creation_media").fetchall()
        }
        # Upload reservations are in-memory request work. None survive process
        # startup, so release any counters left behind by a crash or power loss.
        connection.execute(
            "UPDATE media_storage_usage SET reserved_bytes=0,reserved_files=0"
        )
    for path in MEDIA_DIR.glob(".upload-*.part"):
        if path.is_file() and not path.is_symlink():
            path.unlink(missing_ok=True)
    for path in MEDIA_DIR.glob("media-*.*"):
        if path.is_symlink() or not path.is_file():
            continue
        if path.name not in known:
            path.unlink(missing_ok=True)


def reserve_media_quota(user_id: str, byte_size: int) -> None:
    with db() as connection:
        connection.execute(
            "INSERT INTO media_storage_usage(user_id) VALUES(?) ON CONFLICT(user_id) DO NOTHING",
            (user_id,),
        )
        reserved = connection.execute(
            "UPDATE media_storage_usage SET reserved_bytes=reserved_bytes+?,reserved_files=reserved_files+1 "
            "WHERE user_id=? AND used_bytes+reserved_bytes+?<=? AND file_count+reserved_files<?",
            (byte_size, user_id, byte_size, MAX_MEDIA_BYTES_PER_USER, MAX_MEDIA_FILES_PER_USER),
        )
        if reserved.rowcount != 1:
            raise HTTPException(
                status_code=413,
                detail="This account has reached its local media storage allowance.",
            )


def release_media_reservation(user_id: str, byte_size: int) -> None:
    with db() as connection:
        connection.execute(
            "UPDATE media_storage_usage SET reserved_bytes=reserved_bytes-?,reserved_files=reserved_files-1 "
            "WHERE user_id=? AND reserved_bytes>=? AND reserved_files>=1",
            (byte_size, user_id, byte_size),
        )


def serialize_media(row) -> dict:
    return {
        "id": row["id"],
        "name": row["original_name"],
        "media_type": row["media_type"],
        "mime_type": row["mime_type"],
        "byte_size": int(row["byte_size"]),
        "sha256": row["sha256"],
        "created_at": row["created_at"],
        "url": f"/api/media/{row['id']}",
    }


@app.get("/api/creations/{creation_id}/media")
def list_creation_media(creation_id: str, request: Request):
    user = request_user(request)
    with db() as connection:
        creation = connection.execute(
            "SELECT c.author_id,c.visibility,e.visibility AS entity_visibility "
            "FROM creations c JOIN entities e ON e.id=c.entity_id WHERE c.id=?",
            (creation_id,),
        ).fetchone()
        if creation is None:
            raise HTTPException(status_code=404, detail="Creation not found.")
        is_public = creation["visibility"] == "public" and creation["entity_visibility"] == "public"
        if not is_public and (user is None or user["id"] != creation["author_id"]):
            raise HTTPException(status_code=404, detail="Creation not found.")
        rows = connection.execute(
            "SELECT id,original_name,media_type,mime_type,byte_size,sha256,created_at "
            "FROM creation_media WHERE creation_id=? ORDER BY created_at,id LIMIT 100",
            (creation_id,),
        ).fetchall()
    return [serialize_media(row) for row in rows]


@app.post("/api/creations/{creation_id}/media", status_code=201)
def upload_creation_media(
    creation_id: str,
    file: UploadFile = File(...),
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
    _media_lock: None = Depends(require_media_write_lock),
):
    with db() as connection:
        creation = connection.execute(
            "SELECT c.id,c.entity_id,c.author_id,c.visibility,c.is_sample "
            "FROM creations c WHERE c.id=?",
            (creation_id,),
        ).fetchone()
    if creation is None or creation["author_id"] != user["id"] or int(creation["is_sample"]):
        file.file.close()
        raise HTTPException(status_code=404, detail="Only the creator can add media to this record.")

    staged = None
    final_path = None
    reserved = False
    committed = False
    byte_size = 0
    media_id = f"media-{uuid.uuid4().hex}"
    try:
        stored = media_storage.store_stream(file.file, MEDIA_DIR, MAX_MEDIA_UPLOAD_BYTES)
        staged = Path(stored["temporary_path"])
        byte_size = int(stored["byte_size"])
        detected_mime = str(stored["mime_type"])
        declared_mime = (file.content_type or "").split(";", 1)[0].strip().lower()
        if declared_mime and declared_mime != "application/octet-stream" and declared_mime != detected_mime:
            raise HTTPException(status_code=415, detail="The file content does not match its declared media type.")

        reserve_media_quota(user["id"], byte_size)
        reserved = True
        storage_key = media_storage.new_storage_key(media_id, str(stored["extension"]))
        final_path = media_storage.storage_path(MEDIA_DIR, storage_key)
        os.replace(staged, final_path)
        staged = None
        created_at = utc_now()
        original_name = media_storage.safe_display_name(file.filename, str(stored["extension"]))
        record = {
            "id": media_id,
            "creation_id": creation_id,
            "uploaded_by": user["id"],
            "storage_key": storage_key,
            "original_name": original_name,
            "media_type": stored["media_type"],
            "mime_type": detected_mime,
            "byte_size": byte_size,
            "sha256": stored["sha256"],
            "created_at": created_at,
        }
        with db() as connection:
            connection.execute(
                "INSERT INTO creation_media(id,creation_id,uploaded_by,storage_key,original_name,media_type,mime_type,byte_size,sha256,created_at) "
                "VALUES(:id,:creation_id,:uploaded_by,:storage_key,:original_name,:media_type,:mime_type,:byte_size,:sha256,:created_at)",
                record,
            )
            converted = connection.execute(
                "UPDATE media_storage_usage SET used_bytes=used_bytes+?,reserved_bytes=reserved_bytes-?,file_count=file_count+1,reserved_files=reserved_files-1 "
                "WHERE user_id=? AND reserved_bytes>=? AND reserved_files>=1",
                (byte_size, byte_size, user["id"], byte_size),
            )
            if converted.rowcount != 1:
                raise RuntimeError("Media storage reservation could not be committed.")
            event_hash = record_world_event(
                connection,
                aggregate_type="creation",
                aggregate_id=creation_id,
                actor_id=user["id"],
                event_type="creation.media_added",
                creation_id=creation_id,
                entity_id=creation["entity_id"],
                payload={"media_id": media_id, "media_type": stored["media_type"], "mime_type": detected_mime, "byte_size": byte_size, "sha256": stored["sha256"]},
                is_public=creation["visibility"] == "public",
            )
            audit(connection, user["id"], "creation.media_added", {"creation_id": creation_id, "media_id": media_id, "sha256": stored["sha256"]})
        committed = True
        reserved = False
        return {**serialize_media(record), "event_hash": event_hash, "record_status": "stored_unverified_media"}
    except media_storage.MediaTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except media_storage.UnsupportedMedia as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    finally:
        file.file.close()
        if staged is not None:
            staged.unlink(missing_ok=True)
        if not committed:
            if final_path is not None:
                final_path.unlink(missing_ok=True)
            if reserved:
                release_media_reservation(user["id"], byte_size)


@app.get("/api/media/{media_id}")
def fetch_media(media_id: str, request: Request):
    if not re.fullmatch(r"media-[0-9a-f]{32}", media_id):
        raise HTTPException(status_code=404, detail="Media file not found.")
    user = request_user(request)
    with db() as connection:
        row = connection.execute(
            "SELECT m.storage_key,m.original_name,m.mime_type,c.author_id,c.visibility,e.visibility AS entity_visibility "
            "FROM creation_media m JOIN creations c ON c.id=m.creation_id "
            "JOIN entities e ON e.id=c.entity_id WHERE m.id=?",
            (media_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Media file not found.")
    is_public = row["visibility"] == "public" and row["entity_visibility"] == "public"
    if not is_public and (user is None or user["id"] != row["author_id"]):
        raise HTTPException(status_code=404, detail="Media file not found.")
    try:
        path = media_storage.storage_path(MEDIA_DIR, row["storage_key"])
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Media storage is unavailable.") from exc
    if not path.is_file():
        raise HTTPException(status_code=503, detail="Media storage is unavailable.")
    extension = path.suffix.lower()
    return FileResponse(
        path,
        media_type=row["mime_type"],
        headers={
            "Content-Disposition": f'inline; filename="{media_id}{extension}"',
            "Cache-Control": "public, max-age=3600" if is_public else "private, no-store",
        },
    )


@app.delete("/api/media/{media_id}")
def delete_media(media_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf), _media_lock: None = Depends(require_media_write_lock)):
    with db() as connection:
        row = connection.execute(
            "SELECT m.creation_id,m.storage_key,m.byte_size,m.sha256,m.media_type,m.mime_type,c.entity_id,c.author_id,c.visibility "
            "FROM creation_media m JOIN creations c ON c.id=m.creation_id WHERE m.id=?",
            (media_id,),
        ).fetchone()
        if row is None or row["author_id"] != user["id"]:
            raise HTTPException(status_code=404, detail="Media file not found.")
        updated = connection.execute(
            "UPDATE media_storage_usage SET used_bytes=used_bytes-?,file_count=file_count-1 "
            "WHERE user_id=? AND used_bytes>=? AND file_count>=1",
            (row["byte_size"], user["id"], row["byte_size"]),
        )
        if updated.rowcount != 1:
            raise HTTPException(status_code=409, detail="Media storage accounting needs repair before deletion.")
        connection.execute("DELETE FROM creation_media WHERE id=?", (media_id,))
        record_world_event(
            connection,
            aggregate_type="creation",
            aggregate_id=row["creation_id"],
            actor_id=user["id"],
            event_type="creation.media_removed",
            creation_id=row["creation_id"],
            entity_id=row["entity_id"],
            payload={"media_id": media_id, "sha256": row["sha256"]},
            is_public=row["visibility"] == "public",
        )
        audit(connection, user["id"], "creation.media_removed", {"creation_id": row["creation_id"], "media_id": media_id})
    try:
        media_storage.storage_path(MEDIA_DIR, row["storage_key"]).unlink(missing_ok=True)
    except OSError:
        pass
    return {"deleted": True, "id": media_id}


@app.post("/api/creations/{creation_id}/witness", status_code=201)
def witness_creation(creation_id: str, payload: WitnessInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        row = connection.execute("SELECT id,entity_id,author_id,visibility,beo_id,title FROM creations WHERE id=?", (creation_id,)).fetchone()
        if row is None or row["visibility"] != "public":
            raise HTTPException(status_code=404, detail="Creation not found.")
        if row["author_id"] == user["id"]:
            raise HTTPException(status_code=409, detail="You cannot record a witness action on your own creation.")
        witness_id = f"witness-{uuid.uuid4().hex}"
        created_at = utc_now()
        inserted = connection.execute("INSERT INTO witness_relations(id,creation_id,user_id,created_at) VALUES(?,?,?,?) ON CONFLICT(creation_id,user_id) DO NOTHING", (witness_id, creation_id, user["id"], created_at))
        if inserted.rowcount == 0:
            return {"creation_id": creation_id, "witnessed": True, "already_recorded": True, "message": "Your witness is already part of this creation's history."}
        event_hash = record_world_event(connection, aggregate_type="creation", aggregate_id=creation_id, actor_id=user["id"], event_type="witness.recorded", creation_id=creation_id, entity_id=row["entity_id"], payload={"creation_id": creation_id, "witness_id": witness_id, "recorded_at": created_at}, is_public=True)
        connection.execute("UPDATE creations SET witnesses=(SELECT COUNT(*) FROM witness_relations WHERE creation_id=?) WHERE id=?", (creation_id, creation_id))
        audit(connection, user["id"], "creation.witness_recorded", {"creation_id": creation_id, "witness_id": witness_id})
        try:
            action_economy.record_action(
                connection,
                beo_id=row["beo_id"],
                action_type="witness",
                title=f"Witness: {str(row['title'])[:60]}",
                detail=payload.note or "Recorded through the witness endpoint.",
                actor_id=user["id"],
                creation_id=creation_id,
                source="web",
                is_public=True,
            )
        except (ValueError, TypeError):
            pass
        updated = connection.execute("SELECT * FROM creations WHERE id=?", (creation_id,)).fetchone()
    return {"creation": serialize_creation(updated), "witnessed": True, "already_recorded": False, "event_hash": event_hash, "message": "Your explicit witness action was recorded. It does not imply a payment or endorsement."}


def _comment_visibility(connection, creation_id: str, user: dict | None):
    creation = connection.execute(
        "SELECT c.id,c.entity_id,c.author_id,c.visibility,c.title,e.visibility AS entity_visibility "
        "FROM creations c JOIN entities e ON e.id=c.entity_id WHERE c.id=?",
        (creation_id,),
    ).fetchone()
    if creation is None:
        raise HTTPException(status_code=404, detail="Creation not found.")
    is_public = creation["visibility"] == "public" and creation["entity_visibility"] == "public"
    if not is_public and (user is None or user["id"] != creation["author_id"]):
        raise HTTPException(status_code=404, detail="Creation not found.")
    return creation


def _serialize_comment(row: dict[str, Any], user: dict | None, creation_author_id: str | None) -> dict[str, Any]:
    return {
        "id": row["id"],
        "creation_id": row["creation_id"],
        "username": row["username"],
        "display_name": row.get("display_name") or row["username"],
        "body": row["body"],
        "created_at": row["created_at"],
        "is_owner": bool(user and row["user_id"] == user["id"]),
        "can_delete": bool(user and (row["user_id"] == user["id"] or creation_author_id == user["id"])),
    }


@app.get("/api/creations/{creation_id}/comments")
def list_creation_comments(creation_id: str, request: Request, limit: int = Query(default=100, ge=1, le=200)):
    user = request_user(request)
    with db() as connection:
        creation = _comment_visibility(connection, creation_id, user)
        rows = connection.execute(
            "SELECT c.id,c.creation_id,c.user_id,c.body,c.created_at,u.username,"
            "(SELECT display_name FROM entities e WHERE e.owner_id=c.user_id AND e.is_profile=1 LIMIT 1) AS display_name "
            "FROM creation_comments c JOIN users u ON u.id=c.user_id "
            "WHERE c.creation_id=? ORDER BY c.created_at ASC,c.id ASC LIMIT ?",
            (creation_id, limit),
        ).fetchall()
    return [_serialize_comment(dict(row), user, creation["author_id"]) for row in rows]


@app.post("/api/creations/{creation_id}/comments", status_code=201)
def create_creation_comment(creation_id: str, payload: CommentInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    body = payload.body.strip()
    if any(ord(character) < 32 and character not in "\n\t" for character in body):
        raise HTTPException(status_code=422, detail="Comment text contains control characters.")
    with db() as connection:
        creation = _comment_visibility(connection, creation_id, user)
        if creation["visibility"] != "public" or creation["entity_visibility"] != "public":
            raise HTTPException(status_code=409, detail="Only public creations accept comments.")
        comment_id = f"comment-{uuid.uuid4().hex}"
        created_at = utc_now()
        connection.execute(
            "INSERT INTO creation_comments(id,creation_id,user_id,body,created_at) VALUES(?,?,?,?,?)",
            (comment_id, creation_id, user["id"], body, created_at),
        )
        record_world_event(
            connection,
            aggregate_type="creation",
            aggregate_id=creation_id,
            actor_id=user["id"],
            event_type="creation.commented",
            creation_id=creation_id,
            entity_id=creation["entity_id"],
            payload={"comment_id": comment_id, "creation_id": creation_id, "excerpt": body[:160]},
            is_public=True,
        )
        audit(connection, user["id"], "creation.commented", {"creation_id": creation_id, "comment_id": comment_id})
        if creation["author_id"] and creation["author_id"] != user["id"]:
            connection.execute(
                "INSERT INTO notifications(id,user_id,event_type,actor_id,creation_id,payload_json,is_read,created_at) VALUES(?,?,?,?,?,?,0,?)",
                (
                    uuid.uuid4().hex,
                    creation["author_id"],
                    "comment.received",
                    user["id"],
                    creation_id,
                    json.dumps({"comment_id": comment_id, "name": user["username"], "creation_title": creation["title"], "excerpt": body[:160]}, separators=(",", ":")),
                    created_at,
                ),
            )
        row = connection.execute(
            "SELECT c.id,c.creation_id,c.user_id,c.body,c.created_at,u.username,"
            "(SELECT display_name FROM entities e WHERE e.owner_id=c.user_id AND e.is_profile=1 LIMIT 1) AS display_name "
            "FROM creation_comments c JOIN users u ON u.id=c.user_id WHERE c.id=?",
            (comment_id,),
        ).fetchone()
    return _serialize_comment(dict(row), user, creation["author_id"])


@app.delete("/api/creations/{creation_id}/comments/{comment_id}")
def delete_creation_comment(creation_id: str, comment_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        creation = connection.execute("SELECT id,author_id,entity_id FROM creations WHERE id=?", (creation_id,)).fetchone()
        if creation is None:
            raise HTTPException(status_code=404, detail="Creation not found.")
        comment = connection.execute(
            "SELECT id,user_id FROM creation_comments WHERE id=? AND creation_id=?", (comment_id, creation_id)
        ).fetchone()
        if comment is None:
            raise HTTPException(status_code=404, detail="Comment not found.")
        if comment["user_id"] != user["id"] and creation["author_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Only the comment author or creation owner can remove this comment.")
        connection.execute("DELETE FROM creation_comments WHERE id=?", (comment_id,))
        record_world_event(
            connection,
            aggregate_type="creation",
            aggregate_id=creation_id,
            actor_id=user["id"],
            event_type="creation.comment_removed",
            creation_id=creation_id,
            entity_id=creation["entity_id"],
            payload={"comment_id": comment_id, "creation_id": creation_id},
            is_public=True,
        )
        audit(connection, user["id"], "creation.comment_removed", {"creation_id": creation_id, "comment_id": comment_id})
    return {"deleted": True, "id": comment_id}


ARCHETYPE_DETAILS: dict[str, str] = {
    "Steward": "Keeps long-term care and continuity alive: steady, reliable and low in negative space.",
    "Builder": "Turns plans into artefacts and evidence: persistent, practical and evidence-rich.",
    "Witness": "Notices and records what others do: consistent, attentive and evidence-focused.",
    "Weaver": "Connects people, projects and topics: broad, reciprocal and context-rich.",
    "Teacher": "Explains, mentors and documents learning: context-rich and strong on evidence.",
    "Guardian": "Protects boundaries, safety and shared rules: consistent and evidence-led.",
    "Healer": "Repairs and restores with care: high reciprocity and rich context.",
    "Explorer": "Seeks novelty and new domains: broad, novel and adaptive.",
}


@app.get("/api/archetypes")
def archetype_catalog():
    data = json.loads(Path(__file__).with_name("archetype_vectors.json").read_text(encoding="utf-8"))
    entries = []
    for name, vector in data.get("vectors", {}).items():
        slug = name.lower()
        entries.append(
            {
                "name": name,
                "slug": slug,
                "description": ARCHETYPE_DETAILS.get(name, "Local archetype prototype."),
                "image_url": f"/assets/archetypes/{slug}.jpg",
                "image_notice": "Illustrative photo from Picsum (Unsplash) for local display; not a measurement or portrait.",
                "prototype_vector": vector,
                "feature_order": data.get("feature_order", []),
                "basis": "local_scoring_prototype_not_measurement",
            }
        )
    return {
        "version": data.get("version"),
        "note": data.get("note"),
        "archetypes": entries,
        "image_notice": "Archetype images are illustrative photos from Picsum (Unsplash) for local demo display. They are not measurements or portraits of real people.",
    }


def _payment_config_or_503() -> payments.PaystackConfig:
    try:
        config = payments.PaystackConfig.from_env()
    except payments.PaymentConfigurationError as error:
        raise HTTPException(status_code=503, detail="Payment processing is misconfigured; no transaction was started.") from error
    if config is None:
        raise HTTPException(status_code=503, detail="Payment processing is not configured; no transaction was started.")
    if _payment_currency_is_inconsistent(config):
        raise HTTPException(status_code=503, detail="Payment currency conflicts with the existing settlement ledger; operator review is required.")
    return config


def _payment_currency_is_inconsistent(config: payments.PaystackConfig) -> bool:
    with db() as connection:
        currencies = connection.execute("SELECT DISTINCT currency FROM commons_ledger").fetchall()
    return any(row["currency"] != config.currency for row in currencies)


def _settlement_display_currency() -> str | None:
    with db() as connection:
        currencies = connection.execute("SELECT DISTINCT currency FROM commons_ledger").fetchall()
    if len(currencies) == 1:
        return currencies[0]["currency"]
    if len(currencies) > 1:
        return None
    try:
        config = payments.PaystackConfig.from_env()
    except payments.PaymentConfigurationError:
        config = None
    return config.currency if config else "USD"


def payment_runtime_status() -> str:
    status = payments.payment_processing_status()
    if status != "ready":
        return status
    try:
        config = payments.PaystackConfig.from_env()
        return "misconfigured" if config and _payment_currency_is_inconsistent(config) else "ready"
    except payments.PaymentConfigurationError:
        return "misconfigured"


def _require_verified_payment_email(user: dict) -> str:
    email = user.get("email")
    if not email or not user.get("email_verified_at"):
        raise HTTPException(status_code=409, detail="Verify an email address before starting payment processing.")
    return email


def _payment_name_key(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip().casefold()


def _settle_paystack_transaction(
    *, reference: str, transaction: dict, event_key: str, event_type: str, payload_hash: str,
) -> dict:
    with db() as connection:
        intent = connection.execute(
            "SELECT f.*,c.author_id FROM funding_intents f JOIN creations c ON c.id=f.creation_id "
            "WHERE f.provider_reference=? AND f.provider='paystack'",
            (reference,),
        ).fetchone()
        if intent is None:
            raise payments.PaymentVerificationError("Payment reference does not match a support intent.")
        transaction_id, fee_cents = payments.verified_transaction_matches(
            transaction,
            reference=reference,
            amount_minor=int(intent["amount_cents"]),
            currency=intent["currency"],
        )
        if intent["status"] == "settled":
            if intent["provider_transaction_id"] != transaction_id:
                raise payments.PaymentVerificationError("The support intent was settled by another transaction.")
            return {"status": "settled", "payment_processed": True, "transaction_id": transaction_id}
        if intent["status"] == "failed":
            raise payments.PaymentVerificationError("This support intent has already failed.")

        created_at = utc_now()
        connection.execute(
            "INSERT INTO payment_provider_events(id,provider_event_id,event_type,funding_intent_id,provider_transaction_id,payload_hash,created_at) "
            "VALUES(?,?,?,?,?,?,?) ON CONFLICT(provider_event_id) DO NOTHING",
            (f"payment-event-{uuid.uuid4().hex}", event_key, event_type, intent["id"], transaction_id, payload_hash, created_at),
        )
        ledger = commons.ledger_row(intent["id"], intent["creation_id"], intent["currency"], int(intent["amount_cents"]), created_at)
        ledger["provider_transaction_id"] = transaction_id
        ledger["provider_fee_cents"] = fee_cents
        connection.execute(
            "INSERT INTO commons_ledger(id,funding_intent_id,creation_id,currency,gross_cents,creator_cents,commons_cents,provider_transaction_id,provider_fee_cents,creator_funding_cents,infrastructure_cents,negative_space_cents,falsifiability_cents,policy_version,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            (ledger["id"], ledger["funding_intent_id"], ledger["creation_id"], ledger["currency"], ledger["gross_cents"], ledger["creator_cents"], ledger["commons_cents"], transaction_id, fee_cents, ledger["creator_funding_cents"], ledger["infrastructure_cents"], ledger["negative_space_cents"], ledger["falsifiability_cents"], ledger["policy_version"], ledger["created_at"]),
        )
        saved_ledger = connection.execute(
            "SELECT funding_intent_id,provider_transaction_id FROM commons_ledger WHERE funding_intent_id=? OR provider_transaction_id=?",
            (intent["id"], transaction_id),
        ).fetchone()
        if saved_ledger is None or saved_ledger["funding_intent_id"] != intent["id"] or saved_ledger["provider_transaction_id"] != transaction_id:
            raise payments.PaymentVerificationError("Payment transaction is already attached to another settlement.")

        updated = connection.execute(
            "UPDATE funding_intents SET status='settled',provider_transaction_id=?,provider_fee_cents=?,settled_at=?,updated_at=? "
            "WHERE id=? AND status<>'settled'",
            (transaction_id, fee_cents, created_at, created_at, intent["id"]),
        )
        if updated.rowcount:
            connection.execute(
                "UPDATE creations SET witnessed_cents=witnessed_cents+? WHERE id=?",
                (int(intent["amount_cents"]), intent["creation_id"]),
            )
            record_world_event(
                connection,
                aggregate_type="creation",
                aggregate_id=intent["creation_id"],
                actor_id=intent["supporter_id"],
                event_type="support.settled",
                creation_id=intent["creation_id"],
                payload={"intent_id": intent["id"], "amount_cents": int(intent["amount_cents"]), "currency": intent["currency"], "provider": "paystack", "provider_transaction_id": transaction_id},
                is_public=True,
            )
            if intent["author_id"]:
                connection.execute(
                    "INSERT INTO notifications(id,user_id,event_type,actor_id,creation_id,payload_json,created_at) VALUES(?,?,?,?,?,?,?)",
                    (f"notification-{uuid.uuid4().hex}", intent["author_id"], "support.settled", intent["supporter_id"], intent["creation_id"], json.dumps({"amount_cents": int(intent["amount_cents"]), "currency": intent["currency"]}, separators=(",", ":")), created_at),
                )
            audit(connection, intent["supporter_id"], "support.settled", {"intent_id": intent["id"], "provider_transaction_id": transaction_id, "amount_cents": int(intent["amount_cents"]), "currency": intent["currency"], "provider_fee_cents": fee_cents})
    return {"status": "settled", "payment_processed": True, "transaction_id": transaction_id}


@app.get("/api/integrations/payments/status", response_model=PaymentIntegrationStatusResponse)
def payment_integration_status(_: dict = Depends(require_user)):
    status = payment_runtime_status()
    currency = None
    try:
        config = payments.PaystackConfig.from_env()
        currency = config.currency if config else None
    except payments.PaymentConfigurationError:
        pass
    return {
        "provider": "paystack", "status": status, "currency": currency,
        "hosted_checkout": status == "ready", "verified_webhooks": status == "ready",
        "creator_split": {"creator_pct": 85, "commons_pct": 15},
        "notice": "Checkout is enabled only after an administrator configures Paystack secrets and a public HTTPS URL.",
    }


@app.get("/api/payments/banks", response_model=list[PaymentBankResponse])
def payment_banks(request: Request, currency: str = Query(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$"), _: dict = Depends(require_user)):
    config = _payment_config_or_503()
    if currency != config.currency:
        raise HTTPException(status_code=422, detail="Requested currency does not match this Witness World instance.")
    reserve_payment_provider_action(request)
    try:
        return payments.PaystackClient(config).list_banks(currency)
    except payments.PaymentError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/api/payments/accounts/me", response_model=PayoutAccountStatusResponse)
def own_payout_account(user: dict = Depends(require_user)):
    with db() as connection:
        account = connection.execute("SELECT currency,account_last4,status FROM payment_accounts WHERE user_id=?", (user["id"],)).fetchone()
    if account is None or account["status"] != "ready":
        return {"payment_processing": payment_runtime_status(), "connected": False, "currency": None, "account_last4": None}
    return {"payment_processing": payment_runtime_status(), "connected": True, "currency": account["currency"], "account_last4": account["account_last4"]}


@app.post("/api/payments/accounts/resolve", response_model=PayoutAccountResolutionResponse)
def resolve_payout_account(request: Request, payload: PayoutAccountResolveInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    config = _payment_config_or_503()
    _require_verified_payment_email(user)
    if payload.currency != config.currency:
        raise HTTPException(status_code=422, detail="Payout account currency does not match this Witness World instance.")
    reserve_payment_provider_action(request)
    try:
        resolved = payments.PaystackClient(config).resolve_bank_account(payload.settlement_bank, payload.account_number)
    except payments.PaymentError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    account_name = resolved["account_name"].strip()[:120]
    return {"account_name": account_name, "bank_code": payload.settlement_bank, "last4": payload.account_number[-4:], "currency": payload.currency, "confirmation_required": True}


@app.post("/api/payments/accounts", response_model=PayoutAccountResponse, status_code=201)
def connect_payout_account(request: Request, payload: PayoutAccountInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    config = _payment_config_or_503()
    email = _require_verified_payment_email(user)
    if payload.currency != config.currency:
        raise HTTPException(status_code=422, detail="Payout account currency does not match this Witness World instance.")
    reserve_payment_provider_action(request)
    client = payments.PaystackClient(config)
    try:
        resolved = client.resolve_bank_account(payload.settlement_bank, payload.account_number)
    except payments.PaymentError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if _payment_name_key(resolved["account_name"]) != _payment_name_key(payload.confirm_account_name):
        raise HTTPException(status_code=409, detail="The confirmed account name does not match the verified bank account.")

    started_at = utc_now()
    with db() as connection:
        existing = connection.execute("SELECT status,creation_started_at FROM payment_accounts WHERE user_id=?", (user["id"],)).fetchone()
        if existing and existing["status"] == "ready":
            raise HTTPException(status_code=409, detail="A payout account is already connected to this profile.")
        if existing:
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(existing["creation_started_at"])).total_seconds()
            except (TypeError, ValueError):
                age = 0
            if age < 300:
                raise HTTPException(status_code=409, detail="Payout account setup is already in progress.")
            connection.execute("UPDATE payment_accounts SET creation_started_at=?,updated_at=? WHERE user_id=? AND status='creating'", (started_at, started_at, user["id"]))
        else:
            connection.execute("INSERT INTO payment_accounts(user_id,provider,currency,status,creation_started_at,created_at,updated_at) VALUES(?,'paystack',?,'creating',?,?,?)", (user["id"], payload.currency, started_at, started_at, started_at))
        profile = connection.execute("SELECT display_name FROM entities WHERE owner_id=? AND is_profile=1", (user["id"],)).fetchone()
    business_name = (profile["display_name"] if profile else user["username"])[:100]
    try:
        subaccount = client.create_subaccount(business_name=business_name, bank_code=payload.settlement_bank, account_number=payload.account_number, email=email, currency=payload.currency)
        subaccount_code = subaccount["subaccount_code"]
        with db() as connection:
            connection.execute("UPDATE payment_accounts SET subaccount_code=?,account_last4=?,status='ready',updated_at=? WHERE user_id=? AND status='creating'", (subaccount_code, payload.account_number[-4:], utc_now(), user["id"]))
    except payments.PaymentError as error:
        with db() as connection:
            connection.execute("DELETE FROM payment_accounts WHERE user_id=? AND status='creating'", (user["id"],))
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception:
        with db() as connection:
            connection.execute("DELETE FROM payment_accounts WHERE user_id=? AND status='creating'", (user["id"],))
        raise
    return {"provider": "paystack", "status": "ready", "currency": payload.currency, "account_last4": payload.account_number[-4:], "connected": True}


@app.post("/api/creations/{creation_id}/support", status_code=201, response_model=SupportCheckoutResponse)
def create_support_intent(creation_id: str, request: Request, payload: FundingIntentInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    try:
        config = payments.PaystackConfig.from_env()
    except payments.PaymentConfigurationError as error:
        raise HTTPException(status_code=503, detail="Payment processing is misconfigured; no transaction was started.") from error
    if config:
        if _payment_currency_is_inconsistent(config):
            raise HTTPException(status_code=503, detail="Payment currency conflicts with the existing settlement ledger; operator review is required.")
        reserve_payment_provider_action(request)
        email = _require_verified_payment_email(user)
        if payload.currency != config.currency:
            raise HTTPException(status_code=422, detail="Support currency does not match this Witness World instance.")
    else:
        email = None

    with db() as connection:
        creation = connection.execute("SELECT id,author_id,visibility,is_sample FROM creations WHERE id=?", (creation_id,)).fetchone()
        if creation is None or creation["visibility"] != "public":
            raise HTTPException(status_code=404, detail="Creation not found.")
        if int(creation["is_sample"]):
            raise HTTPException(status_code=409, detail="Sample records are fictional and cannot receive support intents.")
        if creation["author_id"] == user["id"]:
            raise HTTPException(status_code=409, detail="You cannot create a support intent for your own work.")
        account = None
        if config:
            account = connection.execute("SELECT subaccount_code FROM payment_accounts WHERE user_id=? AND status='ready' AND currency=?", (creation["author_id"], config.currency)).fetchone()
            if account is None:
                raise HTTPException(status_code=409, detail="This creator has not connected a verified payout account yet.")
        existing = connection.execute("SELECT * FROM funding_intents WHERE supporter_id=? AND idempotency_key=?", (user["id"], payload.idempotency_key)).fetchone()
        if existing:
            if existing["creation_id"] != creation_id or int(existing["amount_cents"]) != payload.amount_cents or existing["currency"] != payload.currency:
                raise HTTPException(status_code=409, detail="That idempotency key was already used for another support intent.")
            intent_id = existing["id"]
            if config and existing["status"] != "settled":
                reference = existing["provider_reference"] or f"ww-{uuid.uuid4().hex}"
                connection.execute("UPDATE funding_intents SET provider='paystack',provider_reference=?,updated_at=? WHERE id=?", (reference, utc_now(), intent_id))
        else:
            intent_id = f"support-{uuid.uuid4().hex}"
            created_at = utc_now()
            reference = f"ww-{uuid.uuid4().hex}" if config else None
            connection.execute(
                "INSERT INTO funding_intents(id,creation_id,supporter_id,amount_cents,currency,status,provider,provider_reference,idempotency_key,created_at,updated_at) "
                "VALUES(?,?,?,?,?,'awaiting_payment_provider',?,?,?,?,?)",
                (intent_id, creation_id, user["id"], payload.amount_cents, payload.currency, "paystack" if config else "unconfigured", reference, payload.idempotency_key, created_at, created_at),
            )
            record_world_event(connection, aggregate_type="creation", aggregate_id=creation_id, actor_id=user["id"], event_type="support.intent_created", payload={"intent_id": intent_id, "amount_cents": payload.amount_cents, "currency": payload.currency, "status": "awaiting_payment_provider"})
            audit(connection, user["id"], "support.intent_created", {"intent_id": intent_id, "creation_id": creation_id, "amount_cents": payload.amount_cents, "currency": payload.currency})
        intent = connection.execute("SELECT * FROM funding_intents WHERE id=?", (intent_id,)).fetchone()
    if intent["status"] == "settled":
        return {"id": intent_id, "creation_id": creation_id, "amount_cents": payload.amount_cents, "currency": payload.currency, "status": "settled", "payment_processed": True, "allocation_preview": commons.planned_distribution(payload.amount_cents), "message": "Provider verified the payment and the settlement is recorded."}
    if not config:
        return {"id": intent_id, "creation_id": creation_id, "amount_cents": payload.amount_cents, "currency": payload.currency, "status": intent["status"], "payment_processed": False, "allocation_preview": commons.planned_distribution(payload.amount_cents), "message": "This is a saved support intent. No payment was taken; payment processing is not configured."}
    if intent["checkout_url"]:
        return {"id": intent_id, "creation_id": creation_id, "amount_cents": payload.amount_cents, "currency": payload.currency, "status": intent["status"], "payment_processed": False, "checkout_url": intent["checkout_url"], "allocation_preview": commons.planned_distribution(payload.amount_cents), "message": "Continue through Paystack's hosted checkout. The payment is not recorded until server-side verification."}

    now = datetime.now(timezone.utc)
    now_text = now.isoformat(timespec="microseconds")
    stale_before = (now.timestamp() - 300)
    stale_text = datetime.fromtimestamp(stale_before, timezone.utc).isoformat(timespec="microseconds")
    with db() as connection:
        claimed = connection.execute(
            "UPDATE funding_intents SET checkout_started_at=?,updated_at=? WHERE id=? AND checkout_url IS NULL AND (checkout_started_at IS NULL OR checkout_started_at<?)",
            (now_text, now_text, intent_id, stale_text),
        )
        if claimed.rowcount == 0:
            current = connection.execute("SELECT checkout_url,status FROM funding_intents WHERE id=?", (intent_id,)).fetchone()
            if current and current["checkout_url"]:
                return {"id": intent_id, "creation_id": creation_id, "amount_cents": payload.amount_cents, "currency": payload.currency, "status": current["status"], "payment_processed": False, "checkout_url": current["checkout_url"], "allocation_preview": commons.planned_distribution(payload.amount_cents), "message": "Continue through Paystack's hosted checkout."}
            raise HTTPException(status_code=409, detail="Checkout is already being prepared; retry in a moment.")
    client = payments.PaystackClient(config)
    try:
        checkout = client.initialize_transaction(email=email, amount_minor=payload.amount_cents, currency=payload.currency, reference=intent["provider_reference"], subaccount_code=account["subaccount_code"])
        with db() as connection:
            connection.execute("UPDATE funding_intents SET checkout_url=?,status='pending',checkout_started_at=NULL,updated_at=? WHERE id=? AND checkout_url IS NULL", (checkout["authorization_url"], utc_now(), intent_id))
            saved = connection.execute("SELECT checkout_url,status FROM funding_intents WHERE id=?", (intent_id,)).fetchone()
    except payments.PaymentError as error:
        with db() as connection:
            connection.execute("UPDATE funding_intents SET checkout_started_at=NULL,updated_at=? WHERE id=? AND checkout_url IS NULL", (utc_now(), intent_id))
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {"id": intent_id, "creation_id": creation_id, "amount_cents": payload.amount_cents, "currency": payload.currency, "status": saved["status"], "payment_processed": False, "checkout_url": saved["checkout_url"], "allocation_preview": commons.planned_distribution(payload.amount_cents), "message": "Continue through Paystack's hosted checkout. The payment is not recorded until server-side verification."}


@app.get("/api/payments/return", response_model=PaymentReturnResponse)
def paystack_return(request: Request, reference: str = Query(min_length=8, max_length=100)):
    config = _payment_config_or_503()
    with db() as connection:
        intent = connection.execute("SELECT id,status,provider_transaction_id FROM funding_intents WHERE provider_reference=? AND provider='paystack'", (reference,)).fetchone()
    if intent is None:
        raise HTTPException(status_code=404, detail="Payment return was not found.")
    if intent["status"] == "settled":
        return {"reference": reference, "status": "settled", "payment_processed": True, "message": "Payment is verified and recorded."}
    reserve_payment_provider_action(request)
    try:
        transaction = payments.PaystackClient(config).verify_transaction(reference)
        if transaction.get("status") != "success":
            status = "failed" if transaction.get("status") in {"failed", "abandoned"} else "pending"
            if status == "failed":
                with db() as connection:
                    connection.execute("UPDATE funding_intents SET status='failed',updated_at=? WHERE id=? AND status<>'settled'", (utc_now(), intent["id"]))
            return {"reference": reference, "status": status, "payment_processed": False, "message": "No successful provider settlement has been recorded."}
        digest = hashlib.sha256(json.dumps(transaction, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
        settled = _settle_paystack_transaction(reference=reference, transaction=transaction, event_key=f"paystack:return-verify:{transaction.get('id')}", event_type="return_verify", payload_hash=digest)
    except payments.PaymentProviderUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except payments.PaymentVerificationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {"reference": reference, "status": settled["status"], "payment_processed": settled["payment_processed"], "message": "Payment is verified and recorded."}


@app.post("/api/integrations/payments/paystack/webhook")
async def paystack_webhook(request: Request):
    try:
        config = payments.PaystackConfig.from_env()
    except payments.PaymentConfigurationError as error:
        raise HTTPException(status_code=503, detail="Payment processing is misconfigured.") from error
    if config is None:
        raise HTTPException(status_code=503, detail="Payment processing is not configured.")
    raw_body = await request.body()
    signature = request.headers.get("paystack-signature")
    if not payments.verify_webhook_signature(raw_body, signature, config.webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid payment provider signature.")
    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=400, detail="Invalid payment provider event.") from error
    if not isinstance(payload, dict) or payload.get("event") != "charge.success":
        return {"received": True, "settled": False}
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("reference"), str):
        raise HTTPException(status_code=400, detail="Invalid payment provider event.")
    try:
        transaction = payments.PaystackClient(config).verify_transaction(data["reference"])
        transaction_id = transaction.get("id")
        if isinstance(transaction_id, bool) or not isinstance(transaction_id, (int, str)):
            raise payments.PaymentVerificationError("Verified transaction ID is invalid.")
        result = _settle_paystack_transaction(
            reference=data["reference"], transaction=transaction,
            event_key=f"paystack:charge.success:{transaction_id}",
            event_type="charge.success", payload_hash=hashlib.sha256(raw_body).hexdigest(),
        )
    except payments.PaymentProviderUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except payments.PaymentVerificationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {"received": True, "settled": result["payment_processed"]}


@app.get("/api/connections", response_model=list[ConnectionCandidateResponse])
def connections(request: Request):
    user = request_user(request)
    with db() as connection:
        requested_statuses = {row["partner_id"]: row["status"] for row in connection.execute("SELECT partner_id,status FROM connection_requests WHERE user_id=?", (user["id"],)).fetchall()} if user else {}
        rows = connection.execute("SELECT e.id,e.display_name,e.entity_kind,e.location,e.owner_id,c.id AS creation_id,COALESCE(c.title,'Public member profile') AS title,COALESCE(c.domain,'Community') AS domain,COALESCE(c.tags_json,'[]') AS tags_json,e.is_profile FROM entities e LEFT JOIN creations c ON c.entity_id=e.id AND c.visibility='public' AND c.is_sample=0 WHERE e.visibility='public' AND e.owner_id IS NOT NULL AND (e.is_profile=1 OR c.id IS NOT NULL) ORDER BY e.is_profile DESC,c.created_at DESC LIMIT 80").fetchall()
        public_tags_by_owner: dict[str, dict[str, str]] = {}
        relevant_owners = {row["owner_id"] for row in rows if row["owner_id"]}
        if user:
            relevant_owners.add(user["id"])
        if relevant_owners:
            owner_slots = ",".join("?" for _ in relevant_owners)
            public_tag_rows = connection.execute(
                "SELECT c.author_id,c.tags_json,c.title,c.domain,c.created_at FROM creations c "
                "JOIN entities e ON e.id=c.entity_id "
                "WHERE c.visibility='public' AND e.visibility='public' AND c.is_sample=0 "
                f"AND c.author_id IN ({owner_slots}) ORDER BY c.created_at DESC",
                tuple(sorted(relevant_owners)),
            ).fetchall()
        else:
            public_tag_rows = []
        public_work_by_owner: dict[str, dict[str, str]] = {}
        for tag_row in public_tag_rows:
            labels = public_tags_by_owner.setdefault(tag_row["author_id"], {})
            public_work_by_owner.setdefault(
                tag_row["author_id"],
                {"title": tag_row["title"], "domain": tag_row["domain"]},
            )
            for raw_tag in json.loads(tag_row["tags_json"]):
                label = raw_tag.strip()
                if label:
                    labels.setdefault(label.casefold(), label)
        own_tags = set(public_tags_by_owner.get(user["id"], {})) if user else set()
    candidates = []
    seen_owners: set[str] = set()
    colors = ["peach", "lilac", "mint", "gold", "blue"]
    for row in rows:
        if row["owner_id"] in seen_owners or (user and row["owner_id"] == user["id"]):
            continue
        seen_owners.add(row["owner_id"])
        candidate_topics = public_tags_by_owner.get(row["owner_id"], {})
        public_work = public_work_by_owner.get(row["owner_id"])
        candidate_tag_keys = set(candidate_topics)
        resonates = protocol.resonance_communicates(own_tags, candidate_tag_keys)
        shared = sorted(candidate_topics[tag] for tag in own_tags.intersection(candidate_tag_keys)) if resonates else []
        domain = public_work["domain"] if int(row["is_profile"]) and public_work else row["domain"]
        title = public_work["title"] if int(row["is_profile"]) and public_work else row["title"]
        why = ("Shared public topics: " + ", ".join(shared)) if shared else ("Public profile chosen by this member." if int(row["is_profile"]) else f"Public work in {domain} is open to a conversation.")
        request_status = requested_statuses.get(row["id"])
        candidates.append({"id": row["id"], "entity_id": row["id"], "name": row["display_name"], "role": "Member profile" if int(row["is_profile"]) else f"{row['entity_kind']} · {domain}", "location": row["location"] or "Location not shared", "domain": domain, "creation_title": title, "why": why, "initials": "".join(part[0] for part in row["display_name"].split()[:2]).upper(), "color": colors[len(candidates) % len(colors)], "shared_topics": shared, "resonance": {"formula": "L0.3", "communicates": resonates}, "requested": request_status in {"pending", "accepted"}, "request_status": request_status})
    return candidates


@app.post("/api/connections", status_code=201)
def request_connection(payload: ConnectionInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        partner = connection.execute("SELECT e.id,e.owner_id,e.display_name FROM entities e LEFT JOIN creations c ON c.entity_id=e.id AND c.visibility='public' AND c.is_sample=0 WHERE e.id=? AND e.visibility='public' AND (e.is_profile=1 OR c.id IS NOT NULL) LIMIT 1", (payload.partner_id,)).fetchone()
        if partner is None or partner["owner_id"] == user["id"]:
            raise HTTPException(status_code=404, detail="Public co-creator profile not found.")
        created_at = utc_now()
        inserted = connection.execute("INSERT INTO connection_requests(partner_id,created_at,user_id) VALUES(?,?,?) ON CONFLICT(partner_id,user_id) DO NOTHING", (partner["id"], created_at, user["id"]))
        if inserted.rowcount == 0:
            previous = connection.execute("SELECT id,status FROM connection_requests WHERE partner_id=? AND user_id=?", (partner["id"], user["id"])).fetchone()
            if previous["status"] == "declined":
                connection.execute(
                    "UPDATE connection_requests SET status='pending',responded_at=NULL,created_at=? WHERE id=?",
                    (created_at, previous["id"]),
                )
                if partner["owner_id"] is not None:
                    connection.execute("INSERT INTO notifications(id,user_id,event_type,actor_id,creation_id,payload_json,is_read,created_at) VALUES(?,?,?,?,?, ?,0,?)", (uuid.uuid4().hex, partner["owner_id"], "connection.requested", user["id"], None, json.dumps({"request_id": previous["id"], "entity_id": partner["id"], "name": user["username"]}, separators=(",", ":")), created_at))
                record_world_event(connection, aggregate_type="entity", aggregate_id=partner["id"], actor_id=user["id"], event_type="connection.requested", payload={"entity_id": partner["id"], "rerequested": True})
                audit(connection, user["id"], "connection.requested", {"partner_id": partner["id"], "rerequested": True})
                return {"id": previous["id"], "partner_id": partner["id"], "requested": True, "status": "pending", "message": "Your request was sent again. The recipient can respond in Witness World; no external message was sent."}
            return {"id": previous["id"], "partner_id": partner["id"], "requested": True, "status": previous["status"], "already_recorded": True, "message": "Your request is already saved in Witness World."}
        request_row = connection.execute("SELECT id FROM connection_requests WHERE partner_id=? AND user_id=?", (partner["id"], user["id"])).fetchone()
        if partner["owner_id"] is not None:
            connection.execute("INSERT INTO notifications(id,user_id,event_type,actor_id,creation_id,payload_json,is_read,created_at) VALUES(?,?,?,?,?, ?,0,?)", (uuid.uuid4().hex, partner["owner_id"], "connection.requested", user["id"], None, json.dumps({"request_id": request_row["id"], "entity_id": partner["id"], "name": user["username"]}, separators=(",", ":")), created_at))
        record_world_event(connection, aggregate_type="entity", aggregate_id=partner["id"], actor_id=user["id"], event_type="connection.requested", payload={"entity_id": partner["id"]})
        audit(connection, user["id"], "connection.requested", {"partner_id": partner["id"]})
    return {"id": request_row["id"], "partner_id": partner["id"], "requested": True, "status": "pending", "message": "Your request was saved. The recipient can respond in Witness World; no external message was sent."}


@app.get("/api/connections/requests")
def received_connection_requests(user: dict = Depends(require_user)):
    with db() as connection:
        rows = connection.execute("SELECT r.id,r.created_at,r.status,r.partner_id,e.display_name AS entity_name,e.entity_kind,u.username AS requester FROM connection_requests r JOIN entities e ON e.id=r.partner_id JOIN users u ON u.id=r.user_id WHERE e.owner_id=? AND r.status='pending' ORDER BY r.created_at DESC LIMIT 100", (user["id"],)).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/connections/requests/{request_id}/respond")
def respond_to_connection(request_id: int, payload: ConnectionResponseInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        request_row = connection.execute("SELECT r.id,r.user_id,r.status,r.partner_id,e.owner_id,e.display_name FROM connection_requests r JOIN entities e ON e.id=r.partner_id WHERE r.id=?", (request_id,)).fetchone()
        if request_row is None or request_row["owner_id"] != user["id"]:
            raise HTTPException(status_code=404, detail="Connection request not found.")
        if request_row["status"] != "pending":
            raise HTTPException(status_code=409, detail="This request has already been answered.")
        responded_at = utc_now()
        connection.execute("UPDATE connection_requests SET status=?,responded_at=? WHERE id=? AND status='pending'", (payload.decision, responded_at, request_id))
        event_type = "connection.accepted" if payload.decision == "accepted" else "connection.declined"
        connection.execute("INSERT INTO notifications(id,user_id,event_type,actor_id,creation_id,payload_json,is_read,created_at) VALUES(?,?,?,?,?, ?,0,?)", (uuid.uuid4().hex, request_row["user_id"], event_type, user["id"], None, json.dumps({"entity_id": request_row["partner_id"], "entity_name": request_row["display_name"]}, separators=(",", ":")), responded_at))
        record_world_event(connection, aggregate_type="entity", aggregate_id=request_row["partner_id"], actor_id=user["id"], event_type=event_type, payload={"request_id": request_id, "decision": payload.decision})
        audit(connection, user["id"], event_type, {"request_id": request_id})
    return {"id": request_id, "status": payload.decision, "responded_at": responded_at}


@app.get("/api/entities")
def entities(request: Request):
    user = request_user(request)
    with db() as connection:
        rows = connection.execute("SELECT c.id,c.entity_id,e.beo_id,c.title,c.creator,e.display_name,e.location,e.owner_id,c.entity_kind,c.domain,c.summary,c.depth,c.coherence,c.evidence_count,c.witnesses,c.witnessed_cents,c.tags_json,c.created_at,e.visibility,c.is_sample FROM creations c JOIN entities e ON e.id=c.entity_id WHERE c.visibility='public' AND e.visibility='public' ORDER BY c.created_at DESC").fetchall()
        public_profiles = connection.execute("SELECT id,beo_id,display_name,location,created_at,owner_id FROM entities WHERE is_profile=1 AND visibility='public' ORDER BY created_at DESC").fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["tags"] = json.loads(item.pop("tags_json"))
        item["record_type"] = "creation"
        item["is_sample"] = bool(item["is_sample"])
        item["is_owner"] = bool(user and row["owner_id"] == user["id"])
        item.pop("owner_id", None)
        result.append(item)
    for row in public_profiles:
        result.append({"id": row["id"], "entity_id": row["id"], "beo_id": row["beo_id"], "title": "Public member profile", "creator": row["display_name"], "display_name": row["display_name"], "location": row["location"], "entity_kind": "Person", "domain": "Member profile", "summary": "This member chose to make their profile visible in the Witness World directory. The BEO identifier is a claim-derived record key, not identity verification.", "depth": None, "coherence": None, "evidence_count": 0, "witnesses": 0, "witnessed_cents": 0, "tags": [], "created_at": row["created_at"], "visibility": "public", "is_sample": False, "record_type": "profile", "is_owner": bool(user and row["owner_id"] == user["id"])})
    return result


@app.get("/api/world/timeline", response_model=WorldTimelineResponse)
def world_timeline(days: int = Query(default=30, ge=1, le=180)):
    cutoff = datetime.now(timezone.utc).timestamp() - days * 86400
    with db() as connection:
        if IS_TIMESCALE:
            rows = connection.execute("SELECT time_bucket(INTERVAL '1 day',occurred_at) AS bucket,event_type,COUNT(*) AS n FROM world_events WHERE is_public=TRUE AND occurred_at>=? GROUP BY bucket,event_type ORDER BY bucket,event_type", (datetime.fromtimestamp(cutoff, timezone.utc).isoformat(),)).fetchall()
        else:
            cutoff_text = datetime.fromtimestamp(cutoff, timezone.utc).isoformat(timespec="microseconds")
            rows = connection.execute("SELECT substr(occurred_at,1,10) AS bucket,event_type,COUNT(*) AS n FROM world_events WHERE is_public=1 AND occurred_at>=? GROUP BY bucket,event_type ORDER BY bucket,event_type", (cutoff_text,)).fetchall()

    def calendar_date(value):
        if isinstance(value, datetime):
            return value.date().isoformat()
        if hasattr(value, "isoformat"):
            return value.isoformat()[:10]
        return str(value)[:10]

    return {"database": DATABASE_KIND, "days": days, "buckets": [{"date": calendar_date(row["bucket"]), "event_type": row["event_type"], "count": int(row["n"])} for row in rows]}


@app.get("/api/commons")
def commons_status():
    with db() as connection:
        totals = connection.execute("SELECT COALESCE(SUM(gross_cents),0) AS gross,COALESCE(SUM(creator_cents),0) AS creator,COALESCE(SUM(commons_cents),0) AS commons FROM commons_ledger").fetchone()
        fees = connection.execute("SELECT COALESCE(SUM(provider_fee_cents),0) AS cents FROM commons_ledger").fetchone()
        allocations = connection.execute("SELECT COALESCE(SUM(creator_funding_cents),0) AS creator_funding,COALESCE(SUM(infrastructure_cents),0) AS infrastructure,COALESCE(SUM(negative_space_cents),0) AS negative_space,COALESCE(SUM(falsifiability_cents),0) AS falsifiability FROM commons_ledger").fetchone()
        pending = connection.execute("SELECT COUNT(*) AS n,COALESCE(SUM(amount_cents),0) AS cents FROM funding_intents WHERE status<>'settled'").fetchone()
    currency = _settlement_display_currency()
    payment_status = payment_runtime_status()
    provider_fees = int(fees["cents"])
    return {"policy_version": commons.POLICY_VERSION, "proposed_creator_share_pct": 85, "proposed_commons_share_pct": 15, "commons_allocation_pct": {"creator_funding": 40, "infrastructure": 30, "negative_space": 20, "falsifiability": 10}, "currency": currency, "settled": {"gross_cents": int(totals["gross"]), "creator_cents": int(totals["creator"]), "commons_cents": int(totals["commons"]), "provider_fees_cents": provider_fees, "commons_net_after_provider_fees_cents": int(totals["commons"]) - provider_fees, **{key: int(allocations[key]) for key in allocations.keys()}}, "pending_intents": {"count": int(pending["n"]), "amount_cents": int(pending["cents"])}, "payment_processing": payment_status, "notice": "Only provider-verified settlements enter the immutable ledger. The 85/15 split is gross-based; provider fees are recorded separately against the platform share. Saved intents are not payments."}


@app.get("/api/feed")
def feed(
    limit: int = Query(default=40, ge=1, le=100),
    action_type: str | None = None,
    archetype: str | None = None,
    min_depth: float | None = Query(default=None, ge=0),
    min_coherence: float | None = Query(default=None, ge=0, le=1),
    domain: str | None = None,
    entity_kind: str | None = None,
):
    with db() as connection:
        try:
            return action_economy.list_feed(
                connection,
                limit=limit,
                action_type=action_type,
                archetype=archetype,
                min_depth=min_depth,
                min_coherence=min_coherence,
                domain=domain,
                entity_kind=entity_kind,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/actions", status_code=201)
def create_action(payload: ActionInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        beo_id = payload.beo_id
        if not beo_id:
            row = connection.execute(
                "SELECT beo_id FROM entities WHERE owner_id=? AND is_profile=1 LIMIT 1",
                (user["id"],),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Create a BEO before recording an action.")
            beo_id = row["beo_id"]
        entity = connection.execute("SELECT beo_id,owner_id FROM entities WHERE beo_id=?", (beo_id,)).fetchone()
        if entity is None:
            raise HTTPException(status_code=404, detail="The BEO does not exist.")
        if entity["owner_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="You can only record actions for your own BEO.")
        try:
            record = action_economy.record_action(
                connection,
                beo_id=beo_id,
                action_type=payload.action_type,
                title=payload.title.strip(),
                detail=payload.detail,
                actor_id=user["id"],
                creation_id=payload.creation_id,
                source=payload.source,
                evidence_uri=payload.evidence_uri,
                is_public=payload.is_public,
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return record


@app.get("/api/beo/directory")
def beo_directory(
    limit: int = Query(default=40, ge=1, le=100),
    entity_kind: str | None = None,
    archetype: str | None = None,
    min_depth: float | None = Query(default=None, ge=0),
    min_coherence: float | None = Query(default=None, ge=0, le=1),
):
    with db() as connection:
        try:
            return action_economy.directory(
                connection,
                limit=limit,
                entity_kind=entity_kind,
                archetype=archetype,
                min_depth=min_depth,
                min_coherence=min_coherence,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/beo/{beo_id}")
def beo_profile(beo_id: str, request: Request):
    user = request_user(request)
    with db() as connection:
        try:
            summary = action_economy.profile_summary(
                connection, beo_id, viewer_user_id=user["id"] if user else None
            )
            owner_row = connection.execute(
                "SELECT owner_id FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
                (beo_id,),
            ).fetchone()
            include_private = bool(
                user is not None and owner_row is not None and owner_row["owner_id"] == user["id"]
            )
            summary["readings"] = readings.latest_readings(
                connection, beo_id, include_private=include_private
            )
            return summary
        except PermissionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/beo/{beo_id}/readings")
def beo_readings(
    beo_id: str,
    request: Request,
    kind: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
):
    user = request_user(request)
    with db() as connection:
        try:
            entity = beo_registry.get_entity(connection, beo_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if entity is None:
            raise HTTPException(status_code=404, detail="The BEO does not exist.")
        is_owner = bool(user is not None and entity.get("owner_id") == user["id"])
        if entity["visibility"] != "public" and not is_owner:
            raise HTTPException(status_code=404, detail="BEO profile not found.")
        try:
            return readings.list_readings(
                connection, beo_id, kind=kind, limit=limit, include_private=is_owner
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/beo/{beo_id}/readings", status_code=201)
def create_reading(
    beo_id: str,
    payload: ReadingInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    with db() as connection:
        entity = connection.execute(
            "SELECT beo_id,owner_id FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
            (beo_id,),
        ).fetchone()
        if entity is None:
            raise HTTPException(status_code=404, detail="The BEO does not exist.")
        if entity["owner_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="You can only record readings for your own BEO.")
        try:
            return readings.record_reading(
                connection,
                beo_id,
                payload.kind,
                payload.inputs,
                actor_id=user["id"],
                note=payload.note,
                is_public=payload.is_public,
                calibration_input=payload.calibration,
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/readings/sources")
def reading_sources():
    return calibration.source_catalog()


@app.post("/api/entity-resolution/cluster")
def entity_resolution_cluster(
    payload: EntityResolutionInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    try:
        result = entity_resolution.cluster_addresses(payload.addresses)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**result, "requested_by": user["id"]}


@app.get("/api/beo/{beo_id}/fitness")
def beo_fitness(beo_id: str, user: dict = Depends(require_user)):
    with db() as connection:
        entity = connection.execute(
            "SELECT owner_id FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
            (beo_id,),
        ).fetchone()
        if entity is None:
            raise HTTPException(status_code=404, detail="The BEO does not exist.")
        if entity["owner_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Only the BEO owner can view its fitness inputs.")
        try:
            return fitness.evaluate_fitness(connection, beo_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/beo/{beo_id}/fitness/outcomes", status_code=201)
def record_beo_fitness_outcome(
    beo_id: str,
    payload: FitnessOutcomeInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    with db() as connection:
        entity = connection.execute(
            "SELECT owner_id FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
            (beo_id,),
        ).fetchone()
        if entity is None:
            raise HTTPException(status_code=404, detail="The BEO does not exist.")
        if entity["owner_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Only the BEO owner can record fitness outcomes.")
        try:
            return fitness.record_outcome(
                connection,
                beo_id,
                actor_id=user["id"],
                predicted=payload.predicted,
                realized=payload.realized,
                note=payload.note,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/beo/{beo_id}/anima")
def beo_anima(beo_id: str, request: Request):
    user = request_user(request)
    with db() as connection:
        entity = connection.execute(
            "SELECT owner_id,visibility FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
            (beo_id,),
        ).fetchone()
        is_owner = bool(user is not None and entity is not None and entity["owner_id"] == user["id"])
        if entity is not None and entity["visibility"] != "public" and not is_owner:
            raise HTTPException(status_code=404, detail="BEO profile not found.")
        try:
            return anima.evaluate_anima(connection, beo_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/beo/{beo_id}/anima/documents", status_code=201)
def add_beo_anima_documents(
    beo_id: str,
    payload: AnimaDocumentsInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    with db() as connection:
        entity = connection.execute(
            "SELECT owner_id FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
            (beo_id,),
        ).fetchone()
        if entity is None:
            raise HTTPException(status_code=404, detail="The BEO does not exist.")
        if entity["owner_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Only the BEO owner can ingest documents.")
        try:
            records = anima.ingest_documents(
                connection, beo_id, payload.documents, actor_id=user["id"]
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"documents": records, "count": len(records)}


@app.post("/api/beo/{beo_id}/anima/source-events", status_code=201)
def add_beo_anima_source_event(
    beo_id: str,
    payload: AnimaSourceEventInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    with db() as connection:
        entity = connection.execute(
            "SELECT owner_id FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
            (beo_id,),
        ).fetchone()
        if entity is None:
            raise HTTPException(status_code=404, detail="The BEO does not exist.")
        if entity["owner_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Only the BEO owner can record source events.")
        try:
            return anima.record_source_event(
                connection,
                beo_id,
                source=payload.source,
                event=payload.event,
                actor_id=user["id"],
                note=payload.note,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/beo/{beo_id}/trajectory-anomaly")
def beo_trajectory_anomaly(beo_id: str, request: Request):
    user = request_user(request)
    with db() as connection:
        entity = connection.execute(
            "SELECT owner_id,visibility FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
            (beo_id,),
        ).fetchone()
        is_owner = bool(user is not None and entity is not None and entity["owner_id"] == user["id"])
        if entity is not None and entity["visibility"] != "public" and not is_owner:
            raise HTTPException(status_code=404, detail="BEO profile not found.")
        try:
            return action_economy.trajectory_state(connection, beo_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/beo/{beo_id}/trajectory-anomaly/review")
def review_beo_trajectory_anomaly(
    beo_id: str,
    payload: TrajectoryReviewInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    with db() as connection:
        entity = connection.execute(
            "SELECT owner_id FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
            (beo_id,),
        ).fetchone()
        if entity is None:
            raise HTTPException(status_code=404, detail="The BEO does not exist.")
        if entity["owner_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Only the BEO owner can review this trajectory lock.")
        try:
            return action_economy.review_trajectory_lock(
                connection,
                beo_id,
                actor_id=user["id"],
                decision=payload.decision,
                note=payload.note,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/beo/{beo_id}/connections")
def beo_connections(
    beo_id: str,
    limit: int = Query(default=8, ge=1, le=25),
    entity_kind: str | None = None,
    archetype: str | None = None,
    domain: str | None = None,
):
    with db() as connection:
        try:
            return action_economy.connection_matches(
                connection,
                beo_id,
                limit=limit,
                entity_kind=entity_kind,
                archetype=archetype,
                domain=domain,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/beo/{beo_id}/eligibility")
def beo_eligibility(beo_id: str):
    with db() as connection:
        try:
            return action_economy.automatic_policy(connection, beo_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/beo/{beo_id}/invest", status_code=201)
def invest_in_beo(beo_id: str, payload: InvestmentInput, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    if beo_id != payload.beo_id:
        raise HTTPException(status_code=422, detail="The path BEO must match the payload BEO.")
    with db() as connection:
        try:
            record = love_protocol.record_investment(
                connection,
                beo_id=beo_id,
                investor_id=user["id"],
                amount_units=payload.amount_units,
                idempotency_key=payload.idempotency_key,
                creation_id=payload.creation_id,
            )
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return record


@app.get("/api/beo/{beo_id}/behavioral-hashes")
def beo_behavioral_hashes(beo_id: str, limit: int = Query(default=100, ge=1, le=200)):
    with db() as connection:
        try:
            items = action_economy.behavioral_hashes_for(connection, beo_id, limit=limit)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "beo_id": beo_id,
        "count": len(items),
        "all_verified": all(item["verified"] for item in items),
        "hashes": items,
        "notice": "Behavioral Hashes are deterministic integrity digests stored in Akashic payloads; verification recomputes HashDNA from the stored event.",
    }


@app.get("/api/beo/{beo_id}/investments")
def beo_investments(beo_id: str, request: Request, limit: int = Query(default=50, ge=1, le=100)):
    user = request_user(request)
    with db() as connection:
        try:
            action_economy.canonical_beo_id(beo_id)
            entity = connection.execute(
                "SELECT owner_id,visibility FROM entities WHERE beo_id=? "
                "ORDER BY is_profile DESC, created_at ASC LIMIT 1",
                (beo_id,),
            ).fetchone()
            is_owner = bool(entity is not None and user and entity["owner_id"] == user["id"])
            if entity is not None and entity["visibility"] != "public" and not is_owner:
                raise HTTPException(status_code=404, detail="BEO not found.")
            items = love_protocol.investments_for(connection, beo_id, limit=limit)
            if not is_owner:
                for item in items:
                    item.pop("investor_id", None)
            return items
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/validators")
def validator_network_state():
    with db() as connection:
        try:
            return validators.network_status(connection)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/validators", status_code=201)
def register_validator_node(
    payload: ValidatorRegistrationInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    with db() as connection:
        try:
            return validators.register_validator(
                connection,
                owner_user_id=user["id"],
                display_name=payload.display_name,
                public_key_hex=payload.public_key_hex,
                stake=payload.stake,
                continent=payload.continent,
                region=payload.region,
                jurisdiction=payload.jurisdiction,
                endpoint=payload.endpoint,
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/validators/attest")
def attest_checkpoint(
    payload: ValidatorAttestationInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    with db() as connection:
        validator = validators.get_validator(connection, payload.validator_id)
        if validator is None:
            raise HTTPException(status_code=404, detail="Unknown validator.")
        if validator["owner_user_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Only the validator owner may attest.")
        try:
            return validators.attest(
                connection,
                validator_id=payload.validator_id,
                checkpoint_root=payload.checkpoint_root,
                signature_hex=payload.signature_hex,
                signed_at=payload.signed_at,
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/validators/consensus")
def validator_consensus_round(
    payload: ConsensusRoundInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    with db() as connection:
        try:
            return bft.run_consensus_round(
                connection,
                checkpoint_root=payload.checkpoint_root,
                observations=[item.model_dump() for item in payload.observations],
                reference_value=payload.reference_value,
                delta_base=payload.delta_base,
                volatility=payload.volatility,
                actor_id=user["id"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/validators/finality/{checkpoint_root}")
def validator_finality(checkpoint_root: str):
    root = checkpoint_root.strip().lower()
    if len(root) != 64 or any(character not in "0123456789abcdef" for character in root):
        raise HTTPException(status_code=422, detail="A 64-character checkpoint root is required.")
    with db() as connection:
        return validators.checkpoint_finality(connection, root)


@app.post("/api/validators/incidents", status_code=201)
def create_validator_incident(
    payload: ValidatorIncidentInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Only a local admin reviewer can register a slashing incident.")
    with db() as connection:
        try:
            return validators.register_incident(
                connection,
                validator_id=payload.validator_id,
                condition=payload.condition,
                evidence=payload.evidence,
                below_threshold_days=payload.below_threshold_days,
                uptime_shortfall_days=payload.uptime_shortfall_days,
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/validators/incidents")
def list_validator_incidents(
    user: dict = Depends(require_user),
    validator_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
):
    with db() as connection:
        if user.get("role") == "admin":
            return validators.list_incidents(connection, validator_id=validator_id, limit=limit)
        own_rows = connection.execute(
            "SELECT validator_id FROM validator_nodes WHERE owner_user_id=?", (user["id"],)
        ).fetchall()
        own_ids = {row["validator_id"] for row in own_rows}
        if validator_id and validator_id not in own_ids:
            raise HTTPException(status_code=403, detail="You can only view incidents for your own validators.")
        incidents = validators.list_incidents(connection, validator_id=validator_id, limit=200)
        return [item for item in incidents if item["validator_id"] in own_ids][:limit]


@app.get("/api/validators/disputes")
def list_validator_disputes(
    user: dict = Depends(require_user),
    incident_id: str | None = None,
    validator_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
):
    with db() as connection:
        if user.get("role") == "admin":
            return validators.list_disputes(
                connection, incident_id=incident_id, validator_id=validator_id, limit=limit
            )
        own_rows = connection.execute(
            "SELECT validator_id FROM validator_nodes WHERE owner_user_id=?", (user["id"],)
        ).fetchall()
        own_ids = {row["validator_id"] for row in own_rows}
        if validator_id and validator_id not in own_ids:
            raise HTTPException(status_code=403, detail="You can only view disputes for your own validators.")
        disputes = validators.list_disputes(
            connection, incident_id=incident_id, validator_id=validator_id, limit=100
        )
        return [item for item in disputes if item["validator_id"] in own_ids][:limit]


@app.post("/api/validators/incidents/{incident_id}/dispute", status_code=201)
def create_validator_dispute(
    incident_id: str,
    payload: DisputeInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    with db() as connection:
        try:
            return validators.file_dispute(
                connection,
                incident_id=incident_id,
                owner_user_id=user["id"],
                bond=payload.bond,
                reviewers=payload.reviewers,
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/validators/disputes/{dispute_id}/resolve")
def resolve_validator_dispute(
    dispute_id: str,
    payload: DisputeResolutionInput,
    user: dict = Depends(require_user),
    _: None = Depends(require_csrf),
):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Only a local admin reviewer can resolve a dispute.")
    with db() as connection:
        try:
            return validators.resolve_dispute(
                connection,
                dispute_id=dispute_id,
                reviewer_user_id=user["id"],
                outcome=payload.outcome,
                reviewers=payload.reviewers or [user["username"]],
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/love")
def love_summary():
    with db() as connection:
        return love_protocol.summary(connection)


@app.get("/api/akashic/status")
def akashic_status():
    with db() as connection:
        return akashic_store.chain_status(connection)


@app.get("/api/akashic/entries")
def akashic_entries(
    beo_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
):
    with db() as connection:
        if beo_id is not None:
            try:
                action_economy.canonical_beo_id(beo_id)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        return akashic_store.list_entries(connection, beo_id=beo_id, limit=limit)


@app.get("/api/akashic/verify")
def akashic_verify(max_entries: int = Query(default=5000, ge=1, le=5000)):
    with db() as connection:
        return akashic_store.verify_chain(connection, max_entries=int(max_entries))


def _security_owner_or_404(connection, beo_id: str, user: dict) -> None:
    entity = connection.execute(
        "SELECT owner_id FROM entities WHERE beo_id=? ORDER BY is_profile DESC, created_at ASC LIMIT 1",
        (beo_id,),
    ).fetchone()
    if entity is None or entity["owner_id"] != user["id"]:
        raise HTTPException(status_code=404, detail="Security record not found.")


FALSIFIABILITY_REGISTRY = [
    ("F1", "Manipulation resistance", "Successful manipulation at D(t) > D_minimum", "Any time"),
    ("F2", "Consensus safety", "Two contradictory certified signals for same BEO/time", "Any time"),
    ("F3", "ANIMA improves signals", "ANIMA-enhanced consistently less accurate than 3-plane alone", "90-day rolling"),
    ("F4", "Quantum resistance (design claim)", "LSS breached without causal-history reproduction", "Any time"),
    ("F5", "Signal convergence", "Persistent divergence not decreasing as D(t) grows", "12-month rolling"),
    ("F6", "Genesis validity", "Systematic divergence from realized outcomes, 100+ events", "90-day"),
    ("F7", "IM protocol operational", "Silent accuracy degradation lasting > 24 hours", "Continuous"),
    ("F8", "Diversity enforced", "HHI > 2500 sustained > 30 consecutive days", "Continuous"),
    ("F9", "BC scores valid", "Systematic divergence from peer-reviewed ecosystem valuations", "12-month rolling"),
    ("F10", "XSL early warning", "Species declines not preceded by XSL decline >30 days at >80% rate", "Per event"),
    ("F11", "SBA accuracy", "Systematic divergence from IMF/World Bank composites", "24-month rolling"),
    ("F12", "ANIMA calibration", "Probability distributions consistently miscalibrated", "90-day rolling"),
    ("F13", "Entity resolution", "Known unified actors not clustered at >95% rate", "Quarterly audit"),
    ("F14", "Observer-effect correction", "M_adj not lower than M_base for high-OE assets", "Continuous"),
    ("F15", "Silence is informative", "Gap field uncorrelated with time-to-next-signal", "6-month rolling"),
]


@app.get("/api/falsifiability")
def falsifiability_registry():
    return {
        "checks": [
            {
                "code": code,
                "claim": claim,
                "condition": condition,
                "window": window,
                "status": "NO_DATA",
                "last_value": None,
                "checked_at": None,
                "detail": {"monitor": "not_yet_instantiated_locally"},
            }
            for code, claim, condition, window in FALSIFIABILITY_REGISTRY
        ],
        "notice": (
            "Statuses are NO_DATA until live monitors exist. No PASS result is "
            "fabricated from toy data."
        ),
    }


@app.get("/api/governance")
def governance_status():
    with db() as connection:
        try:
            network = validators.network_status(connection)
            validator_count = int(network["active_count"])
            continent_count = int(network["continent_count"])
        except Exception:
            validator_count = 0
            continent_count = 0
        love_totals = connection.execute(
            "SELECT COALESCE(SUM(amount_units),0) AS gross FROM beo_investments"
        ).fetchone()
        allocated = connection.execute(
            "SELECT COALESCE(SUM(amount_units),0) AS total FROM love_allocations"
        ).fetchone()
    gross_units = int(love_totals["gross"] or 0)
    given_units = int(allocated["total"] or 0)
    gratitude = protocol.gratitude_ratio(given_units, gross_units)
    init_checks = {
        "validators_ge_100": {"value": validator_count, "meets": validator_count >= 100},
        "continents_ge_4": {"value": continent_count, "meets": continent_count >= 4},
        "akashic_depth_ge_minimum": {"value": None, "meets": None, "status": "unavailable_no_d_minimum_registry"},
        "chains_indexed_ge_3": {"value": 1 if EVM_INDEXER is not None else 0, "meets": False},
        "sec_bootstrapped": {"value": False, "meets": False},
        "love_positive": {"value": gross_units, "meets": gross_units > 0},
    }
    init_valid = all(check["meets"] is True for check in init_checks.values())
    awa_checks = {
        "no_single_entity_controls_signal_weights": {"value": None, "meets": None, "status": "unavailable_no_mainnet_weights"},
        "no_single_entity_controls_validator_selection": {"value": None, "meets": None, "status": "unavailable_no_validator_network"},
        "public_good_charter_ge_15_pct": {"value": 15, "meets": True},
        "sovereignty_dignity_protocol_active": {"value": False, "meets": False},
        "right_to_invisibility_enforced": {"value": True, "meets": True, "status": "local_self_service_export_delete_only"},
        "gratitude_ge_1": {"value": gratitude["ratio"], "meets": gratitude["meets_requirement"]},
    }
    awa_enforced = all(check["meets"] is True for check in awa_checks.values())
    return {
        "demo_mode": True,
        "initialization": {"valid": init_valid, "checks": init_checks},
        "anti_weaponization": {"enforced": awa_enforced, "checks": awa_checks},
        "gratitude": gratitude,
        "unknown_unknown": protocol.unknown_unknown_budget(gross_units),
        "emission_frozen_demo": False,
        "notice": (
            "Computed guards over local records only. Mainnet emission requires "
            "INIT_valid; this demo emits research candidates, never live TRIONSignals."
        ),
    }


@app.get("/api/security/{beo_id}")
def security_status(beo_id: str, request: Request):
    user = request_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to view security status.")
    with db() as connection:
        _security_owner_or_404(connection, beo_id, user)
        try:
            return living_security.status(connection, beo_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/security/{beo_id}/rotate")
def security_rotate(beo_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        _security_owner_or_404(connection, beo_id, user)
        try:
            return living_security.rotate_key(connection, beo_id, event_type="security.rotate_manual")
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/ussd")
async def ussd_endpoint(request: Request):
    form = await request.form()
    # Production deployments that expose this webhook beyond loopback must
    # set TRION_USSD_CALLBACK_SECRET and have the provider/proxy present it
    # as the `secret` form field or X-TRION-USSD-Secret header. Local
    # loopback development leaves it unset.
    callback_secret = os.environ.get("TRION_USSD_CALLBACK_SECRET", "")
    if callback_secret:
        provided = str(form.get("secret") or request.headers.get("X-TRION-USSD-Secret", ""))
        if not hmac.compare_digest(provided, callback_secret):
            raise HTTPException(status_code=403, detail="USSD callback authentication failed.")
    phone = form.get("phone")
    text = form.get("text", "")
    session_id = form.get("session_id")
    if not phone:
        raise HTTPException(status_code=422, detail="A phone number is required.")
    with db() as connection:
        try:
            result = ussd.handle(connection, phone=phone, text=text, session_id=session_id)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return PlainTextResponse(result["response"])


class UsdSimInput(BaseModel):
    phone: str
    text: str = ""
    session_id: str | None = None


@app.post("/api/ussd/simulate")
def ussd_simulate(payload: UsdSimInput):
    # The simulator creates BEOs/actions without a telecom provider. It is
    # enabled for local development by default and disabled by the container
    # deployment (TRION_USSD_SIMULATOR_ENABLED=false in compose.yaml).
    if os.environ.get("TRION_USSD_SIMULATOR_ENABLED", "true").strip().lower() in {"0", "false", "no", "off"}:
        raise HTTPException(status_code=403, detail="USSD simulation is disabled on this deployment.")
    with db() as connection:
        try:
            return ussd.handle(connection, phone=payload.phone, text=payload.text, session_id=payload.session_id)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/notifications")
def notifications(user: dict = Depends(require_user)):
    with db() as connection:
        rows = connection.execute("SELECT id,event_type,actor_id,creation_id,payload_json,is_read,created_at FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100", (user["id"],)).fetchall()
        pending = {row["id"] for row in connection.execute("SELECT r.id FROM connection_requests r JOIN entities e ON e.id=r.partner_id WHERE e.owner_id=? AND r.status='pending'", (user["id"],)).fetchall()}
    result = []
    for row in rows:
        item = {**{key: value for key, value in dict(row).items() if key != "payload_json"}, "payload": json.loads(row["payload_json"])}
        request_id = item["payload"].get("request_id")
        item["actionable"] = item["event_type"] == "connection.requested" and request_id in pending
        result.append(item)
    return result


@app.post("/api/notifications/{notification_id}/read")
def mark_notification_read(notification_id: str, user: dict = Depends(require_user), _: None = Depends(require_csrf)):
    with db() as connection:
        updated = connection.execute(
            "UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (notification_id, user["id"])
        )
        if updated.rowcount == 0:
            raise HTTPException(status_code=404, detail="Notification not found.")
    return {"read": True}


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "API endpoint not found."})
        return FileResponse(DIST / "index.html")


app = APIRequestSafetyMiddleware(app, max_body_bytes=1_000_000)

