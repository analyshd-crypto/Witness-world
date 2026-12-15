import hashlib
import unittest

from backend import protocol, rust_integrity


class RustIntegrityBridgeTests(unittest.TestCase):
    def test_native_digest_matches_independent_python_and_protocol_vectors(self):
        for payload in ("", "witness", '{"a":1,"b":"x"}', "🌍 Witness World"):
            encoded = payload.encode("utf-8")
            sense = hashlib.sha3_256(encoded + b"\x00").digest()
            raw_antisense = hashlib.sha3_256(encoded + b"\xff").digest()
            expected = {
                "sense": sense.hex(),
                "antisense": bytes(left ^ (right ^ 0xff) for left, right in zip(raw_antisense, sense)).hex(),
                "recomputes_from_payload": True,
                "self_authenticating": False,
            }
            with self.subTest(payload=payload):
                self.assertEqual(rust_integrity.complementary_strands(encoded), expected)
                self.assertEqual(protocol.complementary_strands(payload), expected)

    def test_native_bridge_rejects_payloads_above_the_protocol_limit_before_ffi(self):
        with self.assertRaisesRegex(ValueError, "1 MB protocol limit"):
            rust_integrity.complementary_strands(b"x" * (rust_integrity.MAX_PAYLOAD_BYTES + 1))

    def test_native_bridge_requires_bytes_to_make_encoding_explicit(self):
        with self.assertRaisesRegex(TypeError, "encoded bytes"):
            rust_integrity.complementary_strands("not bytes")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
