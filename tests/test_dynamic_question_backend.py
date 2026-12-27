import unittest
from unittest.mock import patch

from tool.agent import _normalize_user_question, run_agent


class DynamicQuestionBackendTests(unittest.TestCase):
    def test_valid_question_and_options_are_normalized(self):
        result = _normalize_user_question({"question": " ما اللغة؟ ", "options": ["العربية", "English", "العربية"]})
        self.assertEqual(result, {"question": "ما اللغة؟", "options": ["العربية", "English"]})

    def test_empty_question_is_rejected(self):
        with self.assertRaises(ValueError):
            _normalize_user_question({"question": "  "})

    def test_too_many_options_are_rejected(self):
        with self.assertRaises(ValueError):
            _normalize_user_question({"question": "اختيار؟", "options": [str(i) for i in range(9)]})

    def test_agent_emits_question_and_pauses_until_next_user_turn(self):
        call = {"id": "call_q1", "type": "function", "function": {
            "name": "ask_user_question",
            "arguments": '{"question":"ما اللغة المطلوبة؟","options":["العربية","English"]}'
        }}
        events = []
        with patch("tool.agent._call_model_stream", return_value={"role": "assistant", "content": "", "tool_calls": [call]}) as model:
            result = run_agent("unused", "unused", "unused", [{"role": "user", "content": "أنشئ فيديو"}], on_event=events.append)
        self.assertTrue(result["awaiting_user"])
        self.assertEqual(result["reply"], "")
        self.assertEqual([e for e in events if e.get("type") == "question"], [{"type": "question", "question": "ما اللغة المطلوبة؟", "options": ["العربية", "English"]}])
        model.assert_called_once()

    def test_question_event_carries_the_assessed_task_reference(self):
        assess_call = {"id": "call_assess", "type": "function", "function": {
            "name": "assess_skill_for_task",
            "arguments": '{"skill_id":"synthetic-skill","available_inputs":[]}'
        }}
        question_call = {"id": "call_q2", "type": "function", "function": {
            "name": "ask_user_question",
            "arguments": '{"question":"ما لغة التعليق الصوتي؟"}'
        }}
        events = []
        with (
            patch("tool.agent._call_model_stream", side_effect=[
                {"role": "assistant", "content": "", "tool_calls": [assess_call]},
                {"role": "assistant", "content": "", "tool_calls": [question_call]},
            ]),
            patch("tool.agent.dispatch_tool", return_value={
                "task_card": {
                    "task_id": "a" * 32,
                    "skill_id": "synthetic-skill",
                    "state": "review_required",
                    "plan_status": "partially_ready",
                }
            }),
            patch("tool.agent._read_skill_document_bundle", return_value=[
                {"path": "SKILL.md", "total_chars": 12, "eof": True, "trust": "untrusted"}
            ]),
        ):
            result = run_agent(
                "unused", "unused", "unused",
                [{"role": "user", "content": "أنشئ فيديو"}],
                extra_handlers={"read_skill_source_file": lambda **kwargs: {}},
                on_event=events.append,
            )
        self.assertTrue(result["awaiting_user"])
        question_events = [event for event in events if event.get("type") == "question"]
        self.assertEqual(len(question_events), 1)
        self.assertEqual(question_events[0]["task_id"], "a" * 32)
        self.assertEqual(question_events[0]["skill_id"], "synthetic-skill")


    def test_followup_question_keeps_existing_task_reference_before_reassessment(self):
        task_id = "a" * 32
        skill_id = "synthetic-skill"
        call = {"id": "call_followup_q", "type": "function", "function": {
            "name": "ask_user_question",
            "arguments": '{"question":"ما المقاس؟"}'
        }}
        events = []
        with patch("tool.agent._call_model_stream", return_value={
            "role": "assistant", "content": "", "tool_calls": [call]
        }):
            result = run_agent(
                "unused", "unused", "unused",
                [{"role": "user", "content": "إجابة السؤال السابق"}],
                question_task_reference={"task_id": task_id, "skill_id": skill_id},
                on_event=events.append,
            )
        self.assertTrue(result["awaiting_user"])
        question = next(event for event in events if event.get("type") == "question")
        self.assertEqual(question["task_id"], task_id)
        self.assertEqual(question["skill_id"], skill_id)

    def test_question_without_assessed_task_has_no_task_reference(self):
        call = {"id": "call_q3", "type": "function", "function": {
            "name": "ask_user_question",
            "arguments": '{"question":"ما اللغة؟"}'
        }}
        events = []
        with patch("tool.agent._call_model_stream", return_value={
            "role": "assistant", "content": "", "tool_calls": [call]
        }):
            run_agent("unused", "unused", "unused", [{"role": "user", "content": "ابدأ"}], on_event=events.append)
        event = next(event for event in events if event.get("type") == "question")
        self.assertNotIn("task_id", event)

    def test_system_prompt_maps_answers_to_inputs_and_reuses_partial_task(self):
        from assistant.server import SYSTEM_PROMPT
        from tool.registry import TOOL_SCHEMAS

        self.assertIn('بصيغة "اسم المتطلب الكامل: إجابة المستخدم"', SYSTEM_PROMPT)
        self.assertIn("لا تعِد السؤال نفسه بعد الإجابة عنه", SYSTEM_PROMPT)
        self.assertIn("أرسل task_id نفسه", SYSTEM_PROMPT)
        assess = next(
            item["function"] for item in TOOL_SCHEMAS
            if item["function"]["name"] == "assess_skill_for_task"
        )
        self.assertIn("task_id", assess["parameters"]["properties"])
        self.assertNotIn("task_id", assess["parameters"].get("required", []))

    def test_followup_reference_is_only_taken_from_the_immediately_previous_question(self):
        from assistant.server import _latest_followup_task_reference

        task_id = "a" * 32
        messages = [
            {"role": "user", "content": "أنشئ فيديو"},
            {"role": "assistant", "content": "ما اللغة؟\\nمرجع المهمة الحالي: task_id=" + task_id + "; skill_id=synthetic-skill"},
            {"role": "user", "content": "العربية"},
        ]
        self.assertEqual(
            _latest_followup_task_reference(messages),
            {"task_id": task_id, "skill_id": "synthetic-skill"},
        )

        # A fresh request after an intervening assistant response must not reuse
        # a stale task reference from an older clarification.
        messages.extend([
            {"role": "assistant", "content": "تم استكمال المهمة السابقة."},
            {"role": "user", "content": "ابدأ مهمة جديدة"},
        ])
        self.assertIsNone(_latest_followup_task_reference(messages))

    def test_question_tool_is_registered(self):
        from tool.registry import TOOL_SCHEMAS
        self.assertIn("ask_user_question", [x["function"]["name"] for x in TOOL_SCHEMAS])


    def test_ask_user_input_alias_is_registered_and_pauses_for_the_answer(self):
        from tool.registry import TOOL_SCHEMAS, validate_tool_arguments

        names = [item["function"]["name"] for item in TOOL_SCHEMAS]
        self.assertIn("ask_user_input", names)
        validate_tool_arguments("ask_user_input", {
            "question": "ما اللغة المطلوبة؟",
            "options": ["العربية", "English"],
        })
        call = {"id": "call_input_1", "type": "function", "function": {
            "name": "ask_user_input",
            "arguments": '{"question":"ما اللغة المطلوبة؟","options":["العربية","English"]}'
        }}
        events = []
        with patch("tool.agent._call_model_stream", return_value={
            "role": "assistant", "content": "", "tool_calls": [call]
        }) as model:
            result = run_agent(
                "unused", "unused", "unused",
                [{"role": "user", "content": "أنشئ فيديو"}],
                on_event=events.append,
            )
        self.assertTrue(result["awaiting_user"])
        self.assertEqual(result["reply"], "")
        self.assertEqual(
            [event for event in events if event.get("type") == "question"],
            [{"type": "question", "question": "ما اللغة المطلوبة؟", "options": ["العربية", "English"]}],
        )
        model.assert_called_once()

    def test_ask_user_input_schema_rejects_unknown_fields(self):
        from tool.registry import validate_tool_arguments
        with self.assertRaises(ValueError):
            validate_tool_arguments("ask_user_input", {
                "question": "ما اللغة؟", "unknown": True
            })


if __name__ == "__main__":
    unittest.main()
