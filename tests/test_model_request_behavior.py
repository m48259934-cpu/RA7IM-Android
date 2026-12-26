import unittest

from tool.agent import _model_request_payload
from tool.request_complexity import (
    adaptive_execution_policy,
    requires_fresh_web_search,
    COMPLEX_RESPONSE_TOKENS,
    MIN_RESPONSE_TOKENS,
    STANDARD_RESPONSE_TOKENS,
)


LOCAL_ENDPOINT = "http://127.0.0.1:8081/v1/chat/completions"
REMOTE_ENDPOINT = "https://api.example.test/v1/chat/completions"


class ModelRequestBehaviorTests(unittest.TestCase):

    def test_freshness_guard_detects_time_sensitive_requests(self):
        cases = (
            ("ما آخر أخبار الذكاء الاصطناعي اليوم؟", True),
            ("What is the latest Python release?", True),
            ("كم سعر صرف اليورو الآن؟", True),
            ("Who is the CEO of OpenAI?", True),
            ("من يشغل منصب رئيس الجزائر؟", True),
            ("What are the current league standings?", True),
            ("What is the population of Tokyo?", True),
            ("اشرح مفهوم الحوسبة السحابية", False),
            ("ما عاصمة الجزائر؟", False),
            ("ما أحدث إصدار؟ أجب بدون إنترنت", False),
            ("لا تستخدم الإنترنت، ما آخر الأخبار؟", False),
            ("What is the latest version? Do not use the web.", False),
            ("اشرح وضع العمل دون اتصال في التطبيق", False),
            ("من كان رئيس الجزائر عام 1962؟", False),
            ("Who was the president of France in 1800?", False),
            ("Who is the CEO of OpenAI?", True),
        )
        for request, expected in cases:
            with self.subTest(request=request):
                self.assertEqual(
                    requires_fresh_web_search([{"role": "user", "content": request}]),
                    expected,
                )

    def test_multiple_search_guard_detects_explicit_fresh_comparisons_only(self):
        from tool.request_complexity import requires_multiple_web_searches

        cases = (
            ("قارن بين أحدث هواتف سامسونج وآيفون هذا العام", True),
            ("Compare the latest Python and JavaScript releases", True),
            ("ما آخر أخبار الذكاء الاصطناعي اليوم؟", False),
            ("قارن بين فلسفة أفلاطون وأرسطو تاريخيًا", False),
            ("قارن بين المنتجين دون استخدام الإنترنت", False),
        )
        for request, expected in cases:
            with self.subTest(request=request):
                self.assertEqual(
                    requires_multiple_web_searches([{"role": "user", "content": request}]),
                    expected,
                )

    def test_adaptive_policy_selects_direct_focused_and_multistep_modes(self):
        cases = (
            ("مرحبا", "direct", "بسيط"),
            ("اشرح لي ما هو DNS", "focused", "مركزة"),
            ("حلل المشروع بالكامل، قارن البدائل واكتب اختبارات خطوة بخطوة", "multi_step", "متعددة المراحل"),
        )
        for request, expected_mode, expected_phrase in cases:
            with self.subTest(request=request):
                policy = adaptive_execution_policy([{"role": "user", "content": request}])
                self.assertEqual(policy["mode"], expected_mode)
                self.assertIn(expected_phrase, policy["instruction"])

    def test_run_agent_applies_adaptive_policy_without_changing_original_request(self):
        from unittest.mock import patch
        from tool import agent

        cases = (
            ("مرحبا", "الطلب بسيط"),
            ("حلل المشروع بالكامل وقارن البدائل واكتب اختبارات خطوة بخطوة", "مهمة متعددة المراحل"),
        )
        for request, expected_text in cases:
            observed = []
            observed_history = []
            def direct(*args, **kwargs):
                observed.append(kwargs.get("complexity_messages"))
                observed_history.append(args[3])
                return {"role": "assistant", "content": "تم."}

            messages = [{"role": "user", "content": request}]
            with self.subTest(request=request), patch.object(
                agent, "_call_model_stream", side_effect=direct
            ):
                result = agent.run_agent(REMOTE_ENDPOINT, "", "remote-model", messages)

            self.assertEqual(result, "تم.")
            self.assertEqual(observed, [messages])
            self.assertTrue(any(
                item.get("role") == "system" and expected_text in item.get("content", "")
                for item in observed_history[0]
            ))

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
        self.assertEqual(payload["reasoning_budget_tokens"], 8192)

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


    def test_agent_preserves_original_user_request_budget_across_tool_rounds(self):
        from unittest.mock import patch
        from tool import agent

        original = [
            {"role": "user", "content": "حلل المشروع بالكامل، قارن البدائل، واكتب اختبارات regression خطوة بخطوة."}
        ]
        observed_complexity_messages = []
        responses = [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "id": "call_list_files",
                    "type": "function",
                    "function": {"name": "list_project_files", "arguments": "{}"},
                }],
            },
            {"role": "assistant", "content": "اكتمل الفحص."},
        ]

        def fake_stream(*args, complexity_messages=None, on_delta=None, **kwargs):
            observed_complexity_messages.append(complexity_messages)
            return responses.pop(0)

        with patch.object(agent, "_call_model_stream", side_effect=fake_stream), patch.object(
            agent, "dispatch_tool", return_value={"ok": True, "files": []}
        ):
            result = agent.run_agent(
                LOCAL_ENDPOINT, "", "local-model", original
            )

        self.assertEqual(result, "اكتمل الفحص.")
        self.assertEqual(len(observed_complexity_messages), 2)
        self.assertEqual(observed_complexity_messages[0], original)
        self.assertEqual(observed_complexity_messages[1], original)
        self.assertEqual(
            _model_request_payload(
                LOCAL_ENDPOINT, "local-model",
                original + [
                    {"role": "assistant", "content": ""},
                    {"role": "tool", "tool_call_id": "call_list_files", "content": "tool result"},
                ],
                [], observed_complexity_messages[1],
            )["reasoning_budget_tokens"],
            16384,
        )


    def test_direct_answer_returns_without_dispatching_tools_or_an_extra_model_round(self):
        from unittest.mock import patch
        from tool import agent

        request = [{"role": "user", "content": "ما عاصمة الجزائر؟"}]
        model_calls = []

        def direct_answer(*args, **kwargs):
            model_calls.append(True)
            return {"role": "assistant", "content": "عاصمة الجزائر هي الجزائر."}

        with patch.object(agent, "_call_model_stream", side_effect=direct_answer), patch.object(
            agent, "dispatch_tool"
        ) as dispatch:
            result = agent.run_agent(REMOTE_ENDPOINT, "", "remote-model", request)

        self.assertEqual(result, "عاصمة الجزائر هي الجزائر.")
        self.assertEqual(len(model_calls), 1)
        dispatch.assert_not_called()

    def test_direct_answer_accepts_text_content_parts_without_tool_calls(self):
        from unittest.mock import patch
        from tool import agent

        request = [{"role": "user", "content": "عرّف الذكاء الاصطناعي باختصار"}]
        with patch.object(
            agent, "_call_model_stream",
            return_value={"role": "assistant", "content": [
                {"type": "text", "text": "الذكاء الاصطناعي هو..."}
            ]},
        ), patch.object(agent, "dispatch_tool") as dispatch:
            result = agent.run_agent(REMOTE_ENDPOINT, "", "remote-model", request)

        self.assertEqual(result, "الذكاء الاصطناعي هو...")
        dispatch.assert_not_called()

    def test_empty_direct_answer_fails_explicitly_instead_of_returning_success(self):
        from unittest.mock import patch
        from tool import agent

        request = [{"role": "user", "content": "أجب عن السؤال"}]
        with patch.object(
            agent, "_call_model_stream",
            return_value={"role": "assistant", "content": "   "},
        ), patch.object(agent, "dispatch_tool") as dispatch:
            with self.assertRaisesRegex(ValueError, "empty response"):
                agent.run_agent(REMOTE_ENDPOINT, "", "remote-model", request)

        dispatch.assert_not_called()



if __name__ == "__main__":
    unittest.main()
