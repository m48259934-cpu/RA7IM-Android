import json
import unittest
from unittest.mock import patch

from tool.agent import run_agent


class SpecialistReviewIntegrationTests(unittest.TestCase):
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

        def model_turn(endpoint, key, model, history, tools=None, on_delta=None):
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
