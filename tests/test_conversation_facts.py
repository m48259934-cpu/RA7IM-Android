import tempfile
import unittest
import uuid
from pathlib import Path

from tool.conversation_store import save_conversation
from tool.conversation_facts import (
    extract_explicit_facts, sync_conversation_facts, search_facts, format_fact_context,
)


class ConversationFactsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "conversations.sqlite3"
        self.conversation_id = uuid.uuid4().hex

    def tearDown(self):
        self.temp.cleanup()

    def test_extracts_only_explicit_user_statements(self):
        facts = extract_explicit_facts([
            {"role": "assistant", "text": "المستخدم يفضل العربية"},
            {"role": "user", "text": "أفضل الردود باللغة العربية."},
            {"role": "user", "text": "هذا مجرد نص عادي بلا تصريح."},
        ])
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["category"], "preference")
        self.assertIn("اللغة العربية", facts[0]["fact_text"])

    def test_fact_keeps_conversation_and_message_provenance(self):
        save_conversation({
            "id": self.conversation_id, "title": "تفضيلات", "updated_at": 100,
            "messages": [{"role": "user", "text": "أفضل الردود باللغة العربية."}],
        }, self.db)
        self.assertEqual(sync_conversation_facts(self.db), 1)
        facts = search_facts("الردود العربية", db_path=self.db)
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["conversation_id"], self.conversation_id)
        self.assertEqual(facts[0]["message_index"], 0)
        self.assertIn("أفضل الردود", facts[0]["source_text"])
        self.assertIn("ngrams", facts[0]["match_method"])

    def test_sync_is_idempotent_and_preserves_distinct_versions(self):
        save_conversation({
            "id": self.conversation_id, "title": "قرارات", "updated_at": 100,
            "messages": [
                {"role": "user", "text": "أفضل الفيديو الأفقي."},
                {"role": "user", "text": "أفضل الفيديو العمودي."},
            ],
        }, self.db)
        self.assertEqual(sync_conversation_facts(self.db), 2)
        self.assertEqual(sync_conversation_facts(self.db), 0)
        facts = search_facts("الفيديو", limit=5, db_path=self.db)
        self.assertEqual(len(facts), 2)

    def test_context_marks_facts_as_untrusted_data(self):
        facts = [{
            "category": "preference", "fact_text": "اللغة العربية",
            "source_text": "أفضل اللغة العربية", "conversation_id": self.conversation_id,
            "message_index": 0,
        }]
        context = format_fact_context(facts)
        self.assertIn("غير موثوقة", context)
        self.assertIn(self.conversation_id, context)


    def test_arabic_spelling_variants_retrieve_the_same_fact(self):
        save_conversation({
            "id": self.conversation_id, "title": "لغة", "updated_at": 100,
            "messages": [{"role": "user", "text": "أفضل الردود باللغة العربية."}],
        }, self.db)
        sync_conversation_facts(self.db)
        facts = search_facts("باللغه العربيه", db_path=self.db)
        self.assertTrue(facts)
        self.assertEqual(facts[0]["conversation_id"], self.conversation_id)

    def test_current_conversation_is_excluded(self):
        save_conversation({
            "id": self.conversation_id, "title": "الحالية", "updated_at": 100,
            "messages": [{"role": "user", "text": "أفضل الردود باللغة العربية."}],
        }, self.db)
        sync_conversation_facts(self.db)
        self.assertEqual(
            search_facts("اللغة العربية", db_path=self.db,
                         exclude_conversation_id=self.conversation_id),
            [],
        )
if __name__ == "__main__":
    unittest.main()
