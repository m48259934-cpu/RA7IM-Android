import json
import unittest
from unittest.mock import patch

from tool import agent


class FakeJSONResponse:
    headers = {"Content-Type": "application/json"}

    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


class LocalEndpointAuthTests(unittest.TestCase):
    def test_non_streaming_local_endpoint_omits_bearer_header(self):
        response = FakeJSONResponse({
            "choices": [{"message": {"role": "assistant", "content": "ok"}}]
        })
        with patch.object(agent, "_open_request", return_value=response) as opened:
            result = agent._call_model(
                "http://127.0.0.1:11434/v1/chat/completions",
                "", "local-model", [], tools=[]
            )

        request = opened.call_args.args[0]
        self.assertFalse(request.has_header("Authorization"))
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["max_tokens"], 1024)
        self.assertNotIn("stream", payload)
        self.assertEqual(result["content"], "ok")

    def test_streaming_local_endpoint_omits_bearer_header(self):
        class FakeSSE:
            headers = {"Content-Type": "text/event-stream"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                events = [
                    {"choices": [{"delta": {"role": "assistant", "content": "ok"}}]}
                ]
                return iter(
                    [("data: " + json.dumps(event) + "\n").encode("utf-8") for event in events]
                    + [b"data: [DONE]\n"]
                )

        response = FakeSSE()
        with patch.object(agent, "_open_request", return_value=response) as opened:
            result = agent._call_model_stream(
                "http://127.0.0.1:11434/v1/chat/completions",
                "", "local-model", [], tools=[]
            )

        request = opened.call_args.args[0]
        self.assertFalse(request.has_header("Authorization"))
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["max_tokens"], 1024)
        self.assertTrue(payload["stream"])
        self.assertEqual(result["content"], "ok")


    def test_internal_user_messages_do_not_inflate_stream_budget(self):
        class FakeSSE:
            headers = {"Content-Type": "text/event-stream"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                event = {"choices": [{"delta": {"role": "assistant", "content": "ok"}}]}
                return iter(
                    [("data: " + json.dumps(event) + "\\n").encode("utf-8")]
                    + [b"data: [DONE]\\n"]
                )

        conversation = [{"role": "user", "content": "مرحبا"}]
        history_with_internal_prompt = conversation + [{
            "role": "user",
            "content": "تعليمات داخلية طويلة: حلل ونفذ وراجع عدة ملفات بالتفصيل",
        }]
        with patch.object(agent, "_open_request", return_value=FakeSSE()) as opened:
            agent._call_model_stream(
                "http://127.0.0.1:11434/v1/chat/completions",
                "", "local-model", history_with_internal_prompt, tools=[],
                complexity_messages=conversation,
            )

        payload = json.loads(opened.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(payload["max_tokens"], 512)

    def test_local_endpoint_receives_tool_schemas_and_auto_tool_choice(self):
        response = FakeJSONResponse({
            "choices": [{"message": {"role": "assistant", "content": "ok"}}]
        })
        schemas = [{
            "type": "function",
            "function": {
                "name": "read_project_file",
                "description": "Read a project file",
                "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}
            }
        }]
        with patch.object(agent, "_open_request", return_value=response) as opened:
            agent._call_model(
                "http://127.0.0.1:11434/v1/chat/completions",
                "", "local-model", [], tools=schemas
            )

        payload = json.loads(opened.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(payload["model"], "local-model")
        self.assertEqual(payload["tools"], schemas)
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertEqual(payload["max_tokens"], 1024)

    def test_local_streaming_endpoint_reassembles_tool_call_without_auth(self):
        class FakeSSE:
            headers = {"Content-Type": "text/event-stream"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                events = [
                    {"choices": [{"delta": {"tool_calls": [{
                        "index": 0, "id": "call_local", "type": "function",
                        "function": {"name": "write_project_file", "arguments": '{"path":'}
                    }]}}]},
                    {"choices": [{"delta": {"tool_calls": [{
                        "index": 0,
                        "function": {"name": "file", "arguments": "README.md\"}"}
                    }]}}]},
                ]
                return iter(
                    [("data: " + json.dumps(event) + "\n").encode("utf-8") for event in events]
                    + [b"data: [DONE]\n"]
                )

        schemas = [{
            "type": "function",
            "function": {
                "name": "read_project_file",
                "description": "Read a project file",
                "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}
            }
        }]
        with patch.object(agent, "_open_request", return_value=FakeSSE()) as opened:
            result = agent._call_model_stream(
                "http://127.0.0.1:11434/v1/chat/completions",
                "", "local-model", [], tools=schemas
            )

        request = opened.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertFalse(request.has_header("Authorization"))
        self.assertEqual(payload["tools"], schemas)
        self.assertEqual(payload["max_tokens"], 1024)
        self.assertTrue(payload["stream"])
        self.assertEqual(result["tool_calls"][0]["id"], "call_local")
        self.assertEqual(result["tool_calls"][0]["function"]["name"], "read_project_file")
        self.assertEqual(
            json.loads(result["tool_calls"][0]["function"]["arguments"]),
            {"path": "README.md"}
        )

    def test_hosted_endpoint_keeps_bearer_header(self):
        response = FakeJSONResponse({
            "choices": [{"message": {"role": "assistant", "content": "ok"}}]
        })
        with patch.object(agent, "_open_request", return_value=response) as opened:
            agent._call_model(
                "https://provider.example/v1/chat/completions",
                "test-token", "hosted-model", [], tools=[]
            )

        request = opened.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer test-token")

    def test_streaming_length_finish_reason_rejects_partial_tool_call(self):
        class FakeSSE:
            headers = {"Content-Type": "text/event-stream"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __iter__(self):
                events = [
                    {"choices": [{"delta": {"tool_calls": [{
                        "index": 0, "id": "call_truncated", "type": "function",
                        "function": {"name": "write_project_file", "arguments": '{"path":'}
                    }]}, "finish_reason": None}]},
                    {"choices": [{"delta": {}, "finish_reason": "length"}]},
                ]
                return iter(
                    [("data: " + json.dumps(event) + "\n").encode("utf-8") for event in events]
                    + [b"data: [DONE]\n"]
                )

        with patch.object(agent, "_open_request", return_value=FakeSSE()):
            with self.assertRaisesRegex(ValueError, "token limit"):
                agent._call_model_stream(
                    "http://127.0.0.1:11434/v1/chat/completions",
                    "", "local-model", [], tools=[]
                )



if __name__ == "__main__":
    unittest.main()
