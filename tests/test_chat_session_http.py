import http.client
import json
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

from assistant import server
from tool import chat_session_store


class ChatSessionHttpIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "chat.sqlite3"
        self.request_id = uuid.uuid4().hex
        self.conversation_id = uuid.uuid4().hex
        self.payload = {"messages": [{"role": "user", "content": "hello"}]}
        chat_session_store.create_session(
            self.request_id, self.conversation_id, self.payload, self.db
        )
        for index in range(501):
            chat_session_store.append_event(
                self.request_id, {"type": "delta", "text": str(index)}, self.db
            )
        chat_session_store.finish_session(self.request_id, "completed", db_path=self.db)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.host = "127.0.0.1:" + str(self.httpd.server_port)
        self.host_patch = patch.object(server, "ALLOWED_LOCAL_HOSTS", set(server.ALLOWED_LOCAL_HOSTS) | {self.host})
        self.host_patch.start()
        self.db_patch = patch.object(chat_session_store, "DB_PATH", self.db)
        self.db_patch.start()
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.db_patch.stop()
        self.host_patch.stop()
        self.temp.cleanup()

    def get_page(self, after):
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=5)
        connection.request(
            "GET",
            "/api/chat/sessions/" + self.request_id + "?after=" + str(after),
            headers={"Host": self.host},
        )
        response = connection.getresponse()
        body = json.loads(response.read().decode("utf-8"))
        connection.close()
        return response.status, body

    def test_concurrent_http_session_reads_never_mix_events(self):
        other_request = uuid.uuid4().hex
        other_conversation = uuid.uuid4().hex
        chat_session_store.create_session(
            other_request, other_conversation,
            {"messages": [{"role": "user", "content": "other"}]}, self.db
        )
        chat_session_store.append_event(other_request, {"type": "delta", "text": "OTHER"}, self.db)
        chat_session_store.finish_session(other_request, "completed", db_path=self.db)

        results = {}
        errors = []

        def read(request_id):
            connection = http.client.HTTPConnection(
                "127.0.0.1", self.httpd.server_port, timeout=5
            )
            try:
                connection.request(
                    "GET", "/api/chat/sessions/" + request_id + "?after=0",
                    headers={"Host": self.host},
                )
                response = connection.getresponse()
                results[request_id] = (response.status, json.loads(response.read().decode("utf-8")))
            except Exception as exc:
                errors.append(exc)
            finally:
                connection.close()

        threads = [
            threading.Thread(target=read, args=(request_id,))
            for request_id in (self.request_id, other_request)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        self.assertFalse(errors)
        self.assertEqual(results[self.request_id][0], 200)
        self.assertEqual(results[other_request][0], 200)
        own_events = results[self.request_id][1]["events"]
        other_events = results[other_request][1]["events"]
        self.assertEqual(len(own_events), 500)
        self.assertEqual([item["event"]["text"] for item in other_events], ["OTHER"])

    def test_http_session_replay_exposes_cursor_for_all_pages(self):
        status, first = self.get_page(0)
        self.assertEqual(status, 200)
        self.assertEqual(len(first["events"]), 500)
        self.assertTrue(first["has_more"])
        self.assertEqual(first["next_after"], 500)
        self.assertEqual(first["session"]["state"], "completed")

        status, second = self.get_page(first["next_after"])
        self.assertEqual(status, 200)
        self.assertEqual(len(second["events"]), 1)
        self.assertFalse(second["has_more"])
        self.assertEqual(second["events"][0]["sequence"], 501)


if __name__ == "__main__":
    unittest.main()
