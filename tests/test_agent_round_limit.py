import unittest
from unittest.mock import patch

from tool.agent import MAX_ROUNDS, run_agent


class AgentRoundLimitTests(unittest.TestCase):
    def test_agent_stops_after_25_tool_rounds_with_visible_message(self):
        tool_turn = {
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "id": "call-1",
                "type": "function",
                "function": {"name": "not_a_registered_tool", "arguments": "{}"},
            }],
        }
        events = []
        with patch("tool.agent._call_model_stream", return_value=tool_turn) as model:
            result = run_agent(
                "http://127.0.0.1:8081/v1/chat/completions",
                "",
                "test-model",
                [{"role": "user", "content": "test"}],
                on_event=events.append,
            )

        self.assertEqual(MAX_ROUNDS, 25)
        self.assertEqual(model.call_count, 25)
        self.assertIn("الحد الأقصى لجولات الوكيل", result)
        self.assertTrue(any(
            event.get("type") == "delta"
            and "الحد الأقصى لجولات الوكيل" in event.get("text", "")
            for event in events
        ))


if __name__ == "__main__":
    unittest.main()
