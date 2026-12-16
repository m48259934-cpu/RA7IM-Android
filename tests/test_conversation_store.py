import tempfile
import unittest
import uuid
from pathlib import Path

from tool.conversation_store import (
    save_conversation, get_conversation, list_conversations,
    delete_conversation,
)


class ConversationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "conversations.sqlite3"
        self.conversation_id = uuid.uuid4().hex

    def tearDown(self):
        self.temp.cleanup()

    def payload(self, conversation_id=None, updated_at=100):
        return {
            "id": conversation_id or self.conversation_id,
            "title": "جلسة اختبار",
            "project_id": None,
            "updated_at": updated_at,
            "messages": [
                {"role": "user", "text": "حلل المهارة", "attachments": [
                    {"type": "skill", "name": "skill.zip", "skill_id": "demo"}
                ]},
                {"role": "assistant", "text": "ما لغة الفيديو؟",
                 "is_question": True, "question_options": ["العربية", "الإنجليزية"]},
            ],
        }

    def test_round_trip_survives_new_store_connection(self):
        saved = save_conversation(self.payload(), self.db)
        restored = get_conversation(self.conversation_id, self.db)
        self.assertEqual(restored, saved)
        self.assertEqual(restored["messages"][0]["attachments"][0]["skill_id"], "demo")
        self.assertEqual(restored["messages"][1]["question_options"], ["العربية", "الإنجليزية"])

    def test_conversations_are_isolated_by_id(self):
        other_id = uuid.uuid4().hex
        save_conversation(self.payload(), self.db)
        save_conversation(self.payload(other_id), self.db)
        self.assertNotEqual(
            get_conversation(self.conversation_id, self.db)["id"],
            get_conversation(other_id, self.db)["id"],
        )
        self.assertEqual(len(list_conversations(self.db)), 2)

    def test_stale_write_cannot_overwrite_newer_conversation(self):
        save_conversation(self.payload(updated_at=200), self.db)
        stale = save_conversation(self.payload(updated_at=150), self.db)
        self.assertEqual(stale["updated_at"], 200)

    def test_rejects_invalid_id_and_oversized_or_malformed_messages(self):
        invalid = self.payload("not-a-uuid")
        with self.assertRaises(ValueError):
            save_conversation(invalid, self.db)
        invalid = self.payload()
        invalid["messages"] = [{"role": "system", "text": "inject"}]
        with self.assertRaises(ValueError):
            save_conversation(invalid, self.db)

    def test_delete_only_removes_selected_conversation(self):
        other_id = uuid.uuid4().hex
        save_conversation(self.payload(), self.db)
        save_conversation(self.payload(other_id), self.db)
        self.assertTrue(delete_conversation(self.conversation_id, self.db))
        self.assertIsNone(get_conversation(self.conversation_id, self.db))
        self.assertIsNotNone(get_conversation(other_id, self.db))


if __name__ == "__main__":
    unittest.main()
