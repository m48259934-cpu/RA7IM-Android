import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tool.model_diagnostics import probe_model_endpoint


class ModelEndpointProbeTests(unittest.TestCase):
    def test_valid_local_completion_without_api_key(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return b'{"choices":[{"message":{"role":"assistant","content":"RA7IM_MODEL_OK"}}]}'

        config = SimpleNamespace(
            endpoint="http://127.0.0.1:11434/v1/chat/completions",
            model="local-model", api_key="",
        )
        with patch("tool.model_diagnostics.urlopen", return_value=Response()) as opened:
            result = probe_model_endpoint(config)
        request = opened.call_args.args[0]
        self.assertTrue(result["ok"])
        self.assertFalse(request.has_header("Authorization"))
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "local-model")
        self.assertFalse(payload["stream"])

    def test_tool_call_only_completion_is_valid(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return b'{"choices":[{"message":{"tool_calls":[{"id":"c1"}]}}]}'

        config = SimpleNamespace(endpoint="https://model.example/v1/chat/completions",
                                 model="m", api_key="secret")
        with patch("tool.model_diagnostics.urlopen", return_value=Response()):
            self.assertTrue(probe_model_endpoint(config)["ok"])

    def test_non_object_json_response_is_rejected_cleanly(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b'[]'

        config = SimpleNamespace(endpoint="https://model.example/v1/chat/completions",
                                 model="m", api_key="")
        with patch("tool.model_diagnostics.urlopen", return_value=Response()):
            result = probe_model_endpoint(config)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_chat_completion")

    def test_api_key_is_not_returned(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return b'{"choices":[{"message":{"content":"ok"}}]}'

        config = SimpleNamespace(endpoint="https://model.example/v1/chat/completions",
                                 model="m", api_key="very-secret")
        with patch("tool.model_diagnostics.urlopen", return_value=Response()) as opened:
            result = probe_model_endpoint(config)
        self.assertEqual(opened.call_args.args[0].get_header("Authorization"), "Bearer very-secret")
        self.assertNotIn("very-secret", json.dumps(result))

    def test_llama_cpp_checks_health_before_completion(self):
        class Response:
            status = 200
            def __init__(self, payload): self.payload = payload
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, *args): return self.payload

        config = SimpleNamespace(
            provider="llama_cpp",
            endpoint="http://127.0.0.1:8081/v1/chat/completions",
            model="tiny.gguf", api_key="",
        )
        with patch("tool.model_diagnostics.urlopen", side_effect=[
            Response(b'{"status":"ok"}'),
            Response(b'{"choices":[{"message":{"content":"RA7IM_MODEL_OK"}}]}'),
        ]) as opened:
            result = probe_model_endpoint(config)
        self.assertTrue(result["ok"])
        self.assertEqual(opened.call_count, 2)
        self.assertEqual(opened.call_args_list[0].args[0].full_url,
                         "http://127.0.0.1:8081/health")
        self.assertEqual(opened.call_args_list[0].args[0].method, "GET")

    def test_llama_cpp_reports_stopped_runtime_without_completion_attempt(self):
        config = SimpleNamespace(
            provider="llama_cpp",
            endpoint="http://127.0.0.1:8081/v1/chat/completions",
            model="tiny.gguf", api_key="",
        )
        with patch("tool.model_diagnostics.urlopen", side_effect=OSError("offline")) as opened:
            result = probe_model_endpoint(config)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "local_model_not_running")
        opened.assert_called_once()

    def test_invalid_endpoint_is_rejected_without_network(self):
        config = SimpleNamespace(endpoint="file:///etc/passwd", model="m", api_key="")
        with patch("tool.model_diagnostics.urlopen") as opened:
            result = probe_model_endpoint(config)
        self.assertFalse(result["ok"])
        opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
