import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from benchmark.run import evaluate, load_cases, run_benchmark, sanitize_endpoint


class FakeHandler(BaseHTTPRequestHandler):
    seen = {}

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).seen = {"body": body, "authorization": self.headers.get("Authorization")}
        payload = json.dumps({
            "choices": [{"message": {"role": "assistant", "content": "المنفذ 8765 والتنسيق MP4 والاتجاه 16:9 واللغة العربية"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 9, "total_tokens": 21},
        }, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


class BenchmarkRunnerTests(unittest.TestCase):
    def test_sanitizes_credentials_and_query(self):
        self.assertEqual(
            sanitize_endpoint("https://user:pass@example.test/v1/chat?token=secret"),
            "https://example.test/v1/chat",
        )

    def test_deterministic_checks(self):
        case = {"checks": {"required_substrings": ["8765"], "forbidden_substrings": ["secret"], "max_question_marks": 0}}
        self.assertTrue(evaluate(case, {"text": "المنفذ 8765", "tool_names": []})["passed"])
        self.assertFalse(evaluate(case, {"text": "secret؟", "tool_names": []})["passed"])

    def test_loads_fixed_cases(self):
        suite = load_cases()
        self.assertGreaterEqual(len(suite["cases"]), 8)
        self.assertEqual(len({case["id"] for case in suite["cases"]}), len(suite["cases"]))

    def test_fake_endpoint_run_and_report_redaction(self):
        server = HTTPServer(("127.0.0.1", 0), FakeHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = "http://127.0.0.1:%d/v1/chat/completions?secret=do-not-store" % server.server_port
            with tempfile.TemporaryDirectory() as tmp:
                report_path = Path(tmp) / "report.json"
                suite_path = Path(tmp) / "cases.json"
                suite_path.write_text(json.dumps({
                    "version": 1,
                    "cases": [{
                        "id": "fake",
                        "prompt": "اختبر endpoint",
                        "checks": {"required_substrings": ["8765"]},
                        "review": ["راجع صحة الإجابة"],
                    }],
                }, ensure_ascii=False), encoding="utf-8")
                report = run_benchmark(endpoint, "fake-model", "top-secret", suite_path, report_path)
                saved = report_path.read_text(encoding="utf-8")
            self.assertEqual(report["deterministic_passed"], 1)
            self.assertEqual(FakeHandler.seen["authorization"], "Bearer top-secret")
            self.assertEqual(FakeHandler.seen["body"]["model"], "fake-model")
            self.assertNotIn("top-secret", saved)
            self.assertNotIn("do-not-store", saved)
            self.assertEqual(report["results"][0]["usage"]["total_tokens"], 21)
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()


if __name__ == "__main__":
    unittest.main()
