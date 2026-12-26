import unittest
from unittest.mock import patch

from tool.agent import _call_model_stream


class FakeStreamingResponse:
    def __init__(self, lines):
        self.headers = {"Content-Type": "text/event-stream"}
        self.lines = [line.encode("utf-8") for line in lines]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def __iter__(self):
        return iter(self.lines)


class ModelStreamParserTests(unittest.TestCase):
    def test_malformed_data_event_rejects_entire_stream(self):
        response = FakeStreamingResponse([
            'data: {"choices":[{"delta":{"content":"partial"}}]}\n',
            'data: {malformed provider event}\n',
            'data: [DONE]\n',
        ])

        with patch("tool.agent._open_request", return_value=response):
            with self.assertRaisesRegex(ValueError, "malformed JSON data"):
                _call_model_stream(
                    "https://provider.example/v1/chat/completions",
                    "", "model", [{"role": "user", "content": "run"}],
                )

    def test_invalid_choice_and_delta_shapes_reject_stream(self):
        malformed_events = (
            ('{"choices":{}}', "choices must be a list"),
            ('{"choices":["not-an-object"]}', "choice must be an object"),
            ('{"choices":[{"delta":"not-an-object"}]}', "delta must be an object"),
        )
        for event, expected_error in malformed_events:
            with self.subTest(event=event):
                response = FakeStreamingResponse([
                    "data: " + event + "\\n",
                    "data: [DONE]\\n",
                ])
                with patch("tool.agent._open_request", return_value=response):
                    with self.assertRaisesRegex(ValueError, expected_error):
                        _call_model_stream(
                            "https://provider.example/v1/chat/completions",
                            "", "model", [{"role": "user", "content": "run"}],
                        )

    def test_valid_stream_reassembles_content_and_finish(self):
        response = FakeStreamingResponse([
            'data: {"choices":[{"delta":{"role":"assistant","content":"hello"},"finish_reason":"stop"}]}\n',
            'data: [DONE]\n',
        ])

        with patch("tool.agent._open_request", return_value=response):
            message = _call_model_stream(
                "https://provider.example/v1/chat/completions",
                "", "model", [{"role": "user", "content": "hello"}],
            )

        self.assertEqual(message["role"], "assistant")
        self.assertEqual(message["content"], "hello")


if __name__ == "__main__":
    unittest.main()
