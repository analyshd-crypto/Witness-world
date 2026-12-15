import unittest

from backend.email_auth import (
    EmailConfigurationError,
    config_from_env,
    normalize_email,
)


class EmailAuthenticationConfigurationTests(unittest.TestCase):
    def test_email_normalization_validates_local_and_idna_domain(self):
        self.assertEqual(normalize_email("  MEMBER@Bücher.example  "), "MEMBER@xn--bcher-kva.example")
        for invalid in (
            "",
            "missing-at.example",
            "one@@example.org",
            ".leading@example.org",
            "trailing.@example.org",
            "double..dot@example.org",
            "person@example..org",
            "person@example.org\r\nBcc: attacker@example.net",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                normalize_email(invalid)

    def test_email_delivery_is_disabled_without_configuration(self):
        self.assertIsNone(config_from_env({}))

    def test_email_configuration_requires_tls_and_complete_credentials(self):
        common = {
            "TRION_SMTP_HOST": "smtp.example.org",
            "TRION_SMTP_PORT": "587",
            "TRION_SMTP_FROM": "accounts@example.org",
            "TRION_PUBLIC_BASE_URL": "https://witness.example.org",
        }
        self.assertEqual(config_from_env(common).port, 587)

        insecure = {**common, "TRION_PUBLIC_BASE_URL": "http://witness.example.org"}
        with self.assertRaises(EmailConfigurationError):
            config_from_env(insecure)

        incomplete_auth = {**common, "TRION_SMTP_USERNAME": "accounts@example.org"}
        with self.assertRaises(EmailConfigurationError):
            config_from_env(incomplete_auth)

        invalid_timeout = {**common, "TRION_SMTP_TIMEOUT_SECONDS": "0"}
        with self.assertRaises(EmailConfigurationError):
            config_from_env(invalid_timeout)

    def test_plain_http_is_allowed_only_for_loopback(self):
        config = config_from_env(
            {
                "TRION_SMTP_HOST": "localhost",
                "TRION_SMTP_PORT": "1025",
                "TRION_SMTP_FROM": "accounts@example.org",
                "TRION_PUBLIC_BASE_URL": "http://127.0.0.1:8000",
            }
        )
        self.assertEqual(config.public_base_url, "http://127.0.0.1:8000")


if __name__ == "__main__":
    unittest.main()
