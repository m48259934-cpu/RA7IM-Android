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


    def test_tool_loop_keeps_original_user_request_for_every_round(self):
        tool_turn = {
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "id": "call-1",
                "type": "function",
                "function": {"name": "not_a_registered_tool", "arguments": "{}"},
            }],
        }
        final_turn = {"role": "assistant", "content": "تمت المراجعة."}
        original_messages = [
            {"role": "user", "content": "مرحبا"}
        ]
        with patch("tool.agent._call_model_stream", side_effect=[tool_turn, final_turn]) as model:
            result = run_agent(
                "http://127.0.0.1:8081/v1/chat/completions",
                "",
                "test-model",
                original_messages,
            )

        self.assertEqual(result, "تمت المراجعة.")
        self.assertEqual(model.call_count, 2)
        first_context = model.call_args_list[0].kwargs["complexity_messages"]
        second_context = model.call_args_list[1].kwargs["complexity_messages"]
        self.assertEqual(first_context, original_messages)
        self.assertEqual(second_context, original_messages)
        self.assertEqual(first_context, second_context)
        second_history = model.call_args_list[1].args[3]
        self.assertEqual(
            [item["role"] for item in second_history],
            ["system", "user", "assistant", "tool"],
        )


if __name__ == "__main__":
    unittest.main()
