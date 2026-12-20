import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tool.evaluation_lab import load_cases, run_benchmark, write_report
from tool.model_config import ModelConfig


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class EvaluationLabTests(unittest.TestCase):
    def test_loads_fixed_benchmark(self):
        from tool.evaluation_lab import DEFAULT_CASES
        benchmark = load_cases(DEFAULT_CASES)
        self.assertEqual(benchmark["version"], 1)
        self.assertGreaterEqual(len(benchmark["cases"]), 8)

    def test_rejects_duplicate_case_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.json"
            path.write_text(json.dumps({
                "version": 1,
                "cases": [
                    {"id": "same", "category": "a", "prompt": "p", "rubric": "r"},
                    {"id": "same", "category": "b", "prompt": "q", "rubric": "s"},
                ],
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_cases(path)

    def test_runs_cases_and_writes_non_secret_report(self):
        config = ModelConfig("test", "https://example.test/v1/chat/completions?secret=hidden", "model-x", "key-hidden")
        benchmark = {"version": 1, "cases": [
            {"id": "one", "category": "arabic", "prompt": "مرحبا", "rubric": "وضوح"}
        ]}

        def opener(request, timeout):
            self.assertEqual(timeout, 120)
            self.assertEqual(request.get_header("Authorization"), "Bearer key-hidden")
            return FakeResponse({"choices": [{"message": {"content": "أهلًا"}}],
                                 "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}})

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            report = run_benchmark(config, benchmark, output, opener=opener)
            saved = output.read_text(encoding="utf-8")
            self.assertEqual(report["success_count"], 1)
            self.assertIn("أهلًا", saved)
            self.assertNotIn("secret=hidden", saved)
            self.assertNotIn("key-hidden", saved)
            if __import__("os").name == "posix":
                self.assertEqual(output.stat().st_mode & 0o777, 0o600)

    def test_failed_provider_call_is_recorded_without_exception_details(self):
        config = ModelConfig("test", "https://example.test/v1/chat/completions", "model-x")
        benchmark = {"version": 1, "cases": [
            {"id": "one", "category": "arabic", "prompt": "مرحبا", "rubric": "وضوح"}
        ]}

        def opener(request, timeout):
            raise OSError("private endpoint detail")

        with tempfile.TemporaryDirectory() as directory:
            report = run_benchmark(config, benchmark, Path(directory) / "report.json", opener=opener)
        self.assertEqual(report["failure_count"], 1)
        self.assertEqual(report["results"][0]["error_type"], "OSError")
        self.assertNotIn("private endpoint detail", json.dumps(report))

    def test_requires_configured_model(self):
        with self.assertRaises(ValueError):
            run_benchmark(ModelConfig("test", "", ""), {"version": 1, "cases": []}, "unused.json")


if __name__ == "__main__":
    unittest.main()
