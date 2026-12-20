import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from assistant.server import Handler


class TaskRecoveryRouteTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.hosts_patch = patch("assistant.server.ALLOWED_LOCAL_HOSTS", {self.host})
        self.hosts_patch.start()
        self.prepare_patch = patch(
            "assistant.server.controller.prepare_task_recovery",
            return_value={"task_id": "a" * 32, "state": "awaiting_approval"},
        )
        self.prepare = self.prepare_patch.start()

    def tearDown(self):
        self.prepare_patch.stop()
        self.hosts_patch.stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def post(self, payload, origin="null"):
        request = Request(
            f"http://127.0.0.1:{self.server.server_port}/api/tasks/{'a' * 32}/recover",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Host": self.host,
                "Origin": origin,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            response = urlopen(request, timeout=3)
        except HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))
        with response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_recovery_rejects_foreign_origin_before_controller_call(self):
        status, body = self.post({"prepare": True}, "https://attacker.example")
        self.assertEqual(status, 403)
        self.assertFalse(body["ok"])
        self.prepare.assert_not_called()

    def test_recovery_requires_explicit_prepare_flag(self):
        status, body = self.post({})
        self.assertEqual(status, 400)
        self.assertFalse(body["ok"])
        self.prepare.assert_not_called()

    def test_recovery_only_prepares_and_never_starts_execution(self):
        status, body = self.post({"prepare": True})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertTrue(body["approval_required"])
        self.assertFalse(body["execution_started"])
        self.assertEqual(body["task"]["state"], "awaiting_approval")
        self.prepare.assert_called_once_with("a" * 32)


if __name__ == "__main__":
    unittest.main()
