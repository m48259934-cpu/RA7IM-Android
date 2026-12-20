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
