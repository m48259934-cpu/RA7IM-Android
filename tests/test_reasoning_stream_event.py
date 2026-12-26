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
            yield ("data: " + json.dumps(chunk) + "\n\n").encode()
        yield b"data: [DONE]\n\n"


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
        self.assertEqual(reasoning_token_budget([{"role": "user", "content": "اشرح لي ما هو DNS"}]), 8192)
        self.assertEqual(reasoning_token_budget([{
            "role": "user",
            "content": "حلل البنية، قارن البدائل، نفذ التعديلات، واكتب اختبارات شاملة خطوة بخطوة."
        }]), 16384)


    def test_agent_emits_one_safe_progress_notice_for_multiple_reasoning_chunks(self):
        from tool import agent

        events = []

        def fake_stream(*args, on_reasoning_delta=None, on_delta=None, **kwargs):
            if on_reasoning_delta:
                on_reasoning_delta()
                on_reasoning_delta()
            if on_delta:
                on_delta("الإجابة")
            return {"role": "assistant", "content": "الإجابة"}

        with patch.object(agent, "_call_model_stream", side_effect=fake_stream):
            result = agent.run_agent(
                "https://example.invalid", "", "model",
                [{"role": "user", "content": "اشرح"}],
                on_event=events.append,
            )

        self.assertEqual(result, "الإجابة")
        notices = [event for event in events if event.get("type") == "thinking_delta"]
        self.assertEqual(len(notices), 1)
        self.assertEqual(
            notices[0]["text"],
            "جارٍ تحليل الطلب وترتيب المعلومات قبل صياغة الإجابة."
        )
        self.assertNotIn("reasoning_content", notices[0])


    def test_non_sse_fallback_streams_only_visible_answer_once(self):
        import json

        class NonStreamingResponse:
            headers = {"Content-Type": "application/json"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({
                    "choices": [{
                        "message": {
                            "role": "assistant",
                            "content": "الرد الكامل",
                            "reasoning_content": "سر داخلي لا يعرض",
                        }
                    }]
                }).encode("utf-8")

        visible = []
        reasoning = []
        with patch("tool.agent._open_request", return_value=NonStreamingResponse()):
            message = _call_model_stream(
                "https://provider.example/v1/chat/completions",
                "", "model", [{"role": "user", "content": "اشرح"}],
                tools=[], on_delta=visible.append,
                on_reasoning_delta=lambda: reasoning.append("started"),
            )

        self.assertEqual(visible, ["الرد الكامل"])
        self.assertEqual(reasoning, ["started"])
        self.assertEqual(message["content"], "الرد الكامل")
        self.assertNotIn("سر داخلي لا يعرض", "".join(visible))

    def test_reasoning_and_provider_signatures_never_enter_visible_delta(self):
        import json

        class MetadataSSE:
            headers = {"Content-Type": "text/event-stream"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                chunks = [
                    {"choices": [{"delta": {
                        "reasoning_content": "PRIVATE-REASONING",
                        "thought_signature": "PRIVATE-SIGNATURE",
                    }}]},
                    {"choices": [{"delta": {"content": "visible"}}]},
                ]
                for item in chunks:
                    yield ("data: " + json.dumps(item) + "\n").encode("utf-8")
                yield b"data: [DONE]\n"

        visible = []
        notices = []
        with patch("tool.agent._open_request", return_value=MetadataSSE()):
            message = _call_model_stream(
                "https://provider.example/v1/chat/completions",
                "", "model", [{"role": "user", "content": "اشرح"}],
                tools=[], on_delta=visible.append,
                on_reasoning_delta=lambda: notices.append("started"),
            )

        self.assertEqual(visible, ["visible"])
        self.assertEqual(notices, ["started"])
        self.assertNotIn("PRIVATE-REASONING", "".join(visible))
        self.assertNotIn("PRIVATE-SIGNATURE", "".join(visible))
        self.assertEqual(message["thought_signature"], "PRIVATE-SIGNATURE")


if __name__ == "__main__":
    unittest.main()
