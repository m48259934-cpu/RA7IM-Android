import unittest
from unittest.mock import patch

from tool.agent import run_agent


class RunAgentThinkingEventTests(unittest.TestCase):
    def test_private_reasoning_emits_one_safe_status_event(self):
        events = []

        def fake_model(*args, **kwargs):
            kwargs["on_reasoning_delta"]()
            kwargs["on_reasoning_delta"]()
            kwargs["on_delta"]("الإجابة الظاهرة")
            return {
                "role": "assistant",
                "content": "الإجابة الظاهرة",
                "reasoning_content": "private chain of thought must not reach the client",
            }

        with patch("tool.agent._call_model_stream", side_effect=fake_model):
            result = run_agent(
                "http://127.0.0.1:8081/v1/chat/completions",
                "", "local",
                [{"role": "user", "content": "مرحبا"}],
                on_event=events.append,
            )

        self.assertEqual(result, "الإجابة الظاهرة")
        thinking = [event for event in events if event.get("type") == "thinking_delta"]
        self.assertEqual(len(thinking), 1)
        self.assertEqual(
            thinking[0]["text"],
            "جارٍ تحليل الطلب وترتيب المعلومات قبل صياغة الإجابة.",
        )
        self.assertNotIn(
            "private chain of thought must not reach the client",
            repr(events),
        )
        self.assertEqual(
            [event["text"] for event in events if event.get("type") == "delta"],
            ["الإجابة الظاهرة"],
        )


if __name__ == "__main__":
    unittest.main()
