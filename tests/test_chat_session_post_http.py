import http.client
import json
import tempfile
import threading
import unittest
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from assistant import server
from tool import chat_session_store


class ChatSessionPostHttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "sessions.sqlite3"
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.host = "127.0.0.1:" + str(self.httpd.server_port)
        self.host_patch = patch.object(
            server, "ALLOWED_LOCAL_HOSTS",
            set(server.ALLOWED_LOCAL_HOSTS) | {self.host},
        )
        self.db_patch = patch.object(chat_session_store, "DB_PATH", self.db)
        self.host_patch.start()
        self.db_patch.start()
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.request_id = uuid.uuid4().hex
        self.conversation_id = uuid.uuid4().hex
        self.payload = {
            "request_id": self.request_id,
            "conversation_id": self.conversation_id,
            "messages": [{"role": "user", "content": "hello"}],
        }
        self.config_patch = patch.object(
            server, "load_model_config",
            return_value=SimpleNamespace(
                api_key="test-key", endpoint="https://example.invalid/v1",
                model="test-model", configured=True,
            ),
        )
        self.agent_patch = patch.object(server, "run_agent")
        self.config_patch.start()
        self.agent = self.agent_patch.start()
        self.agent.side_effect = self.fake_agent

    def fake_agent(self, **kwargs):
        kwargs["on_event"]({"type": "delta", "text": "hello"})
        return {"task_cards": [], "awaiting_user": False}

    def tearDown(self):
        self.agent_patch.stop()
        self.config_patch.stop()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.db_patch.stop()
        self.host_patch.stop()
        self.temp.cleanup()

    def post_chat(self, payload):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.httpd.server_port, timeout=5
        )
        body = json.dumps(payload).encode("utf-8")
        connection.request(
            "POST", "/api/chat/stream", body=body,
            headers={
                "Host": self.host,
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
            },
        )
        response = connection.getresponse()
        status = response.status
        if status == 200:
            chunks = []
            while True:
                line = response.readline()
                if not line:
                    break
                decoded = line.decode("utf-8").strip()
                if decoded.startswith("id: "):
                    chunks.append(decoded)
                elif decoded.startswith("data: "):
                    chunks.append(decoded[6:])
                    try:
                        event = json.loads(decoded[6:])
                    except json.JSONDecodeError:
                        continue
                    if event.get("type") in {"done", "error"}:
                        break
            result = "\\n".join(chunks)
        else:
            result = response.read().decode("utf-8")
        connection.close()
        return status, result

    def test_post_repeated_request_id_returns_conflict_without_reexecuting_agent(self):
        status, stream = self.post_chat(self.payload)
        self.assertEqual(status, 200)
        self.assertIn('"type":"done"', stream)
        self.assertIn("id: 1", stream)
        self.assertIn("id: 2", stream)
        self.assertEqual(self.agent.call_count, 1)

        status, body = self.post_chat(self.payload)
        self.assertEqual(status, 409)
        self.assertIn(self.request_id, body)
        self.assertEqual(self.agent.call_count, 1)
        # The SSE done frame is flushed just before the handler finalizes
        # the durable session; wait for that final write rather than racing it.
        import time
        deadline = time.monotonic() + 2
        session = chat_session_store.get_session(self.request_id)
        while session["state"] == "running" and time.monotonic() < deadline:
            time.sleep(0.01)
            session = chat_session_store.get_session(self.request_id)
        self.assertEqual(session["state"], "completed")
        events = chat_session_store.get_events(self.request_id)
        self.assertEqual([item["event"]["type"] for item in events], ["delta", "done"])

    def test_post_reusing_request_id_with_different_messages_is_rejected(self):
        status, _ = self.post_chat(self.payload)
        self.assertEqual(status, 200)
        changed = dict(self.payload)
        changed["messages"] = [{"role": "user", "content": "different request"}]

        status, body = self.post_chat(changed)
        self.assertEqual(status, 400)
        self.assertIn("different payload", body)
        self.assertEqual(self.agent.call_count, 1)

    def test_restart_recovery_is_visible_through_http_session_replay(self):
        chat_session_store.create_session(
            self.request_id, self.conversation_id,
            {"messages": self.payload["messages"]},
        )
        chat_session_store.append_event(
            self.request_id, {"type": "delta", "text": "partial"}
        )
        self.assertEqual(chat_session_store.recover_interrupted_sessions(), 1)

        connection = http.client.HTTPConnection(
            "127.0.0.1", self.httpd.server_port, timeout=5
        )
        connection.request(
            "GET", "/api/chat/sessions/" + self.request_id + "?after=0",
            headers={"Host": self.host},
        )
        response = connection.getresponse()
        body = json.loads(response.read().decode("utf-8"))
        connection.close()

        self.assertEqual(response.status, 200)
        self.assertEqual(body["session"]["state"], "failed")
        self.assertEqual(
            [item["event"]["type"] for item in body["events"]],
            ["delta", "error"],
        )
        self.assertIn("انقطع الخادم", body["events"][-1]["event"]["error"])
        self.assertEqual(self.agent.call_count, 0)


if __name__ == "__main__":
    unittest.main()
