"""Bounded, finalized EVM block and contract-log ingestion.

The indexer is deliberately opt-in. It stores canonical chain observations for
configured contract addresses; it does not derive identity, credibility,
witness counts, formula results, or other product decisions from chain data.
"""

from __future__ import annotations

import json
import hashlib
import ipaddress
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import text

from . import database


_HEX_QUANTITY = re.compile(r"^0x[0-9a-fA-F]+$")
_HEX_32 = re.compile(r"^0x[0-9a-fA-F]{64}$")
_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")
_MAX_RPC_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_LOGS_PER_RANGE = 20_000


class IndexerError(RuntimeError):
    """An RPC or chain consistency failure with a safe, non-secret error code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class ConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class EVMConfig:
    rpc_url: str
    chain_id: int
    addresses: tuple[str, ...]
    start_block: int
    finality_tag: str = "finalized"
    poll_seconds: int = 15
    block_range: int = 50
    max_reorg_depth: int = 64
    timeout_seconds: float = 10.0


def _parse_uint(value: str, name: str) -> int:
    try:
        result = int(value, 16 if value.lower().startswith("0x") else 10)
    except (TypeError, ValueError) as error:
        raise ConfigurationError(f"{name} must be an unsigned integer.") from error
    if result < 0 or result > 9_223_372_036_854_775_807:
        raise ConfigurationError(f"{name} must fit a nonnegative signed 64-bit integer.")
    return result


def config_from_env(environ: dict[str, str] | None = None) -> EVMConfig | None:
    env = os.environ if environ is None else environ
    raw_url = env.get("TRION_EVM_RPC_URL", "").strip()
    if not raw_url:
        return None
    parsed = urlsplit(raw_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ConfigurationError("TRION_EVM_RPC_URL must be an HTTP(S) endpoint without embedded credentials.")
    if len(raw_url) > 2048:
        raise ConfigurationError("TRION_EVM_RPC_URL is too long.")
    if parsed.scheme == "http":
        host = (parsed.hostname or "").lower()
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host == "localhost"
        if not loopback:
            raise ConfigurationError("Remote EVM RPC endpoints must use HTTPS.")

    chain_id_raw = env.get("TRION_EVM_CHAIN_ID", "").strip()
    address_values = [item.strip().lower() for item in env.get("TRION_EVM_ADDRESSES", "").split(",") if item.strip()]
    if not chain_id_raw or not address_values:
        raise ConfigurationError("TRION_EVM_CHAIN_ID and TRION_EVM_ADDRESSES are required when an RPC endpoint is configured.")
    if len(address_values) > 100 or any(not _ADDRESS.fullmatch(item) for item in address_values):
        raise ConfigurationError("TRION_EVM_ADDRESSES must contain up to 100 valid 20-byte addresses.")
    if len(set(address_values)) != len(address_values):
        raise ConfigurationError("TRION_EVM_ADDRESSES contains duplicates.")

    finality_tag = env.get("TRION_EVM_FINALITY_TAG", "finalized").strip().lower()
    if finality_tag not in {"safe", "finalized"}:
        raise ConfigurationError("TRION_EVM_FINALITY_TAG must be safe or finalized.")
    poll_seconds = _parse_uint(env.get("TRION_EVM_POLL_SECONDS", "15"), "TRION_EVM_POLL_SECONDS")
    block_range = _parse_uint(env.get("TRION_EVM_BLOCK_RANGE", "50"), "TRION_EVM_BLOCK_RANGE")
    max_reorg_depth = _parse_uint(env.get("TRION_EVM_MAX_REORG_DEPTH", "64"), "TRION_EVM_MAX_REORG_DEPTH")
    try:
        timeout_seconds = float(env.get("TRION_EVM_RPC_TIMEOUT_SECONDS", "10"))
    except ValueError as error:
        raise ConfigurationError("TRION_EVM_RPC_TIMEOUT_SECONDS must be numeric.") from error
    if not 5 <= poll_seconds <= 3600 or not 1 <= block_range <= 500 or not 1 <= max_reorg_depth <= 2048:
        raise ConfigurationError("EVM polling, range, or reorg-depth setting is outside its allowed bounds.")
    if not 1 <= timeout_seconds <= 60:
        raise ConfigurationError("TRION_EVM_RPC_TIMEOUT_SECONDS must be between 1 and 60.")

    chain_id = _parse_uint(chain_id_raw, "TRION_EVM_CHAIN_ID")
    if chain_id == 0:
        raise ConfigurationError("TRION_EVM_CHAIN_ID must be greater than zero.")
    return EVMConfig(
        rpc_url=raw_url,
        chain_id=chain_id,
        addresses=tuple(address_values),
        start_block=_parse_uint(env.get("TRION_EVM_START_BLOCK", "0"), "TRION_EVM_START_BLOCK"),
        finality_tag=finality_tag,
        poll_seconds=poll_seconds,
        block_range=block_range,
        max_reorg_depth=max_reorg_depth,
        timeout_seconds=timeout_seconds,
    )


class JSONRPCClient:
    """Small standard-library JSON-RPC client with strict bounds and redaction."""

    def __init__(self, url: str, timeout_seconds: float = 10.0):
        self._url = url
        self._timeout = timeout_seconds
        self._request_id = 0
        self._opener = urllib.request.build_opener(_NoRedirectHandler())

    def call(self, method: str, params: list[Any]) -> Any:
        self._request_id = self._request_id + 1 if self._request_id < 2_000_000_000 else 1
        payload = json.dumps({"jsonrpc": "2.0", "id": self._request_id, "method": method, "params": params}).encode("utf-8")
        request = urllib.request.Request(
            self._url,
            data=payload,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                raw = response.read(_MAX_RPC_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as error:
            error.close()
            raise IndexerError("rpc_rejected") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise IndexerError("rpc_unavailable") from error
        if len(raw) > _MAX_RPC_RESPONSE_BYTES:
            raise IndexerError("rpc_response_too_large")
        try:
            result = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise IndexerError("rpc_invalid_response") from error
        if not isinstance(result, dict) or result.get("id") != self._request_id:
            raise IndexerError("rpc_invalid_response")
        if result.get("error") is not None:
            error = result["error"]
            message = str(error.get("message", "")).lower() if isinstance(error, dict) else ""
            is_finality_query = (
                method == "eth_getBlockByNumber"
                and bool(params)
                and isinstance(params[0], str)
                and params[0] in {"safe", "finalized"}
            )
            code = "provider_finality_unsupported" if is_finality_query or (
                method == "eth_getBlockByNumber" and any(word in message for word in ("safe", "finalized", "unsupported"))
            ) else "rpc_rejected"
            raise IndexerError(code)
        if "result" not in result:
            raise IndexerError("rpc_invalid_response")
        return result["result"]


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Do not forward provider tokens or RPC payloads to redirected hosts."""

    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def _quantity(value: Any, field: str) -> int:
    if not isinstance(value, str) or not _HEX_QUANTITY.fullmatch(value):
        raise IndexerError("rpc_invalid_response")
    result = int(value, 16)
    if result > 9_223_372_036_854_775_807:
        raise IndexerError("rpc_invalid_response")
    return result


def _fixed_hex(value: Any, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise IndexerError("rpc_invalid_response")
    return value.lower()


def _timestamp(value: Any) -> datetime:
    seconds = _quantity(value, "timestamp")
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError) as error:
        raise IndexerError("rpc_invalid_response") from error


def _db_timestamp(value: datetime) -> datetime | str:
    return value if database.IS_TIMESCALE else value.isoformat()


def _block(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise IndexerError("rpc_invalid_response")
    return {
        "number": _quantity(value.get("number"), "number"),
        "hash": _fixed_hex(value.get("hash"), _HEX_32),
        "parent_hash": _fixed_hex(value.get("parentHash"), _HEX_32),
        "timestamp": _timestamp(value.get("timestamp")),
    }


class EVMIndexer:
    def __init__(self, config: EVMConfig, rpc: JSONRPCClient | None = None):
        self.config = config
        self.rpc = rpc or JSONRPCClient(config.rpc_url, config.timeout_seconds)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._leader_connection = None
        self._leader_pid: int | None = None
        self._runtime: dict[str, Any] = {"status": "starting", "last_error_code": None}

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="trion-evm-indexer", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 15.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(timeout, self.config.timeout_seconds + 2.0))

    def _run(self) -> None:
        if not database.IS_TIMESCALE or database.ENGINE is None:
            self._set_status("disabled", "timescale_required")
            return
        try:
            while not self._stop.is_set():
                if not self._try_acquire_leader_lock():
                    self._set_status("standby", None)
                    self._stop.wait(self.config.poll_seconds)
                    continue
                try:
                    self.sync_once()
                except IndexerError as error:
                    if self._stop.is_set() or error.code == "shutdown_requested":
                        break
                    self._set_status("degraded", error.code)
                    self._persist_error(error.code)
                except Exception:
                    # Never log provider URLs, exception bodies, or request payloads.
                    self._set_status("degraded", "internal_error")
                    self._persist_error("internal_error")
                self._stop.wait(self.config.poll_seconds)
        finally:
            if self._leader_connection is not None:
                try:
                    self._leader_connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": self._advisory_key()})
                except Exception:
                    pass
                self._leader_connection.close()
                self._leader_connection = None
                self._leader_pid = None

    def _try_acquire_leader_lock(self) -> bool:
        if self._leader_connection is not None:
            try:
                current_pid = int(self._leader_connection.execute(text("SELECT pg_backend_pid()")).scalar_one())
                if current_pid == self._leader_pid:
                    return True
            except Exception:
                pass
            self._leader_connection.close()
            self._leader_connection = None
            self._leader_pid = None
        try:
            self._leader_connection = database.ENGINE.connect().execution_options(isolation_level="AUTOCOMMIT")
            acquired = self._leader_connection.execute(
                text("SELECT pg_try_advisory_lock(:key)"),
                {"key": self._advisory_key()},
            ).scalar_one()
            if not acquired:
                self._leader_connection.close()
                self._leader_connection = None
                return False
            self._leader_pid = int(self._leader_connection.execute(text("SELECT pg_backend_pid()")).scalar_one())
            return True
        except Exception:
            if self._leader_connection is not None:
                self._leader_connection.close()
                self._leader_connection = None
            self._set_status("degraded", "database_unavailable")
            self._stop.wait(self.config.poll_seconds)
            return False

    def _advisory_key(self) -> int:
        database_name = database.ENGINE.url.database if database.ENGINE is not None else "unknown"
        material = f"witness-world-evm-indexer:{database_name}:{self.config.chain_id}".encode("utf-8")
        return int.from_bytes(hashlib.sha256(material).digest()[:8], "big", signed=True)

    def sync_once(self) -> dict[str, Any]:
        self._check_stop()
        remote_chain_id = _quantity(self.rpc.call("eth_chainId", []), "chainId")
        self._check_stop()
        if remote_chain_id != self.config.chain_id:
            raise IndexerError("chain_mismatch")
        genesis_rpc = self.rpc.call("eth_getBlockByNumber", ["0x0", False])
        self._check_stop()
        genesis = _block(genesis_rpc)
        if genesis["number"] != 0:
            raise IndexerError("rpc_invalid_response")
        state = self._load_or_create_state(genesis["hash"])
        finalized_rpc = self.rpc.call("eth_getBlockByNumber", [self.config.finality_tag, False])
        self._check_stop()
        if finalized_rpc is None:
            raise IndexerError("provider_finality_unsupported")
        finalized = _block(finalized_rpc)

        next_block = int(state["next_block"])
        last_indexed = next_block - 1
        if last_indexed >= int(state["start_block"]):
            if last_indexed > finalized["number"]:
                raise IndexerError("finality_regression")
            self._repair_reorg(state, last_indexed)
            with database.db() as connection:
                state = connection.execute("SELECT * FROM evm_chain_state WHERE chain_id=?", (self.config.chain_id,)).fetchone()
            next_block = int(state["next_block"])

        if next_block > finalized["number"]:
            self._commit_checkpoint(next_block, finalized["number"], "healthy", None, datetime.now(timezone.utc).isoformat())
            self._set_status("healthy", None)
            return {"status": "healthy", "indexed_to": next_block - 1, "finalized_block": finalized["number"], "logs_added": 0}

        end_block = min(finalized["number"], next_block + self.config.block_range - 1)
        blocks: list[dict[str, Any]] = []
        known_blocks: dict[int, dict[str, Any]] = {}
        previous_hash: str | None = None
        for height in range(next_block, end_block + 1):
            block = _block(self.rpc.call("eth_getBlockByNumber", [hex(height), False]))
            self._check_stop()
            if block["number"] != height or (previous_hash is not None and block["parent_hash"] != previous_hash):
                raise IndexerError("rpc_inconsistent_chain")
            if height == next_block and next_block > int(state["start_block"]):
                parent = self._stored_block(next_block - 1)
                if parent is None or block["parent_hash"] != parent["block_hash"]:
                    raise IndexerError("rpc_inconsistent_chain")
            previous_hash = block["hash"]
            known_blocks[height] = block
            blocks.append(block)

        rpc_logs = self.rpc.call("eth_getLogs", [{"fromBlock": hex(next_block), "toBlock": hex(end_block), "address": list(self.config.addresses)}])
        self._check_stop()
        if not isinstance(rpc_logs, list) or len(rpc_logs) > _MAX_LOGS_PER_RANGE:
            raise IndexerError("rpc_invalid_response")
        logs = [self._validate_log(item, next_block, end_block) for item in rpc_logs]
        known_addresses = set(self.config.addresses)
        if any(item["address"] not in known_addresses for item in logs):
            raise IndexerError("rpc_invalid_response")
        for item in logs:
            block = known_blocks.get(item["block_number"])
            if block is None or item["block_hash"] != block["hash"]:
                raise IndexerError("rpc_inconsistent_chain")
            item["block_timestamp"] = block["timestamp"]

        now = datetime.now(timezone.utc).isoformat()
        with database.db() as connection:
            for block in blocks:
                connection.execute(
                    "INSERT INTO evm_blocks(chain_id,block_number,block_hash,parent_hash,block_timestamp) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(chain_id,block_number) DO UPDATE SET block_hash=excluded.block_hash,parent_hash=excluded.parent_hash,block_timestamp=excluded.block_timestamp",
                    (self.config.chain_id, block["number"], block["hash"], block["parent_hash"], _db_timestamp(block["timestamp"])),
                )
            for item in logs:
                connection.execute(
                    "INSERT INTO evm_logs(chain_id,transaction_hash,log_index,block_timestamp,block_number,block_hash,transaction_index,address,topics_json,data_hex) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(chain_id,transaction_hash,log_index,block_timestamp) "
                    "DO UPDATE SET block_number=excluded.block_number,block_hash=excluded.block_hash,transaction_index=excluded.transaction_index,address=excluded.address,topics_json=excluded.topics_json,data_hex=excluded.data_hex",
                    (
                        self.config.chain_id,
                        item["transaction_hash"],
                        item["log_index"],
                        _db_timestamp(item["block_timestamp"]),
                        item["block_number"],
                        item["block_hash"],
                        item["transaction_index"],
                        item["address"],
                        json.dumps(item["topics"], separators=(",", ":")),
                        item["data_hex"],
                    ),
                )
            connection.execute(
                "UPDATE evm_chain_state SET next_block=?,finalized_block=?,status='healthy',last_success_at=?,last_error_code=NULL,updated_at=? WHERE chain_id=?",
                (end_block + 1, finalized["number"], now, now, self.config.chain_id),
            )
        self._set_status("healthy", None)
        return {"status": "healthy", "indexed_to": end_block, "finalized_block": finalized["number"], "logs_added": len(logs)}

    def _check_stop(self) -> None:
        if self._stop.is_set():
            raise IndexerError("shutdown_requested")

    def _load_or_create_state(self, genesis_hash: str):
        now = datetime.now(timezone.utc).isoformat()
        with database.db() as connection:
            state = connection.execute("SELECT * FROM evm_chain_state WHERE chain_id=?", (self.config.chain_id,)).fetchone()
            if state is None:
                connection.execute(
                    "INSERT INTO evm_chain_state(chain_id,genesis_hash,start_block,next_block,finalized_block,status,updated_at) VALUES(?,?,?,?, -1,'starting',?)",
                    (self.config.chain_id, genesis_hash, self.config.start_block, self.config.start_block, now),
                )
                state = connection.execute("SELECT * FROM evm_chain_state WHERE chain_id=?", (self.config.chain_id,)).fetchone()
            elif state["genesis_hash"] != genesis_hash:
                raise IndexerError("chain_mismatch")
            connection.execute("UPDATE evm_chain_state SET status='syncing',last_error_code=NULL,updated_at=? WHERE chain_id=?", (now, self.config.chain_id))
        return state

    def _stored_block(self, height: int):
        with database.db() as connection:
            return connection.execute("SELECT block_hash,parent_hash FROM evm_blocks WHERE chain_id=? AND block_number=?", (self.config.chain_id, height)).fetchone()

    def _repair_reorg(self, state: Any, last_indexed: int) -> None:
        local_tip = self._stored_block(last_indexed)
        if local_tip is None:
            raise IndexerError("checkpoint_inconsistent")
        remote_tip = _block(self.rpc.call("eth_getBlockByNumber", [hex(last_indexed), False]))
        if remote_tip["hash"] == local_tip["block_hash"]:
            return

        start_block = int(state["start_block"])
        minimum = max(start_block, last_indexed - self.config.max_reorg_depth)
        common_ancestor: int | None = None
        for height in range(last_indexed - 1, minimum - 1, -1):
            if height < start_block:
                break
            local = self._stored_block(height)
            if local is None:
                raise IndexerError("checkpoint_inconsistent")
            remote = _block(self.rpc.call("eth_getBlockByNumber", [hex(height), False]))
            if local["block_hash"] == remote["hash"]:
                common_ancestor = height
                break
        if common_ancestor is None and minimum == start_block:
            # The configured scan origin is the earliest retained checkpoint.
            # If its descendants changed, discard this scan window and rebuild
            # it instead of claiming an unobserved ancestor.
            common_ancestor = start_block - 1
        if common_ancestor is None:
            raise IndexerError("reorg_too_deep")
        now = datetime.now(timezone.utc).isoformat()
        with database.db() as connection:
            connection.execute(
                "INSERT INTO evm_reorgs(id,chain_id,detected_at,orphan_from_block,orphan_to_block,common_ancestor,old_tip_hash,new_tip_hash) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    uuid.uuid4().hex,
                    self.config.chain_id,
                    _db_timestamp(datetime.now(timezone.utc)),
                    common_ancestor + 1,
                    last_indexed,
                    common_ancestor,
                    local_tip["block_hash"],
                    remote_tip["hash"],
                ),
            )
            connection.execute("DELETE FROM evm_logs WHERE chain_id=? AND block_number>?", (self.config.chain_id, common_ancestor))
            connection.execute("DELETE FROM evm_blocks WHERE chain_id=? AND block_number>?", (self.config.chain_id, common_ancestor))
            connection.execute(
                "UPDATE evm_chain_state SET next_block=?,status='reorg_recovered',last_error_code=NULL,updated_at=? WHERE chain_id=?",
                (common_ancestor + 1, now, self.config.chain_id),
            )

    def _validate_log(self, value: Any, from_block: int, to_block: int) -> dict[str, Any]:
        if not isinstance(value, dict) or value.get("removed") is True:
            raise IndexerError("rpc_removed_log")
        block_number = _quantity(value.get("blockNumber"), "blockNumber")
        topics = value.get("topics")
        if not isinstance(topics, list) or len(topics) > 4:
            raise IndexerError("rpc_invalid_response")
        if any(not isinstance(topic, str) or not _HEX_32.fullmatch(topic) for topic in topics):
            raise IndexerError("rpc_invalid_response")
        data_hex = value.get("data")
        if not isinstance(data_hex, str) or not data_hex.startswith("0x") or len(data_hex) % 2 != 0 or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", data_hex):
            raise IndexerError("rpc_invalid_response")
        address = value.get("address")
        if not isinstance(address, str) or not _ADDRESS.fullmatch(address):
            raise IndexerError("rpc_invalid_response")
        if not from_block <= block_number <= to_block:
            raise IndexerError("rpc_invalid_response")
        return {
            "block_number": block_number,
            "block_hash": _fixed_hex(value.get("blockHash"), _HEX_32),
            "transaction_hash": _fixed_hex(value.get("transactionHash"), _HEX_32),
            "transaction_index": _quantity(value.get("transactionIndex"), "transactionIndex"),
            "log_index": _quantity(value.get("logIndex"), "logIndex"),
            "address": address.lower(),
            "topics": [topic.lower() for topic in topics],
            "data_hex": data_hex.lower(),
        }

    def _commit_checkpoint(self, next_block: int, finalized_block: int, status: str, error_code: str | None, success_at: str | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with database.db() as connection:
            connection.execute(
                "UPDATE evm_chain_state SET next_block=?,finalized_block=?,status=?,last_error_code=?,last_success_at=COALESCE(?,last_success_at),updated_at=? WHERE chain_id=?",
                (next_block, finalized_block, status, error_code, success_at, now, self.config.chain_id),
            )

    def _persist_error(self, code: str) -> None:
        try:
            with database.db() as connection:
                connection.execute(
                    "UPDATE evm_chain_state SET status='degraded',last_error_code=?,updated_at=? WHERE chain_id=?",
                    (code, datetime.now(timezone.utc).isoformat(), self.config.chain_id),
                )
        except Exception:
            pass

    def _set_status(self, status: str, code: str | None) -> None:
        with self._lock:
            self._runtime = {"status": status, "last_error_code": code}

    def status(self) -> dict[str, Any]:
        with self._lock:
            runtime = dict(self._runtime)
        with database.db() as connection:
            row = connection.execute("SELECT chain_id,start_block,next_block,finalized_block,status,last_success_at,last_error_code FROM evm_chain_state WHERE chain_id=?", (self.config.chain_id,)).fetchone()
        if row is not None:
            return {
                "enabled": True,
                "chain_id": int(row["chain_id"]),
                "start_block": int(row["start_block"]),
                "indexed_to": int(row["next_block"]) - 1,
                "finalized_block": int(row["finalized_block"]),
                "status": row["status"],
                "last_success_at": row["last_success_at"],
                "last_error_code": row["last_error_code"],
                "configured_addresses": len(self.config.addresses),
                "finality_tag": self.config.finality_tag,
            }
        return {
            "enabled": True,
            "chain_id": self.config.chain_id,
            "status": runtime["status"],
            "last_error_code": runtime["last_error_code"],
            "configured_addresses": len(self.config.addresses),
            "finality_tag": self.config.finality_tag,
        }
