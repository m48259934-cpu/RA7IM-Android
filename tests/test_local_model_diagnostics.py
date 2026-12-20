import json
import unittest
from unittest.mock import patch

from tools.diagnose_local_model import (
    _is_loopback,
    collect_diagnostics,
    evaluate_model_storage,
    probe_chat_endpoint,
)


class LocalModelDiagnosticsTests(unittest.TestCase):
    def test_diagnostics_include_memory_storage_and_architecture(self):
        result = collect_diagnostics()
        self.assertIn("architecture", result)
        self.assertIn("memory", result)
        self.assertIn("storage", result)
        self.assertIn("free_gb", result["storage"])

    def test_model_storage_preflight_includes_headroom(self):
        self.assertTrue(evaluate_model_storage(3.2)["sufficient"])
        self.assertFalse(evaluate_model_storage(3.0)["sufficient"])
        self.assertFalse(evaluate_model_storage(None)["sufficient"])
        self.assertEqual(evaluate_model_storage(3.2)["recommended_free_gb"], 3.08)

    def test_probe_sends_openai_compatible_chat_request(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"choices":[{"message":{"role":"assistant","content":"RA7IM_LOCAL_OK"}}]}'

        with patch("tools.diagnose_local_model.urlopen", return_value=Response()) as opened:
            result = probe_chat_endpoint(
                "http://127.0.0.1:11434/v1/chat/completions", "local-model"
            )
        request = opened.call_args.args[0]
        self.assertTrue(result["ok"])
        self.assertFalse(request.has_header("Authorization"))
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "local-model")
        self.assertEqual(payload["stream"], False)

    def test_probe_never_exposes_api_key(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"choices":[{"message":{"content":"ok"}}]}'

        with patch("tools.diagnose_local_model.urlopen", return_value=Response()) as opened:
            result = probe_chat_endpoint(
                "https://provider.example/v1/chat/completions",
                "hosted-model", "top-secret",
            )
        self.assertTrue(result["ok"])
        self.assertNotIn("top-secret", json.dumps(result))
        self.assertEqual(
            opened.call_args.args[0].get_header("Authorization"),
            "Bearer top-secret",
        )

    def test_loopback_detection(self):
        self.assertTrue(_is_loopback("127.0.0.1"))
        self.assertTrue(_is_loopback("localhost"))
        self.assertFalse(_is_loopback("example.com"))


if __name__ == "__main__":
    unittest.main()
