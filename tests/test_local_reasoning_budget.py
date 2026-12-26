import unittest

from tool.agent import (
    _is_local_llama_cpp_endpoint,
    _model_request_payload,
    reasoning_token_budget,
    MIN_REASONING_TOKENS,
    COMPLEX_REASONING_TOKENS,
    STANDARD_REASONING_TOKENS,
)


class LocalReasoningBudgetTests(unittest.TestCase):
    def test_simple_request_gets_two_thousand_forty_eight_reasoning_tokens(self):
        messages = [{"role": "user", "content": "مرحبا"}]
        self.assertEqual(reasoning_token_budget(messages), MIN_REASONING_TOKENS)
        payload = _model_request_payload(
            "http://127.0.0.1:8081/v1/chat/completions",
            "local", messages, [], messages,
        )
        self.assertEqual(payload["reasoning_budget_tokens"], MIN_REASONING_TOKENS)

    def test_standard_request_gets_eight_thousand_one_hundred_ninety_two_reasoning_tokens(self):
        messages = [{"role": "user", "content": "اشرح لي ما هو DNS"}]
        self.assertEqual(reasoning_token_budget(messages), STANDARD_REASONING_TOKENS)
        payload = _model_request_payload(
            "http://127.0.0.1:8081/v1/chat/completions",
            "local", messages, [], messages,
        )
        self.assertEqual(payload["reasoning_budget_tokens"], STANDARD_REASONING_TOKENS)

    def test_complex_request_gets_sixteen_thousand_three_hundred_eighty_four_tokens(self):
        messages = [{
            "role": "user",
            "content": "حلل المشروع بالكامل، قارن البدائل، نفذ عدة تغييرات واكتب اختبارات regression خطوة بخطوة.",
        }]
        self.assertEqual(reasoning_token_budget(messages), COMPLEX_REASONING_TOKENS)
        payload = _model_request_payload(
            "http://127.0.0.1:8081/v1/chat/completions",
            "local", messages, [], messages,
        )
        self.assertEqual(payload["reasoning_budget_tokens"], COMPLEX_REASONING_TOKENS)


    def test_reasoning_budget_is_bounded_to_three_adaptive_levels(self):
        simple = [{"role": "user", "content": "مرحبا"}]
        complex_request = [{
            "role": "user",
            "content": "راجع التنفيذ، حلل الأخطاء، قارن البدائل، واكتب اختبارات خطوة بخطوة.",
        }]
        standard = [{"role": "user", "content": "اشرح لي ما هو DNS"}]
        allowed = {MIN_REASONING_TOKENS, STANDARD_REASONING_TOKENS, COMPLEX_REASONING_TOKENS}
        self.assertEqual(allowed, {2048, 8192, 16384})
        self.assertEqual(reasoning_token_budget(simple), MIN_REASONING_TOKENS)
        self.assertEqual(reasoning_token_budget(standard), STANDARD_REASONING_TOKENS)
        self.assertEqual(reasoning_token_budget(complex_request), COMPLEX_REASONING_TOKENS)
        self.assertLess(reasoning_token_budget(simple), reasoning_token_budget(standard))
        self.assertLess(reasoning_token_budget(standard), reasoning_token_budget(complex_request))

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
        for endpoint in (
            "http://localhost:8081/v1/chat/completions",
            "http://127.0.0.1:9123/v1/chat/completions",
            "http://[::1]:9123/v1/chat/completions",
            "https://127.0.0.1:8081/v1/chat/completions",
            "http://192.168.1.2:8081/v1/chat/completions",
            "http://127.0.0.1/v1/chat/completions",
            "http://127.0.0.1:8081/v1/chat/completions?x=1",
        ):
            self.assertFalse(_is_local_llama_cpp_endpoint(endpoint))


if __name__ == "__main__":
    unittest.main()
