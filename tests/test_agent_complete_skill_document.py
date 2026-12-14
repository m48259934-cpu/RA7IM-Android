import unittest

from tool.agent import _read_complete_skill_document


class CompleteSkillDocumentTests(unittest.TestCase):

    def make_reader(self, content, mutate=None):
        calls = []

        def reader(skill_id, path, offset, limit):
            calls.append(offset)
            chunk = content[offset:offset + limit]
            result = {
                "ok": True,
                "path": path,
                "content": chunk,
                "offset": offset,
                "next_offset": offset + len(chunk),
                "total_chars": len(content),
                "eof": offset + len(chunk) == len(content),
            }
            if mutate:
                mutate(result, len(calls))
            return result

        return reader, calls

    def test_reads_entire_long_unicode_document(self):
        content = "تعليمات عربية 🌟\n" * 1200
        reader, calls = self.make_reader(content)

        result = _read_complete_skill_document(reader, "synthetic-skill")

        self.assertEqual(result["content"], content)
        self.assertEqual(result["total_chars"], len(content))
        self.assertTrue(result["eof"])
        self.assertEqual(calls[0], 0)
        self.assertGreater(len(calls), 1)

    def test_reads_single_chunk_document(self):
        content = "Skill instructions"
        reader, calls = self.make_reader(content)

        result = _read_complete_skill_document(reader, "synthetic-skill")

        self.assertEqual(result["content"], content)
        self.assertEqual(calls, [0])

    def test_rejects_empty_document(self):
        reader, _ = self.make_reader("")

        with self.assertRaises(RuntimeError):
            _read_complete_skill_document(reader, "synthetic-skill")

    def test_rejects_inconsistent_offsets(self):
        def mutate(result, count):
            if count == 1:
                result["next_offset"] += 1

        reader, _ = self.make_reader("A" * 10000, mutate)

        with self.assertRaises(RuntimeError):
            _read_complete_skill_document(reader, "synthetic-skill")

    def test_rejects_changed_document_size(self):
        def mutate(result, count):
            if count > 1:
                result["total_chars"] += 1

        reader, _ = self.make_reader("B" * 10000, mutate)

        with self.assertRaises(RuntimeError):
            _read_complete_skill_document(reader, "synthetic-skill")

    def test_rejects_missing_eof(self):
        def mutate(result, count):
            result["eof"] = False

        reader, _ = self.make_reader("C" * 9000, mutate)

        with self.assertRaises(RuntimeError):
            _read_complete_skill_document(reader, "synthetic-skill")


if __name__ == "__main__":
    unittest.main()
