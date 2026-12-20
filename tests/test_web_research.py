import unittest
from unittest.mock import patch

from tool import web_research
from tool.registry import TOOL_SCHEMAS, validate_tool_arguments


class WebResearchParserTests(unittest.TestCase):
    def test_search_parser_keeps_title_and_snippet_together(self):
        source = """
        <div class="result">
          <a class="result__a" href="https://example.org/article">Example <b>Article</b></a>
          <a class="result__snippet">A useful <b>summary</b> of the source.</a>
        </div>
        """
        parser = web_research._SearchResultsParser()
        parser.feed(source)
        if parser.current and parser.current.get("title", "").strip():
            parser.results.append(parser.current)
        self.assertEqual(len(parser.results), 1)
        self.assertIn("Example", parser.results[0]["title"])
        self.assertIn("useful", parser.results[0]["snippet"])

    def test_search_unwraps_duckduckgo_redirect_and_returns_source_url(self):
        page = """
        <a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fstory">Story</a>
        <a class="result__snippet">Primary source snippet</a>
        """
        with patch.object(web_research, "_fetch_bytes", return_value=(page, "https://html.duckduckgo.com/")):
            result = web_research.search_web("test query", limit=2)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["url"], "https://example.org/story")
        self.assertIn("Primary source", result["results"][0]["snippet"])

    def test_open_page_extracts_title_description_and_readable_text(self):
        page = """
        <html><head><title>Research Page</title>
        <meta name="description" content="Short description"></head>
        <body><nav>Ignore navigation</nav><h1>Main heading</h1>
        <p>Useful paragraph.</p><script>ignore()</script></body></html>
        """
        with patch.object(web_research, "_fetch_bytes", return_value=(page, "https://example.org/")):
            result = web_research.open_web_page("https://example.org/")
        self.assertEqual(result["title"], "Research Page")
        self.assertEqual(result["description"], "Short description")
        self.assertIn("Main heading", result["content"])
        self.assertIn("Useful paragraph", result["content"])
        self.assertNotIn("ignore navigation", result["content"])
        self.assertNotIn("ignore()", result["content"])
        self.assertIn("untrusted", result["trust"].lower())

    def test_search_rejects_invalid_query_and_limit(self):
        for query, limit in (("", 5), ("x" * 501, 5), ("valid", 0), ("valid", 9), ("valid", True)):
            with self.subTest(query_length=len(query), limit=limit):
                with self.assertRaises(ValueError):
                    web_research.search_web(query, limit)

    def test_only_public_https_urls_are_accepted(self):
        for url in (
            "http://example.org/",
            "https://localhost/",
            "https://127.0.0.1/",
            "https://192.168.1.10/",
            "https://[::1]/",
            "https://user:pass@example.org/",
            "https://example.org:8443/",
            "https://router.local/",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    web_research._validate_public_https_url(url, resolve=False)

    def test_dns_resolution_rejects_private_addresses(self):
        records = [
            (None, None, None, None, ("10.0.0.8", 443)),
        ]
        with patch.object(web_research.socket, "getaddrinfo", return_value=records):
            with self.assertRaisesRegex(ValueError, "غير عام"):
                web_research._validate_public_https_url("https://example.org/")

    def test_web_tools_are_registered_and_schema_validated(self):
        names = {item["function"]["name"] for item in TOOL_SCHEMAS}
        self.assertIn("search_web", names)
        self.assertIn("open_web_page", names)
        self.assertEqual(
            validate_tool_arguments("search_web", {"query": "AI research", "limit": 3}),
            {"query": "AI research", "limit": 3},
        )
        with self.assertRaises(ValueError):
            validate_tool_arguments("open_web_page", {"url": "https://example.org", "extra": True})


if __name__ == "__main__":
    unittest.main()
