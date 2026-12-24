import unittest

from tool.request_complexity import (
    COMPLEX_RESPONSE_TOKENS,
    MIN_RESPONSE_TOKENS,
    STANDARD_RESPONSE_TOKENS,
    classify_request_complexity,
    response_token_budget,
)


class RequestComplexityTests(unittest.TestCase):
    def test_short_greeting_gets_small_response_ceiling(self):
        messages = [{"role": "user", "content": "مرحبا"}]
        self.assertEqual(classify_request_complexity(messages), "simple")
        self.assertEqual(response_token_budget(messages), MIN_RESPONSE_TOKENS)

    def test_normal_explanation_gets_standard_response_ceiling(self):
        messages = [{"role": "user", "content": "اشرح لي ما هو DNS"}]
        self.assertEqual(classify_request_complexity(messages), "standard")
        self.assertEqual(response_token_budget(messages), STANDARD_RESPONSE_TOKENS)

    def test_multistep_code_task_gets_larger_response_ceiling(self):
        messages = [{
            "role": "user",
            "content": (
                "راجع هذا التنفيذ، حلل الأخطاء، أصلحها، واكتب اختبارات "
                "regression خطوة بخطوة.\n"
                "\x60\x60\x60python\ndef run():\n    pass\n\x60\x60\x60"
            ),
        }]
        self.assertEqual(classify_request_complexity(messages), "complex")
        self.assertEqual(response_token_budget(messages), COMPLEX_RESPONSE_TOKENS)

    def test_only_latest_user_message_controls_classification(self):
        messages = [
            {"role": "user", "content": "مرحبا"},
            {"role": "assistant", "content": "سأراجع مشروعًا كبيرًا"},
        ]
        self.assertEqual(classify_request_complexity(messages), "simple")

    def test_empty_history_uses_safe_standard_budget(self):
        self.assertEqual(response_token_budget([]), STANDARD_RESPONSE_TOKENS)


    def test_text_parts_in_multimodal_user_message_drive_classification(self):
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": "راجع هذا التنفيذ وحلل الأخطاء بالتفصيل خطوة بخطوة، وافحص عدة ملفات، وقارن البدائل، واكتب اختبارات تحقق."},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,ignored"}},
            ],
            "attachment_type": "image",
            "attachment_name": "diagram.png",
        }]
        self.assertEqual(classify_request_complexity(messages), "complex")
        self.assertEqual(response_token_budget(messages), COMPLEX_RESPONSE_TOKENS)

    def test_non_text_attachment_metadata_does_not_replace_user_text(self):
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": "مرحبا"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,ignored"}},
            ],
            "attachment_type": "image",
            "attachment_name": "very-complex-architecture-review.png",
        }]
        self.assertEqual(classify_request_complexity(messages), "simple")
        self.assertEqual(response_token_budget(messages), MIN_RESPONSE_TOKENS)


if __name__ == "__main__":
    unittest.main()
