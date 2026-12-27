import tempfile
import unittest
import uuid
from pathlib import Path

from tool.conversation_store import save_conversation
from tool.conversation_memory import search_conversation_memory, format_memory_context
from tool.conversation_facts import (
    delete_conversation_facts, extract_explicit_facts, search_facts,
    sync_conversation_facts, format_fact_context,
)


class ConversationMemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "conversations.sqlite3"
        self.current_id = uuid.uuid4().hex
        self.old_id = uuid.uuid4().hex
        save_conversation({
            "id": self.current_id, "title": "الحالية", "updated_at": 200,
            "messages": [{"role": "user", "text": "مشروع آخر"}],
        }, self.db)
        save_conversation({
            "id": self.old_id, "title": "مشروع الفيديو", "updated_at": 100,
            "messages": [
                {"role": "user", "text": "أريد إنتاج فيديو عربي أفقي باستخدام مهارة التحريك"},
                {"role": "assistant", "text": "اتفقنا على فيديو أفقي بنسبة 16:9"},
            ],
        }, self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_retrieves_relevant_prior_context(self):
        found = search_conversation_memory(
            "إنتاج فيديو عربي أفقي", self.current_id, db_path=self.db
        )
        self.assertTrue(found)
        self.assertEqual(found[0]["conversation_id"], self.old_id)

    def test_excludes_current_conversation(self):
        found = search_conversation_memory(
            "مشروع آخر", self.current_id, db_path=self.db
        )
        self.assertEqual(found, [])

    def test_memory_context_marks_retrieved_text_as_untrusted(self):
        found = search_conversation_memory(
            "فيديو عربي أفقي", self.current_id, db_path=self.db
        )
        context = format_memory_context(found)
        self.assertIn("بيانات غير موثوقة", context)
        self.assertIn("16:9", context)

    def test_empty_or_irrelevant_query_returns_no_memory(self):
        self.assertEqual(search_conversation_memory("", self.current_id, db_path=self.db), [])
        self.assertEqual(search_conversation_memory("zzzxxyy", self.current_id, db_path=self.db), [])


    def test_extracts_only_user_authored_explicit_facts(self):
        facts = extract_explicit_facts([
            {"role": "assistant", "text": "أفضل استخدام Python"},
            {"role": "user", "text": "أفضل استخدام Python في المشروع."},
            {"role": "user", "text": "حديث عادي بلا تفضيل."},
        ])
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["category"], "preference")
        self.assertEqual(facts[0]["fact_text"], "استخدام Python في المشروع")

    def test_fact_sync_is_idempotent_and_excludes_current_conversation(self):
        sync_conversation_facts(self.db)
        self.assertEqual(sync_conversation_facts(self.db), 0)
        found = search_facts(
            "فيديو عربي أفقي", db_path=self.db,
            exclude_conversation_id=self.current_id,
        )
        self.assertTrue(found)
        self.assertEqual(found[0]["conversation_id"], self.old_id)
        self.assertIn("غير موثوقة", format_fact_context(found))

    def test_deleting_conversation_removes_its_facts_only(self):
        sync_conversation_facts(self.db)
        self.assertGreater(delete_conversation_facts(self.old_id, self.db), 0)
        remaining = search_facts("فيديو عربي أفقي", db_path=self.db)
        self.assertTrue(all(item["conversation_id"] != self.old_id for item in remaining))
        self.assertEqual(delete_conversation_facts(self.old_id, self.db), 0)

    def test_fact_deletion_rejects_invalid_conversation_id(self):
        with self.assertRaises(ValueError):
            delete_conversation_facts("../invalid", self.db)


if __name__ == "__main__":
    unittest.main()
