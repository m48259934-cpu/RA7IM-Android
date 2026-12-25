import unittest

from tool.agent import (
    _is_local_llama_cpp_endpoint,
    _model_request_payload,
    reasoning_token_budget,
)


class LocalReasoningBudgetTests(unittest.TestCase):
    def test_simple_request_gets_two_thousand_forty_eight_reasoning_tokens(self):
        messages = [{"role": "user", "content": "مرحبا"}]
        self.assertEqual(reasoning_token_budget(messages), 2048)
        payload = _model_request_payload(
            "http://127.0.0.1:8081/v1/chat/completions",
            "local", messages, [], messages,
        )
        self.assertEqual(payload["reasoning_budget_tokens"], 2048)

    def test_standard_request_gets_two_thousand_forty_eight_reasoning_tokens(self):
        messages = [{"role": "user", "content": "اشرح لي ما هو DNS"}]
        self.assertEqual(reasoning_token_budget(messages), 2048)
        payload = _model_request_payload(
            "http://127.0.0.1:8081/v1/chat/completions",
            "local", messages, [], messages,
        )
        self.assertEqual(payload["reasoning_budget_tokens"], 2048)

    def test_complex_request_gets_sixteen_thousand_three_hundred_eighty_four_tokens(self):
        messages = [{
            "role": "user",
            "content": "حلل المشروع بالكامل، قارن البدائل، نفذ عدة تغييرات واكتب اختبارات regression خطوة بخطوة.",
        }]
        self.assertEqual(reasoning_token_budget(messages), 16384)
        payload = _model_request_payload(
            "http://127.0.0.1:8081/v1/chat/completions",
            "local", messages, [], messages,
        )
        self.assertEqual(payload["reasoning_budget_tokens"], 16384)

    def test_reasoning_extension_is_not_sent_to_other_providers(self):
        messages = [{"role": "user", "content": "مرحبا"}]
        for endpoint in (
            "http://127.0.0.1:11434/v1/chat/completions",
            "https://provider.example/v1/chat/completions",
            "http://192.168.1.2:8081/v1/chat/completions",
        ):
            payload = _model_request_payload(endpoint, "model", messages, [], messages)
            self.assertNotIn("reasoning_budget_tokens", payload)

    def test_only_app_managed_loopback_llama_endpoint_is_recognized(self):
        self.assertTrue(_is_local_llama_cpp_endpoint(
            "http://127.0.0.1:8081/v1/chat/completions"
        ))
        self.assertTrue(_is_local_llama_cpp_endpoint(
            "http://localhost:8081/v1/chat/completions"
        ))
        self.assertTrue(_is_local_llama_cpp_endpoint(
            "http://127.0.0.1:9123/v1/chat/completions"
        ))
        self.assertTrue(_is_local_llama_cpp_endpoint(
            "http://[::1]:9123/v1/chat/completions"
        ))
        for endpoint in (
            "https://127.0.0.1:8081/v1/chat/completions",
            "http://192.168.1.2:8081/v1/chat/completions",
            "http://127.0.0.1/v1/chat/completions",
            "http://127.0.0.1:8081/v1/chat/completions?x=1",
        ):
            self.assertFalse(_is_local_llama_cpp_endpoint(endpoint))


if __name__ == "__main__":
    unittest.main()
