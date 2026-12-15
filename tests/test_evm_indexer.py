import importlib
import json
import os
import tempfile
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class FakeJSONRPC:
    def __init__(self, head=4):
        self.head = head
        self.blocks = {height: self._make_block(height) for height in range(head + 1)}
        self.logs_enabled = True
        self.log_height = head

    @staticmethod
    def _hash(height, salt=0):
        return "0x" + f"{height + salt * 1000:064x}"

    def _make_block(self, height, salt=0):
        return {
            "number": hex(height),
            "hash": self._hash(height, salt),
            "parentHash": self._hash(height - 1) if height else self._hash(0),
            "timestamp": hex(1_700_000_000 + height),
        }

    def replace_block(self, height):
        old = self.blocks[height]
        replacement = self._make_block(height, salt=1)
        replacement["parentHash"] = old["parentHash"]
        self.blocks[height] = replacement

    def call(self, method, params):
        if method == "eth_chainId":
            return "0x539"
        if method == "eth_getBlockByNumber":
            requested = params[0]
            height = self.head if requested in {"safe", "finalized"} else int(requested, 16)
            return self.blocks.get(height)
        if method == "eth_getLogs":
            query = params[0]
            start, end = int(query["fromBlock"], 16), int(query["toBlock"], 16)
            if self.logs_enabled and start <= self.log_height <= end:
                block = self.blocks[self.log_height]
                return [{
                    "address": "0x" + "a" * 40,
                    "blockNumber": hex(self.log_height),
                    "blockHash": block["hash"],
                    "transactionHash": "0x" + "b" * 64,
                    "transactionIndex": "0x0",
                    "logIndex": "0x0",
                    "topics": ["0x" + "c" * 64],
                    "data": "0x1234",
                    "removed": False,
                }]
            return []
        raise AssertionError(f"Unexpected JSON-RPC method: {method}")


class EVMIndexerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-evm-")
        cls.previous_db = os.environ.get("TRION_DB_PATH")
        cls.previous_url = os.environ.pop("TRION_DATABASE_URL", None)
        cls.previous_evm_env = {key: os.environ.pop(key, None) for key in (
            "TRION_EVM_RPC_URL", "TRION_EVM_CHAIN_ID", "TRION_EVM_ADDRESSES",
            "TRION_EVM_START_BLOCK", "TRION_EVM_FINALITY_TAG", "TRION_EVM_POLL_SECONDS",
            "TRION_EVM_BLOCK_RANGE", "TRION_EVM_MAX_REORG_DEPTH", "TRION_EVM_RPC_TIMEOUT_SECONDS",
        )}
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "evm.sqlite3")
        database_module = importlib.reload(importlib.import_module("backend.database"))
        cls.indexer_module = importlib.reload(importlib.import_module("backend.evm_indexer"))
        cls.main_module = importlib.reload(importlib.import_module("backend.main"))
        cls.main_module.initialize_database()
        if os.path.abspath(database_module.DB_PATH) != os.path.abspath(os.environ["TRION_DB_PATH"]):
            raise RuntimeError("EVM indexer tests must use their isolated temporary SQLite database.")

    @classmethod
    def tearDownClass(cls):
        if cls.previous_db is None:
            os.environ.pop("TRION_DB_PATH", None)
        else:
            os.environ["TRION_DB_PATH"] = cls.previous_db
        if cls.previous_url is not None:
            os.environ["TRION_DATABASE_URL"] = cls.previous_url
        for key, value in cls.previous_evm_env.items():
            if value is not None:
                os.environ[key] = value
        cls.temp_dir.cleanup()

    def setUp(self):
        with self.main_module.db() as connection:
            connection.execute("DELETE FROM evm_logs")
            connection.execute("DELETE FROM evm_reorgs")
            connection.execute("DELETE FROM evm_blocks")
            connection.execute("DELETE FROM evm_chain_state")
        self.config = self.indexer_module.EVMConfig(
            rpc_url="https://rpc.example.invalid",
            chain_id=1337,
            addresses=("0x" + "a" * 40,),
            start_block=1,
            block_range=2,
        )

    def test_config_is_opt_in_bounded_and_requires_address_allowlist(self):
        self.assertIsNone(self.indexer_module.config_from_env({}))
        good = {
            "TRION_EVM_RPC_URL": "https://rpc.example.invalid/key",
            "TRION_EVM_CHAIN_ID": "0x539",
            "TRION_EVM_ADDRESSES": "0x" + "A" * 40,
            "TRION_EVM_START_BLOCK": "10",
        }
        config = self.indexer_module.config_from_env(good)
        self.assertEqual(config.chain_id, 1337)
        self.assertEqual(config.addresses, ("0x" + "a" * 40,))
        with self.assertRaises(self.indexer_module.ConfigurationError):
            self.indexer_module.config_from_env({**good, "TRION_EVM_ADDRESSES": ""})
        with self.assertRaises(self.indexer_module.ConfigurationError):
            self.indexer_module.config_from_env({**good, "TRION_EVM_BLOCK_RANGE": "501"})
        with self.assertRaises(self.indexer_module.ConfigurationError):
            self.indexer_module.config_from_env({**good, "TRION_EVM_RPC_URL": "http://public-rpc.example"})

    def test_status_endpoint_requires_a_signed_in_account_and_hides_rpc_settings(self):
        from fastapi.testclient import TestClient

        with TestClient(self.main_module.app) as client:
            denied = client.get("/api/integrations/evm/status")
            self.assertEqual(denied.status_code, 401)
            registered = client.post(
                "/api/auth/register",
                json={"username": "evm-status-member", "password": "a sufficiently long passphrase"},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            response = client.get("/api/integrations/evm/status")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"enabled": False, "status": "disabled", "reason_code": "not_configured"})

    def test_log_api_is_authenticated_allowlisted_finalized_and_cursor_paged(self):
        from fastapi.testclient import TestClient

        client = TestClient(self.main_module.app)
        with client:
            registered = client.post(
                "/api/auth/register",
                json={"username": "evm-log-member", "password": "a sufficiently long passphrase"},
                headers={"Origin": "http://testserver"},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            indexer = self.indexer_module.EVMIndexer(self.config, rpc=FakeJSONRPC(head=4))
            old_indexer = self.main_module.EVM_INDEXER
            self.main_module.EVM_INDEXER = indexer
            try:
                timestamp = "2026-12-08T12:00:00+00:00"
                with self.main_module.db() as connection:
                    connection.execute(
                        "INSERT INTO evm_chain_state(chain_id,genesis_hash,start_block,next_block,finalized_block,status,updated_at) VALUES(?,?,?,?,?,'healthy',?)",
                        (1337, "0x" + "0" * 64, 1, 5, 4, timestamp),
                    )
                    for tx_index in (1, 2, 3):
                        connection.execute(
                            "INSERT INTO evm_logs(chain_id,transaction_hash,log_index,block_timestamp,block_number,block_hash,transaction_index,address,topics_json,data_hex) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (1337, "0x" + f"{tx_index:064x}", 0, timestamp, 4, "0x" + "4" * 64, tx_index, self.config.addresses[0], "[]", "0x"),
                        )
                params = {"from_block": 0, "limit": 1}
                first = client.get("/api/integrations/evm/logs", params=params)
                self.assertEqual(first.status_code, 200, first.text)
                self.assertEqual(first.json()["finalized_block"], 4)
                self.assertEqual(first.json()["items"][0]["transaction_index"], 3)
                self.assertIsNotNone(first.json()["next_cursor"])
                cursor = first.json()["next_cursor"]
                second = client.get(
                    "/api/integrations/evm/logs",
                    params={
                        **params,
                        "cursor_block": cursor["block_number"],
                        "cursor_transaction_index": cursor["transaction_index"],
                        "cursor_log_index": cursor["log_index"],
                    },
                )
                self.assertEqual(second.status_code, 200, second.text)
                self.assertEqual(second.json()["items"][0]["transaction_index"], 2)
                disallowed = client.get("/api/integrations/evm/logs", params={"address": "0x" + "b" * 40})
                self.assertEqual(disallowed.status_code, 400)
                missing_cursor = client.get("/api/integrations/evm/logs", params={"cursor_block": 4})
                self.assertEqual(missing_cursor.status_code, 400)
            finally:
                self.main_module.EVM_INDEXER = old_indexer

    def test_json_rpc_transport_rejects_redirects_and_malformed_responses(self):
        class Handler(BaseHTTPRequestHandler):
            mode = "valid"
            calls = 0
            redirect_target = ""

            def do_POST(self):
                type(self).calls += 1
                request_body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                if type(self).mode == "redirect":
                    self.send_response(302)
                    self.send_header("Location", type(self).redirect_target)
                    self.end_headers()
                    return
                if type(self).mode == "large":
                    body = b"{" + b" " * (2 * 1024 * 1024 + 100) + b"}"
                else:
                    response_id = request_body["id"] + (1 if type(self).mode == "bad_id" else 0)
                    body = json.dumps({"jsonrpc": "2.0", "id": response_id, "result": "0x539"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                return

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            Handler.calls = 0
            Handler.mode = "valid"
            Handler.redirect_target = f"http://127.0.0.1:{server.server_port}/capture"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            client = self.indexer_module.JSONRPCClient(f"http://127.0.0.1:{server.server_port}/rpc", timeout_seconds=2)
            try:
                self.assertEqual(client.call("eth_chainId", []), "0x539")
                Handler.mode = "bad_id"
                with self.assertRaisesRegex(self.indexer_module.IndexerError, "rpc_invalid_response"):
                    client.call("eth_chainId", [])
                Handler.mode = "redirect"
                before_redirect = Handler.calls
                with self.assertRaisesRegex(self.indexer_module.IndexerError, "rpc_rejected"):
                    client.call("eth_chainId", [])
                self.assertEqual(Handler.calls, before_redirect + 1)
                Handler.mode = "large"
                with self.assertRaisesRegex(self.indexer_module.IndexerError, "rpc_response_too_large"):
                    client.call("eth_chainId", [])
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_sync_persists_finalized_headers_and_allowlisted_logs(self):
        rpc = FakeJSONRPC(head=4)
        indexer = self.indexer_module.EVMIndexer(self.config, rpc=rpc)
        first = indexer.sync_once()
        second = indexer.sync_once()
        self.assertEqual(first["indexed_to"], 2)
        self.assertEqual(second["indexed_to"], 4)
        with self.main_module.db() as connection:
            state = connection.execute("SELECT * FROM evm_chain_state WHERE chain_id=1337").fetchone()
            block_count = connection.execute("SELECT COUNT(*) AS n FROM evm_blocks WHERE chain_id=1337").fetchone()["n"]
            log = connection.execute("SELECT * FROM evm_logs WHERE chain_id=1337").fetchone()
        self.assertEqual(state["next_block"], 5)
        self.assertEqual(state["finalized_block"], 4)
        self.assertEqual(block_count, 4)
        self.assertEqual(log["block_number"], 4)
        self.assertEqual(log["address"], "0x" + "a" * 40)
        self.assertEqual(log["topics_json"], '["0x' + "c" * 64 + '"]')

    def test_reorg_rolls_back_orphaned_headers_and_logs_before_resync(self):
        rpc = FakeJSONRPC(head=4)
        indexer = self.indexer_module.EVMIndexer(self.config, rpc=rpc)
        indexer.sync_once()
        indexer.sync_once()
        rpc.replace_block(4)
        rpc.logs_enabled = False
        result = indexer.sync_once()
        self.assertEqual(result["indexed_to"], 4)
        with self.main_module.db() as connection:
            stored = connection.execute("SELECT block_hash FROM evm_blocks WHERE chain_id=1337 AND block_number=4").fetchone()
            log_count = connection.execute("SELECT COUNT(*) AS n FROM evm_logs WHERE chain_id=1337").fetchone()["n"]
            reorg = connection.execute("SELECT * FROM evm_reorgs WHERE chain_id=1337").fetchone()
        self.assertEqual(stored["block_hash"], rpc.blocks[4]["hash"])
        self.assertEqual(log_count, 0)
        self.assertEqual(reorg["common_ancestor"], 3)
        self.assertEqual(reorg["new_tip_hash"], rpc.blocks[4]["hash"])


if __name__ == "__main__":
    unittest.main()
