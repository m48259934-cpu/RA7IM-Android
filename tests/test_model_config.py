import os
import tempfile
import unittest
from pathlib import Path
from tool.model_config import (
    load_model_config, normalize_chat_endpoint, save_model_config, public_model_config
)


class ModelConfigTests(unittest.TestCase):
    def test_legacy_environment_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            config = load_model_config({
                "RA7IM_AI_API_KEY": "secret",
                "RA7IM_AI_ENDPOINT": "https://provider.example/v1/chat/completions",
                "RA7IM_AI_MODEL": "model-a",
            }, path=Path(directory) / "missing.json")
        self.assertTrue(config.configured)
        self.assertEqual(config.api_key, "secret")

    def test_endpoint_normalization_and_local_keyless_runtime(self):
        self.assertEqual(normalize_chat_endpoint("http://127.0.0.1:11434"),
                         "http://127.0.0.1:11434/v1/chat/completions")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            config = save_model_config({
                "provider": "ollama", "endpoint": "http://127.0.0.1:11434",
                "model": "local-model",
            }, path=path)
            self.assertTrue(config.configured)
            self.assertEqual(config.api_key, "")
            self.assertEqual(load_model_config({}, path=path).model, "local-model")

    def test_llama_cpp_config_must_be_local_and_keyless(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            config = save_model_config({
                "provider": "llama_cpp",
                "endpoint": "http://127.0.0.1:8081/v1/chat/completions",
                "model": "tiny.gguf",
            }, path=path)
            self.assertEqual(config.api_key, "")
            for endpoint in ("https://provider.example/v1", "http://192.168.1.8:8081/v1"):
                with self.assertRaises(ValueError):
                    save_model_config({
                        "provider": "llama_cpp", "endpoint": endpoint, "model": "tiny.gguf"
                    }, path=path)
            with self.assertRaises(ValueError):
                save_model_config({
                    "provider": "llama_cpp", "endpoint": "http://127.0.0.1:8081/v1",
                    "model": "tiny.gguf", "api_key": "not-allowed"
                }, path=path)

    def test_saved_key_is_preserved_when_form_omits_it(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            save_model_config({"endpoint": "https://x.test/v1", "model": "m", "api_key": "secret"}, path=path)
            config = save_model_config({"endpoint": "https://x.test/v1", "model": "m"}, path=path)
            self.assertEqual(config.api_key, "secret")

    def test_key_can_only_be_cleared_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            save_model_config({"endpoint": "https://x.test/v1", "model": "m", "api_key": "secret"}, path=path)
            config = save_model_config({"endpoint": "https://x.test/v1", "model": "m"}, path=path, clear_api_key=True)
            self.assertEqual(config.api_key, "")

    def test_private_permissions_and_public_redaction(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            config = save_model_config({
                "endpoint": "https://x.test/v1?token=hidden", "model": "m", "api_key": "secret"
            }, path=path)
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            public = public_model_config(config)
            self.assertNotIn("secret", str(public))
            self.assertNotIn("hidden", str(public))

    def test_rejects_embedded_credentials_and_invalid_scheme(self):
        for endpoint in ("ftp://example.test", "https://user:pass@example.test"):
            with self.assertRaises(ValueError):
                normalize_chat_endpoint(endpoint)


if __name__ == "__main__":
    unittest.main()
