import unittest

from tool.request_complexity import (
    COMPLEX_RESPONSE_TOKENS,
    MIN_RESPONSE_TOKENS,
    STANDARD_RESPONSE_TOKENS,
    classify_request_complexity,
    requires_fresh_web_search,
    requires_multiple_web_searches,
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

    def test_long_but_simple_request_does_not_get_complex_reasoning(self):
        verbose = (
            "Please explain this simple everyday idea in clear language "
            "and use a friendly tone and keep it easy to understand "
            "and avoid technical terms and give a short answer "
            "and do not compare alternatives and do not write code "
            "and do not perform research and do not make a plan "
            "and keep the explanation suitable for a beginner. "
        ) * 2
        messages = [{"role": "user", "content": verbose}]
        self.assertEqual(classify_request_complexity(messages), "standard")
        self.assertEqual(response_token_budget(messages), STANDARD_RESPONSE_TOKENS)

    def test_explicit_multistep_work_still_gets_complex_budget(self):
        messages = [{
            "role": "user",
            "content": "Compare the alternatives, evaluate their risks, implement the best option, and write regression tests.",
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

    def test_arabic_negated_actions_do_not_raise_complexity(self):
        messages = [{
            "role": "user",
            "content": "لا تحلل ولا تقارن ولا تنفذ ولا تكتب اختبارات؛ فقط أجب بكلمة واحدة.",
        }]
        self.assertEqual(classify_request_complexity(messages), "simple")
        self.assertEqual(response_token_budget(messages), MIN_RESPONSE_TOKENS)

    def test_common_arabic_negation_forms_do_not_trigger_complexity(self):
        examples = (
            "لا أريدك أن تحلل أو تقارن أو تنفذ؛ أجب باختصار.",
            "لن تراجع الملفات ولن تكتب اختبارات؛ أخبرني بالمعنى فقط.",
            "ما تبحث عن مصادر ولا تشرح بالتفصيل؛ أعطني تعريفًا قصيرًا.",
        )
        for request in examples:
            with self.subTest(request=request):
                messages = [{"role": "user", "content": request}]
                self.assertNotEqual(
                    classify_request_complexity(messages),
                    "complex",
                )

    def test_negated_clause_does_not_hide_a_later_positive_request(self):
        messages = [{
            "role": "user",
            "content": "لا أريدك أن تنفذ الآن، لكن حلل سبب الخطأ وقارن الحلول.",
        }]
        self.assertEqual(classify_request_complexity(messages), "complex")
        self.assertEqual(response_token_budget(messages), COMPLEX_RESPONSE_TOKENS)

    def test_positive_actions_after_arabic_negation_still_raise_complexity(self):
        messages = [{
            "role": "user",
            "content": "لا تنفذ الكود الآن، لكن حلل الأخطاء وقارن البدائل واكتب خطة إصلاح.",
        }]
        self.assertEqual(classify_request_complexity(messages), "complex")
        self.assertEqual(response_token_budget(messages), COMPLEX_RESPONSE_TOKENS)


    def test_current_english_comparison_requires_multiple_searches(self):
        messages = [{"role": "user", "content": "Compare Samsung and iPhone prices today."}]
        self.assertTrue(requires_fresh_web_search(messages))
        self.assertTrue(requires_multiple_web_searches(messages))

    def test_current_arabic_comparison_requires_multiple_searches(self):
        messages = [{"role": "user", "content": "قارن بين سامسونج وآيفون اليوم."}]
        self.assertTrue(requires_fresh_web_search(messages))
        self.assertTrue(requires_multiple_web_searches(messages))

    def test_natural_arabic_comparison_without_bain_requires_multiple_searches(self):
        messages = [{
            "role": "user",
            "content": "قارن أحدث هاتف Samsung وأحدث iPhone اليوم.",
        }]
        self.assertTrue(requires_fresh_web_search(messages))
        self.assertTrue(requires_multiple_web_searches(messages))

    def test_comparison_without_freshness_does_not_force_web_search(self):
        messages = [{"role": "user", "content": "Compare the history of these two devices."}]
        self.assertFalse(requires_multiple_web_searches(messages))

    def test_explicit_no_web_overrides_current_comparison(self):
        messages = [{"role": "user", "content": "Compare Samsung and iPhone prices today without internet."}]
        self.assertFalse(requires_fresh_web_search(messages))
        self.assertFalse(requires_multiple_web_searches(messages))

if __name__ == "__main__":
    unittest.main()
