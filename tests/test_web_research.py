import unittest
from unittest.mock import patch

from tool import web_research


class WebResearchSecurityTests(unittest.TestCase):
    def test_rejects_non_http_schemes(self):
        with self.assertRaises(ValueError):
            web_research._validate_and_resolve("file:///etc/passwd")

    def test_rejects_url_credentials(self):
        with self.assertRaises(ValueError):
            web_research._validate_and_resolve("https://user:pass@example.com/")

    def test_rejects_localhost(self):
        with self.assertRaises(ValueError):
            web_research._validate_and_resolve("http://localhost/")

    def test_rejects_private_ip_literal(self):
        with self.assertRaises(ValueError):
            web_research._validate_and_resolve("http://192.168.1.10/")

    def test_rejects_loopback_ipv6(self):
        with self.assertRaises(ValueError):
            web_research._validate_and_resolve("http://[::1]/")

    def test_rejects_nonstandard_ports(self):
        with self.assertRaises(ValueError):
            web_research._validate_and_resolve("https://example.com:8443/")

    def test_rejects_dns_results_containing_private_address(self):
        records = [
            (2, 1, 6, "", ("93.184.216.34", 443)),
            (2, 1, 6, "", ("10.0.0.2", 443)),
        ]
        with patch("tool.web_research.socket.getaddrinfo", return_value=records):
            with self.assertRaises(ValueError):
                web_research._validate_and_resolve("https://example.com/")

    def test_returns_public_dns_address_for_pinned_connection(self):
        records = [(2, 1, 6, "", ("93.184.216.34", 443))]
        with patch("tool.web_research.socket.getaddrinfo", return_value=records):
            parsed = web_research._validate_and_resolve("https://example.com/path?q=1")
        self.assertEqual(parsed[3], "93.184.216.34")
        self.assertEqual(parsed[4], "/path?q=1")

    def test_redirect_to_private_address_is_revalidated(self):
        records = [(2, 1, 6, "", ("93.184.216.34", 443))]
        def fake_request(url, timeout=web_research.DEFAULT_TIMEOUT, max_bytes=web_research.MAX_RESPONSE_BYTES):
            web_research._validate_and_resolve(url)
            return 302, {"location": "http://127.0.0.1/admin"}, b""
        with patch("tool.web_research.socket.getaddrinfo", return_value=records), \
             patch("tool.web_research._request_once", side_effect=fake_request):
            with self.assertRaises(ValueError):
                web_research._safe_fetch("https://example.com/")

    def test_redirect_limit_is_enforced(self):
        with patch("tool.web_research._request_once", return_value=(
            302, {"location": "/again"}, b""
        )):
            with self.assertRaises(RuntimeError):
                web_research._safe_fetch("https://example.com/")

    def test_html_reader_removes_script_and_style_content(self):
        parser = web_research._ReadableHTML()
        parser.feed("<html><head><title>Useful title</title><script>secret()</script></head>"
                    "<body><h1>Hello</h1><p>World</p><style>.x{}</style></body></html>")
        title, text = parser.result()
        self.assertEqual(title, "Useful title")
        self.assertNotIn("Useful title", text)
        self.assertIn("Hello", text)
        self.assertIn("World", text)
        self.assertNotIn("secret", text)
        self.assertNotIn(".x", text)

    def test_search_parser_extracts_result(self):
        parser = web_research._SearchResults(3)
        parser.feed('<div class="result"><a class="result__a" href="https://example.org/a">Example page</a>'
                    '<a class="result__snippet">A useful summary</a></div>')
        self.assertEqual(len(parser.results), 1)
        self.assertEqual(parser.results[0]["title"], "Example page")
        self.assertEqual(parser.results[0]["url"], "https://example.org/a")
        self.assertEqual(parser.results[0]["snippet"], "A useful summary")

    def test_search_validates_input(self):
        with self.assertRaises(ValueError):
            web_research.web_search("")
        with self.assertRaises(ValueError):
            web_research.web_search("x", max_results=99)


    def test_request_sends_only_explicit_host_header(self):
        from unittest.mock import Mock
        response = Mock()
        response.status = 200
        response.read.return_value = b"ok"
        response.getheaders.return_value = [("Content-Type", "text/html; charset=utf-8")]
        connection = Mock()
        connection.getresponse.return_value = response
        with patch("tool.web_research._validate_and_resolve", return_value=(
            "https", "example.com", 443, "93.184.216.34", "/", "example.com"
        )), patch("tool.web_research._PinnedHTTPSConnection", return_value=connection):
            status, headers, body = web_research._request_once("https://example.com/")
        connection.putrequest.assert_called_once_with(
            "GET", "/", skip_host=True, skip_accept_encoding=True
        )
        host_headers = [
            call for call in connection.putheader.call_args_list
            if call.args and call.args[0].lower() == "host"
        ]
        self.assertEqual(len(host_headers), 1)
        self.assertEqual(host_headers[0].args[1], "example.com")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"ok")


if __name__ == "__main__":
    unittest.main()
