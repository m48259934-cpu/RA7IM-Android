import json
import unittest
from unittest.mock import patch

from tool import agent


class FakeResponse:
    def __init__(self, events, done=True):
        self.headers = {"Content-Type": "text/event-stream"}
        self._lines = [
            ("data: " + json.dumps(event) + "\n").encode("utf-8")
            for event in events
        ] + ([b"data: [DONE]\n"] if done else [])

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def __iter__(self):
        return iter(self._lines)


def chunk(tool_calls):
    return {"choices": [{"delta": {"tool_calls": tool_calls}}]}


class AgentStreamReassemblyTests(unittest.TestCase):
    def invoke_stream(self, events):
        response = FakeResponse(events)
        with patch.object(agent, "_open_request", return_value=response):
            return agent._call_model_stream(
                "https://example.invalid", "key", "model", []
            )

    def test_idless_fragments_continue_the_single_identified_call(self):
        message = self.invoke_stream([
            chunk([{
                "id": "call_1",
                "type": "function",
                "function": {"name": "read_", "arguments": "{\"path\":"}
            }]),
            chunk([{
                "function": {"name": "file", "arguments": "\"SKILL.md\"}"}
            }]),
        ])
        self.assertEqual(len(message["tool_calls"]), 1)
        call = message["tool_calls"][0]
        self.assertEqual(call["id"], "call_1")
        self.assertEqual(call["function"]["name"], "read_file")
        self.assertEqual(
            json.loads(call["function"]["arguments"]),
            {"path": "SKILL.md"}
        )

    def test_mixed_index_types_do_not_break_reassembly_order(self):
        message = self.invoke_stream([
            chunk([{
                "index": 0, "id": "call_0",
                "function": {"name": "first", "arguments": "{}"}
            }]),
            chunk([{
                "index": "second", "id": "call_1",
                "function": {"name": "second", "arguments": "{}"}
            }]),
        ])
        self.assertEqual(
            [item["id"] for item in message["tool_calls"]],
            ["call_0", "call_1"]
        )


    def test_provider_tool_call_metadata_is_preserved_for_followup_turn(self):
        message = self.invoke_stream([
            chunk([{
                "index": 0,
                "id": "call_gemini",
                "type": "function",
                "thought_signature": "opaque-provider-signature",
                "function": {
                    "name": "list_engine_files",
                    "arguments": '{"directory":"assistant","limit":1}',
                    "provider_metadata": {"routing": "preserved"},
                },
            }]),
        ])
        call = message["tool_calls"][0]
        self.assertEqual(call["thought_signature"], "opaque-provider-signature")
        self.assertEqual(
            call["function"]["provider_metadata"], {"routing": "preserved"}
        )
        self.assertEqual(call["function"]["name"], "list_engine_files")
        self.assertEqual(
            json.loads(call["function"]["arguments"]),
            {"directory": "assistant", "limit": 1},
        )

    def test_stream_without_done_marker_is_rejected_as_incomplete(self):
        response = FakeResponse([
            {"choices": [{"delta": {"content": "إجابة مبتورة"}}]}
        ], done=False)
        with patch.object(agent, "_open_request", return_value=response):
            with self.assertRaisesRegex(ValueError, "response is incomplete"):
                agent._call_model_stream(
                    "https://example.invalid", "key", "model", []
                )

    def test_length_finish_reason_rejects_truncated_tool_arguments_even_with_done(self):
        response = FakeResponse([
            {"choices": [{
                "delta": {"tool_calls": [{
                    "index": 0,
                    "id": "call_partial",
                    "function": {"name": "execute_skill_stage", "arguments": '{"stage_id":'}
                }]},
                "finish_reason": "length",
            }]}
        ])
        with patch.object(agent, "_open_request", return_value=response):
            with self.assertRaisesRegex(ValueError, "token limit"):
                agent._call_model_stream(
                    "https://example.invalid", "key", "model", []
                )

    def test_content_filter_finish_reason_is_not_reported_as_complete(self):
        response = FakeResponse([
            {"choices": [{
                "delta": {"content": "partial"},
                "finish_reason": "content_filter",
            }]}
        ])
        with patch.object(agent, "_open_request", return_value=response):
            with self.assertRaisesRegex(ValueError, "content filter"):
                agent._call_model_stream(
                    "https://example.invalid", "key", "model", []
                )

    def test_usage_only_chunk_does_not_break_following_content(self):
        response = FakeResponse([
            {"choices": [], "usage": {"completion_tokens": 4}},
            {"choices": [{"delta": {"content": "complete"}}]},
        ])
        with patch.object(agent, "_open_request", return_value=response):
            message = agent._call_model_stream(
                "https://example.invalid", "key", "model", []
            )
        self.assertEqual(message["content"], "complete")

    def test_provider_stream_error_is_rejected(self):
        response = FakeResponse([{"error": {"message": "model overloaded"}}])
        with patch.object(agent, "_open_request", return_value=response):
            with self.assertRaisesRegex(ValueError, "stream returned an error"):
                agent._call_model_stream(
                    "https://example.invalid", "key", "model", []
                )

    def test_event_persistence_failure_aborts_agent_before_model_call(self):
        callback = unittest.mock.Mock(side_effect=RuntimeError("sqlite write failed"))
        with patch.object(agent, "_call_model_stream") as model_call:
            with self.assertRaisesRegex(RuntimeError, "sqlite write failed"):
                agent.run_agent(
                    "https://example.invalid", "key", "model",
                    [{"role": "user", "content": "hello"}],
                    on_event=callback,
                )
        model_call.assert_not_called()

    def test_client_disconnect_does_not_abort_agent(self):
        with patch.object(agent, "_call_model_stream", return_value={"content": "answer"}):
            result = agent.run_agent(
                "https://example.invalid", "key", "model",
                [{"role": "user", "content": "hello"}],
                on_event=lambda event: (_ for _ in ()).throw(BrokenPipeError()),
            )
        self.assertEqual(result, "answer")

    def test_ambiguous_idless_fragment_is_rejected(self):
        response = FakeResponse([
            chunk([
                {"index": 0, "id": "call_0",
                 "function": {"name": "first", "arguments": ""}},
                {"index": 1, "id": "call_1",
                 "function": {"name": "second", "arguments": ""}},
            ]),
            chunk([{"function": {"arguments": "{}"}}]),
        ])
        with patch.object(agent, "_open_request", return_value=response):
            with self.assertRaisesRegex(ValueError, "Ambiguous streamed tool-call"):
                agent._call_model_stream(
                    "https://example.invalid", "key", "model", []
                )


if __name__ == "__main__":
    unittest.main()
