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

    def test_question_tool_is_registered(self):
        from tool.registry import TOOL_SCHEMAS
        self.assertIn("ask_user_question", [x["function"]["name"] for x in TOOL_SCHEMAS])


if __name__ == "__main__":
    unittest.main()
