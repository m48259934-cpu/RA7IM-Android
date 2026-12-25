import json
import unittest
from unittest.mock import patch

from tool.agent import run_agent


class SpecialistReviewIntegrationTests(unittest.TestCase):
    def test_delegation_cannot_be_batched_with_other_tools(self):
        from tool.agent import run_agent
        delegate = {"id": "delegate", "type": "function", "function": {
            "name": "delegate_to_specialist", "arguments": json.dumps({
                "goal": "حلل", "context": "سياق", "constraints": [],
                "expected_output": "نتيجة"
            }, ensure_ascii=False)}}
        other = {"id": "other", "type": "function", "function": {
            "name": "search_web", "arguments": json.dumps({"query": "example"})}}
        dispatched = []
        turns = {"count": 0}
        def model_turn(*args, **kwargs):
            turns["count"] += 1
            if turns["count"] == 1:
                return {"role": "assistant", "content": None, "tool_calls": [delegate, other]}
            return {"role": "assistant", "content": "تم رفض دفعة التفويض المختلطة."}
        with patch("tool.agent._call_model_stream", side_effect=model_turn), patch(
            "tool.agent.dispatch_tool", side_effect=lambda name, *a, **k: dispatched.append(name)
        ):
            result = run_agent("https://rahim.invalid/v1/chat/completions", "", "rahim",
                [{"role": "user", "content": "اختبر التفويض"}], extra_handlers={
                    "delegate_to_specialist": lambda **kwargs: {"ok": True},
                    "search_web": lambda **kwargs: {"ok": True}
                })
        self.assertEqual(dispatched, [])
        self.assertIn("تم رفض دفعة التفويض المختلطة", result)

    def test_project_file_write_cannot_be_batched_with_other_tools(self):
        write_call = {"id": "write", "type": "function", "function": {
            "name": "write_project_file", "arguments": json.dumps({
                "path": "storage/projects/should_not_exist.txt",
                "content": "blocked"
            })}}
        other_call = {"id": "read", "type": "function", "function": {
            "name": "list_project_files", "arguments": json.dumps({})}}
        dispatched = []
        turns = {"count": 0}

        def model_turn(*args, **kwargs):
            turns["count"] += 1
            if turns["count"] == 1:
                return {"role": "assistant", "content": None,
                        "tool_calls": [write_call, other_call]}
            return {"role": "assistant", "content": "تم رفض دفعة الكتابة المختلطة."}

        with patch("tool.agent._call_model_stream", side_effect=model_turn), patch(
            "tool.agent.dispatch_tool",
            side_effect=lambda name, *a, **k: dispatched.append(name)
        ):
            result = run_agent(
                "https://rahim.invalid/v1/chat/completions", "", "rahim",
                [{"role": "user", "content": "اختبر عزل الكتابة"}]
            )

        self.assertEqual(dispatched, [])
        self.assertIn("تم رفض دفعة الكتابة المختلطة", result)

    def test_rahim_reviews_specialist_result_before_final_answer(self):
        captured_histories = []
        tool_call = {
            "id": "call_delegate_1",
            "type": "function",
            "function": {
                "name": "delegate_to_specialist",
                "arguments": json.dumps({
                    "goal": "حلل خطة التنفيذ",
                    "context": "سياق الاختبار",
                    "constraints": ["لا تدّع تنفيذًا"],
                    "expected_output": "مراجعة ومخاطر",
                }, ensure_ascii=False),
            },
        }

        def model_turn(endpoint, key, model, history, tools=None, on_delta=None, on_reasoning_delta=None, complexity_messages=None):
            captured_histories.append(list(history))
            if len(captured_histories) == 1:
                return {"role": "assistant", "content": None, "tool_calls": [tool_call]}
            return {"role": "assistant", "content": "راجعت النتيجة؛ هي توصيات ولم يثبت تنفيذها."}

        specialist_result = {
            "ok": True,
            "specialist": "MORYATYX5.6",
            "delegation_depth": 1,
            "tool_access": False,
            "review_required": True,
            "result": "خطة مقترحة دون تنفيذ فعلي.",
        }

        with patch("tool.agent._call_model_stream", side_effect=model_turn), patch(
            "tool.agent.dispatch_tool", return_value=specialist_result
        ) as dispatch:
            answer = run_agent(
                "https://rahim.invalid/v1/chat/completions",
                "", "rahim", [{"role": "user", "content": "راجع الخطة"}],
                extra_handlers={"delegate_to_specialist": lambda **kwargs: specialist_result},
            )

        self.assertIn("راجعت النتيجة", answer)
        dispatch.assert_called_once()
        self.assertEqual(len(captured_histories), 2)
        second_history = captured_histories[1]
        self.assertTrue(any(
            item.get("role") == "tool"
            and "خطة مقترحة دون تنفيذ فعلي" in item.get("content", "")
            for item in second_history
        ))
        self.assertTrue(any(
            item.get("role") == "user"
            and "مراجعة داخلية إلزامية من RAHIM" in item.get("content", "")
            for item in second_history
        ))


if __name__ == "__main__":
    unittest.main()
