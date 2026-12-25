import unittest

from tool.agent import _model_request_payload
from tool.request_complexity import (
    COMPLEX_RESPONSE_TOKENS,
    MIN_RESPONSE_TOKENS,
    STANDARD_RESPONSE_TOKENS,
)


LOCAL_ENDPOINT = "http://127.0.0.1:8081/v1/chat/completions"
REMOTE_ENDPOINT = "https://api.example.test/v1/chat/completions"


class ModelRequestBehaviorTests(unittest.TestCase):
    def test_simple_user_request_gets_small_output_and_reasoning_budgets(self):
        messages = [{"role": "user", "content": "مرحبا"}]
        payload = _model_request_payload(
            LOCAL_ENDPOINT, "local-model", messages, [], messages
        )
        self.assertEqual(payload["max_tokens"], MIN_RESPONSE_TOKENS)
        self.assertEqual(payload["reasoning_budget_tokens"], 2048)

    def test_standard_question_gets_standard_output_budget(self):
        messages = [{"role": "user", "content": "اشرح لي ما هو DNS"}]
        payload = _model_request_payload(
            LOCAL_ENDPOINT, "local-model", messages, [], messages
        )
        self.assertEqual(payload["max_tokens"], STANDARD_RESPONSE_TOKENS)
        self.assertEqual(payload["reasoning_budget_tokens"], 2048)

    def test_complex_multistep_request_gets_larger_budgets(self):
        messages = [{
            "role": "user",
            "content": "راجع التنفيذ، حلل الأخطاء، أصلحها، واكتب اختبارات regression خطوة بخطوة.",
        }]
        payload = _model_request_payload(
            LOCAL_ENDPOINT, "local-model", messages, [], messages
        )
        self.assertEqual(payload["max_tokens"], COMPLEX_RESPONSE_TOKENS)
        self.assertEqual(payload["reasoning_budget_tokens"], 16384)

    def test_complexity_uses_latest_user_request_not_assistant_history(self):
        history = [
            {"role": "user", "content": "حلل عدة ملفات وقارن البدائل واكتب اختبارات"},
            {"role": "assistant", "content": "سأراجع كل الملفات بالتفصيل"},
            {"role": "user", "content": "مرحبا"},
        ]
        payload = _model_request_payload(
            LOCAL_ENDPOINT, "local-model", history, [], history
        )
        self.assertEqual(payload["max_tokens"], MIN_RESPONSE_TOKENS)
        self.assertEqual(payload["reasoning_budget_tokens"], 2048)

    def test_llama_cpp_reasoning_extension_is_not_sent_to_other_providers(self):
        messages = [{"role": "user", "content": "مرحبا"}]
        payload = _model_request_payload(
            REMOTE_ENDPOINT, "remote-model", messages, [], messages
        )
        self.assertEqual(payload["max_tokens"], MIN_RESPONSE_TOKENS)
        self.assertNotIn("reasoning_budget_tokens", payload)

    def test_caller_can_supply_original_request_for_tool_followup_sizing(self):
        original = [{"role": "user", "content": "راجع التنفيذ وحلل الأخطاء بالتفصيل"}]
        followup = original + [
            {"role": "assistant", "content": ""},
            {"role": "tool", "content": "نتيجة الأداة"},
        ]
        payload = _model_request_payload(
            LOCAL_ENDPOINT, "local-model", followup, [], original
        )
        self.assertEqual(payload["max_tokens"], COMPLEX_RESPONSE_TOKENS)
        self.assertEqual(payload["reasoning_budget_tokens"], 16384)


if __name__ == "__main__":
    unittest.main()
