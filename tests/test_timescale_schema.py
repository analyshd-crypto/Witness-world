import unittest

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from backend.database import TimescaleConnection, metadata


class TimescaleSchemaTests(unittest.TestCase):
    def test_timescale_tables_compile_for_postgresql(self):
        names = (
            "users",
            "email_verification_tokens",
            "entities",
            "creations",
            "world_events",
            "witness_events",
            "connection_requests",
            "research_claims",
            "research_evidence",
            "evm_chain_state",
            "evm_blocks",
            "evm_reorgs",
            "evm_logs",
            "funding_intents",
            "commons_ledger",
            "payment_accounts",
            "payment_provider_events",
            "akashic_entries",
            "akashic_checkpoints",
            "beo_snapshots",
            "beo_actions",
            "beo_profiles",
            "beo_investments",
            "love_ledger",
            "love_allocations",
            "moat_snapshots",
            "genomic_keys",
            "security_assessments",
            "ussd_sessions",
            "ussd_accounts",
            "ussd_receipts",
        )
        for name in names:
            with self.subTest(table=name):
                ddl = str(CreateTable(metadata.tables[name]).compile(dialect=postgresql.dialect()))
                self.assertIn("CREATE TABLE " + name, ddl)
                self.assertIn("PRIMARY KEY", ddl)

    def test_timescale_event_tables_include_partition_time_in_primary_key(self):
        for name, time_column in (
            ("world_events", "occurred_at"),
            ("witness_events", "created_at"),
            ("evm_logs", "block_timestamp"),
        ):
            table = metadata.tables[name]
            primary_key = {column.name for column in table.primary_key.columns}
            self.assertIn(time_column, primary_key)
            if name != "evm_logs":
                self.assertIn("id", primary_key)
        log_primary_key = {column.name for column in metadata.tables["evm_logs"].primary_key.columns}
        self.assertTrue({"chain_id", "transaction_hash", "log_index", "block_timestamp"} <= log_primary_key)
        self.assertIn("ix_evm_logs_chain_block_cursor", {index.name for index in metadata.tables["evm_logs"].indexes})

    def test_positional_query_bind_translation_preserves_values(self):
        sql, values = TimescaleConnection._bind(
            "SELECT * FROM world_events WHERE aggregate_id=? AND occurred_at>=?",
            ("entity-1", "2026-12-01T00:00:00+00:00"),
        )
        self.assertEqual(sql, "SELECT * FROM world_events WHERE aggregate_id=:p0 AND occurred_at>=:p1")
        self.assertEqual(values, {"p0": "entity-1", "p1": "2026-12-01T00:00:00+00:00"})


if __name__ == "__main__":
    unittest.main()
