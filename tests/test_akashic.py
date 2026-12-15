import unittest

from backend import akashic


class AkashicPrimitiveTests(unittest.TestCase):
    def test_entity_normalization_and_beo_id_are_stable(self):
        self.assertEqual(akashic.normalize_entity_name("Oak Tree Sherwood 001"), "oak_tree_sherwood_001")
        self.assertEqual(akashic.normalize_entity_name("  NATION_Switzerland "), "nation_switzerland")
        self.assertEqual(akashic.normalize_entity_name("Nairobi — 14-year-old"), "nairobi_14_year_old")
        first = akashic.beo_id_for("Oak Tree Sherwood 001")
        self.assertEqual(first, akashic.beo_id_for("oak tree sherwood 001"))
        self.assertTrue(first.startswith("beo_"))
        self.assertEqual(len(first), 68)

    def test_canonical_json_is_order_independent(self):
        left = akashic.canonical_json_bytes({"b": 2, "a": [1, {"d": 4, "c": 3}]})
        right = akashic.canonical_json_bytes({"a": [1, {"c": 3, "d": 4}], "b": 2})
        self.assertEqual(left, right)
        self.assertEqual(akashic.payload_digest({"a": 1}), akashic.payload_digest({"a": 1}))

    def test_canonical_json_rejects_non_finite_values(self):
        with self.assertRaises(akashic.AkashicError):
            akashic.canonical_json_bytes({"value": float("nan")})

    def test_complementary_strands_match_the_rust_layout(self):
        import hashlib

        payload = b'{"a":1,"b":"x"}'
        strands = akashic.complementary_strands(payload)
        sense = hashlib.sha3_256(payload + b"\x00").digest()
        raw = hashlib.sha3_256(payload + b"\xff").digest()
        expected_antisense = bytes(value ^ (sense[index] ^ 0xFF) for index, value in enumerate(raw))
        self.assertEqual(strands["sense"], sense.hex())
        self.assertEqual(strands["antisense"], expected_antisense.hex())
        self.assertEqual(strands["payload_hash"], hashlib.sha3_256(payload).hexdigest())
        # The sense and antisense halves must never be equal for this payload.
        self.assertNotEqual(strands["sense"], strands["antisense"])

    def test_complementary_strands_match_the_native_core_when_present(self):
        try:
            from backend import rust_integrity
        except Exception:  # pragma: no cover - import failure is not a ledger issue
            self.skipTest("Rust integrity bridge unavailable")
        try:
            native = rust_integrity.complementary_strands(b"ledger-cross-check")
        except Exception:
            self.skipTest("Native Rust integrity library unavailable")
        python = akashic.complementary_strands(b"ledger-cross-check")
        self.assertEqual(native["sense"], python["sense"])
        self.assertEqual(native["antisense"], python["antisense"])

    def test_merkle_root_is_deterministic_and_order_sensitive(self):
        digests = [akashic.sha3_hex(b"a"), akashic.sha3_hex(b"b"), akashic.sha3_hex(b"c")]
        self.assertEqual(akashic.merkle_root(digests), akashic.merkle_root(list(digests)))
        self.assertNotEqual(akashic.merkle_root(digests), akashic.merkle_root(list(reversed(digests))))
        self.assertEqual(len(akashic.merkle_root([])), 64)

    def test_merkle_root_rejects_malformed_digests(self):
        with self.assertRaises(akashic.AkashicError):
            akashic.merkle_root(["not-a-digest"])

    def test_chain_links_entries_and_detects_tampering(self):
        chain = akashic.AkashicChain()
        beo = akashic.beo_id_for("Amina Yusuf")
        first = chain.append(
            beo_id=beo,
            kind="witness.work",
            payload={"summary": "Intercropping trial", "domain": "Food systems"},
            information_gain=5.0,
            entropy_cost=2.0,
            occurred_at="2026-12-11T10:00:00+00:00",
        )
        second = chain.append(
            beo_id=beo,
            kind="evidence.field_note",
            payload={"flow_rate": 12.4},
            information_gain=3.0,
            entropy_cost=1.0,
            occurred_at="2026-12-11T11:00:00+00:00",
        )
        self.assertEqual(first.sequence, 0)
        self.assertEqual(first.previous_hash, akashic.GENESIS_PARENT)
        self.assertEqual(second.previous_hash, first.chain_hash)
        result = chain.verify()
        self.assertTrue(result["valid"])
        self.assertEqual(result["entries"], 2)
        self.assertAlmostEqual(chain.depth_by_entity()[beo], 5.0)

        tampered = akashic.AkashicChain(entries=list(chain.entries))
        object.__setattr__(tampered.entries[0], "payload", {"summary": "changed"})
        self.assertFalse(tampered.verify()["valid"])

    def test_entry_validation_rejects_invalid_inputs(self):
        with self.assertRaises(akashic.AkashicError):
            akashic.build_entry(
                sequence=0,
                previous_hash=akashic.GENESIS_PARENT,
                beo_id="not-a-beo",
                kind="witness.work",
                payload={},
                information_gain=1.0,
                entropy_cost=0.0,
                occurred_at="2026-12-11T10:00:00+00:00",
            )
        with self.assertRaises(akashic.AkashicError):
            akashic.build_entry(
                sequence=0,
                previous_hash=akashic.GENESIS_PARENT,
                beo_id=akashic.beo_id_for("x"),
                kind="witness.work",
                payload={},
                information_gain=float("inf"),
                entropy_cost=0.0,
                occurred_at="2026-12-11T10:00:00+00:00",
            )


if __name__ == "__main__":
    unittest.main()
