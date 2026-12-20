import tempfile
import unittest
import uuid
from pathlib import Path

from tool.semantic_memory import (
    EMBEDDING_DIMENSION,
    format_semantic_memory_context,
    index_semantic_memories,
    delete_semantic_conversation,
    search_semantic_memory,
    validate_embedding,
)


def vector(index):
    values = [0.0] * EMBEDDING_DIMENSION
    values[index] = 1.0
    return values


class SemanticMemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "semantic.sqlite3"
        self.old_id = uuid.uuid4().hex
        self.current_id = uuid.uuid4().hex

    def tearDown(self):
        self.temp.cleanup()

    def test_indexes_and_ranks_by_cosine_similarity(self):
        index_semantic_memories([
            {
                "conversation_id": self.old_id, "message_index": 0,
                "role": "user", "text": "قرار سابق حول المشروع",
                "embedding": vector(7),
            },
            {
                "conversation_id": self.old_id, "message_index": 1,
                "role": "assistant", "text": "موضوع مختلف",
                "embedding": vector(8),
            },
            {
                "conversation_id": self.current_id, "message_index": 0,
                "role": "user", "text": "رسالة المحادثة الحالية",
                "embedding": vector(7),
            },
        ], db_path=self.db_path)

        results = search_semantic_memory(
            vector(7), current_conversation_id=self.current_id,
            db_path=self.db_path,
        )
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["text"], "قرار سابق حول المشروع")
        self.assertAlmostEqual(results[0]["score"], 1.0)
        self.assertEqual(results[0]["match_method"], "multilingual_e5_small_cosine")

    def test_upsert_replaces_changed_message_embedding(self):
        record = {
            "conversation_id": self.old_id, "message_index": 2,
            "role": "user", "text": "النص القديم", "embedding": vector(1),
        }
        index_semantic_memories([record], db_path=self.db_path)
        record.update(text="النص الجديد", embedding=vector(2))
        index_semantic_memories([record], db_path=self.db_path)
        results = search_semantic_memory(vector(2), db_path=self.db_path)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["text"], "النص الجديد")

    def test_rejects_wrong_dimension_nonfinite_and_zero_vectors(self):
        with self.assertRaises(ValueError):
            validate_embedding([0.0] * 10)
        bad = vector(0)
        bad[1] = float("nan")
        with self.assertRaises(ValueError):
            validate_embedding(bad)
        with self.assertRaises(ValueError):
            validate_embedding([0.0] * EMBEDDING_DIMENSION)

    def test_rejects_invalid_record_and_batch(self):
        with self.assertRaises(ValueError):
            index_semantic_memories([{"conversation_id": "bad"}], db_path=self.db_path)
        with self.assertRaises(ValueError):
            index_semantic_memories([{}] * 101, db_path=self.db_path)

    def test_deleting_conversation_removes_its_semantic_vectors(self):
        index_semantic_memories([{
            "conversation_id": self.old_id, "message_index": 0,
            "role": "user", "text": "محادثة سيتم حذفها",
            "embedding": vector(3),
        }], db_path=self.db_path)
        deleted = delete_semantic_conversation(self.old_id, db_path=self.db_path)
        self.assertEqual(deleted, 1)
        self.assertEqual(search_semantic_memory(vector(3), db_path=self.db_path), [])

    def test_context_marks_retrieved_text_as_untrusted(self):
        context = format_semantic_memory_context([{
            "conversation_id": self.old_id, "role": "user",
            "score": 0.9, "text": "نص محفوظ",
        }])
        self.assertIn("بيانات مرجعية غير موثوقة", context)
        self.assertIn("نص محفوظ", context)


if __name__ == "__main__":
    unittest.main()
