import unittest
from tool.model_config import load_model_config, normalize_chat_endpoint


class ModelConfigTests(unittest.TestCase):
    def test_legacy_hosted_configuration_remains_supported(self):
        config = load_model_config({
            "RA7IM_AI_API_KEY": "secret",
            "RA7IM_AI_ENDPOINT": "https://provider.example/v1/chat/completions",
            "RA7IM_AI_MODEL": "model-a",
        })
        self.assertTrue(config.configured)
        self.assertEqual(config.provider, "openai_compatible")
        self.assertEqual(config.api_key, "secret")
        self.assertEqual(config.endpoint, "https://provider.example/v1/chat/completions")

    def test_local_runtime_does_not_require_an_api_key(self):
        config = load_model_config({
            "RA7IM_AI_PROVIDER": "ollama",
            "RA7IM_AI_ENDPOINT": "http://127.0.0.1:11434",
            "RA7IM_AI_MODEL": "local-model",
        })
        self.assertTrue(config.configured)
        self.assertEqual(config.provider, "ollama")
        self.assertEqual(config.api_key, "")
        self.assertEqual(config.endpoint, "http://127.0.0.1:11434/v1/chat/completions")

    def test_endpoint_and_model_are_required(self):
        self.assertFalse(load_model_config({}).configured)
        self.assertFalse(load_model_config({
            "RA7IM_AI_ENDPOINT": "http://127.0.0.1:8000/v1/chat/completions"
        }).configured)

    def test_base_url_with_v1_gets_completion_path(self):
        self.assertEqual(
            normalize_chat_endpoint("https://example.test/v1"),
            "https://example.test/v1/chat/completions",
        )

    def test_custom_api_prefix_is_preserved(self):
        self.assertEqual(
            normalize_chat_endpoint("https://example.test/api"),
            "https://example.test/api/v1/chat/completions",
        )

    def test_invalid_scheme_is_not_silently_rewritten(self):
        self.assertEqual(normalize_chat_endpoint("file:///tmp/model"), "file:///tmp/model")


if __name__ == "__main__":
    unittest.main()
