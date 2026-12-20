import tempfile
import unittest
import uuid
from pathlib import Path

from tool.chat_session_store import (
    create_session, get_session, append_event, get_events, finish_session,
    recover_interrupted_sessions,
)


class ChatSessionStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "sessions.sqlite3"
        self.request_id = uuid.uuid4().hex
        self.conversation_id = uuid.uuid4().hex
        self.payload = {"messages": [{"role": "user", "content": "مرحبا"}]}

    def tearDown(self):
        self.temp.cleanup()

    def test_request_is_durable_and_idempotent(self):
        first, created = create_session(
            self.request_id, self.conversation_id, self.payload, self.db
        )
        second, created_again = create_session(
            self.request_id, self.conversation_id, self.payload, self.db
        )
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first, second)
        self.assertEqual(get_session(self.request_id, self.db)["payload"], self.payload)

    def test_reusing_request_id_with_different_payload_is_rejected(self):
        create_session(self.request_id, self.conversation_id, self.payload, self.db)
        with self.assertRaisesRegex(ValueError, "different payload"):
            create_session(
                self.request_id, self.conversation_id,
                {"messages": [{"role": "user", "content": "طلب مختلف"}]}, self.db
            )

    def test_events_are_sequence_numbered_and_replayable(self):
        create_session(self.request_id, self.conversation_id, self.payload, self.db)
        self.assertEqual(append_event(self.request_id, {"type": "status"}, self.db), 1)
        self.assertEqual(append_event(self.request_id, {"type": "delta", "text": "أهلا"}, self.db), 2)
        self.assertEqual(
            [item["sequence"] for item in get_events(self.request_id, 0, db_path=self.db)],
            [1, 2],
        )
        self.assertEqual(
            get_events(self.request_id, 1, db_path=self.db)[0]["event"]["text"], "أهلا"
        )

    def test_terminal_state_survives_reopen_and_blocks_new_events(self):
        create_session(self.request_id, self.conversation_id, self.payload, self.db)
        finished = finish_session(self.request_id, "completed", db_path=self.db)
        self.assertEqual(get_session(self.request_id, self.db)["state"], "completed")
        self.assertEqual(finished["state"], "completed")
        with self.assertRaisesRegex(ValueError, "terminal"):
            append_event(self.request_id, {"type": "delta"}, self.db)

    def test_finish_is_idempotent_for_same_terminal_result(self):
        create_session(self.request_id, self.conversation_id, self.payload, self.db)
        finish_session(self.request_id, "failed", "provider error", self.db)
        result = finish_session(self.request_id, "failed", "provider error", self.db)
        self.assertEqual(result["error"], "provider error")

    def test_restart_marks_running_session_failed_and_appends_recovery_event(self):
        create_session(self.request_id, self.conversation_id, self.payload, self.db)
        recovered = recover_interrupted_sessions(self.db)
        self.assertEqual(recovered, 1)
        session = get_session(self.request_id, self.db)
        self.assertEqual(session["state"], "failed")
        events = get_events(self.request_id, 0, db_path=self.db)
        self.assertEqual(events[-1]["event"]["type"], "error")
        self.assertIn("انقطع الخادم", events[-1]["event"]["error"])
        self.assertEqual(recover_interrupted_sessions(self.db), 0)

    def test_event_replay_can_be_paged_beyond_the_first_500_events(self):
        create_session(self.request_id, self.conversation_id, self.payload, self.db)
        for index in range(1001):
            append_event(self.request_id, {"type": "delta", "text": str(index)}, self.db)
        first = get_events(self.request_id, 0, 500, self.db)
        second = get_events(self.request_id, first[-1]["sequence"], 500, self.db)
        third = get_events(self.request_id, second[-1]["sequence"], 500, self.db)
        self.assertEqual(len(first), 500)
        self.assertEqual(len(second), 500)
        self.assertEqual(len(third), 1)
        self.assertEqual(first[0]["sequence"], 1)
        self.assertEqual(second[0]["sequence"], 501)
        self.assertEqual(third[0]["sequence"], 1001)

    def test_invalid_cursor_and_unknown_session_are_rejected(self):
        with self.assertRaises(ValueError):
            get_events(self.request_id, -1, db_path=self.db)
        with self.assertRaisesRegex(ValueError, "does not exist"):
            append_event(self.request_id, {"type": "delta"}, self.db)


if __name__ == "__main__":
    unittest.main()
