import unittest
from unittest.mock import patch

from tool.agent import _call_model_stream, reasoning_token_budget


class FakeSSE:
    headers = {"Content-Type": "text/event-stream"}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def __iter__(self):
        import json
        chunks = [
            {"choices": [{"delta": {"role": "assistant"}}]},
            {"choices": [{"delta": {"reasoning_content": "private reasoning"}}]},
            {"choices": [{"delta": {"content": "Visible answer"}}]},
        ]
        for chunk in chunks:
            yield ("data: " + json.dumps(chunk) + "\\n\\n").encode()
        yield b"data: [DONE]\\n\\n"


class ReasoningStreamEventTests(unittest.TestCase):
    def test_reasoning_chunk_uses_separate_callback_not_answer_delta(self):
        reasoning = []
        visible = []
        with patch("tool.agent._open_request", return_value=FakeSSE()):
            message = _call_model_stream(
                "http://127.0.0.1:8081/v1/chat/completions",
                "", "local", [{"role": "user", "content": "اشرح"}],
                tools=[], on_delta=visible.append,
                on_reasoning_delta=lambda: reasoning.append("reasoning"),
            )
        self.assertEqual(reasoning, ["reasoning"])
        self.assertEqual(visible, ["Visible answer"])
        self.assertEqual(message["content"], "Visible answer")
        self.assertEqual(message["reasoning_content"], "private reasoning")

    def test_budget_scales_with_request_complexity(self):
        self.assertEqual(reasoning_token_budget([{"role": "user", "content": "مرحبا"}]), 2048)
        self.assertEqual(reasoning_token_budget([{
            "role": "user",
            "content": "حلل البنية، قارن البدائل، نفذ التعديلات، واكتب اختبارات شاملة خطوة بخطوة."
        }]), 16384)


if __name__ == "__main__":
    unittest.main()
