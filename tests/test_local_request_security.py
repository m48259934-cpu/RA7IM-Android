import unittest

from assistant.server import is_trusted_local_request


class LocalRequestSecurityTests(unittest.TestCase):
    def test_accepts_android_file_origin_on_loopback_host(self):
        self.assertTrue(is_trusted_local_request("127.0.0.1:8765", "null"))

    def test_accepts_same_origin_web_client(self):
        self.assertTrue(
            is_trusted_local_request(
                "127.0.0.1:8765", "http://127.0.0.1:8765"
            )
        )

    def test_accepts_originless_local_cli_request(self):
        self.assertTrue(is_trusted_local_request("127.0.0.1:8765", None))

    def test_rejects_foreign_web_origin(self):
        self.assertFalse(
            is_trusted_local_request("127.0.0.1:8765", "https://attacker.example")
        )

    def test_rejects_dns_rebinding_host(self):
        self.assertFalse(
            is_trusted_local_request("attacker.example:8765", "null")
        )

    def test_rejects_unexpected_port(self):
        self.assertFalse(
            is_trusted_local_request("127.0.0.1:9999", "null")
        )

    def test_rejects_missing_or_malformed_host(self):
        self.assertFalse(is_trusted_local_request("", None))
        self.assertFalse(is_trusted_local_request(None, None))


if __name__ == "__main__":
    unittest.main()
