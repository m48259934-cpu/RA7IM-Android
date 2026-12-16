import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from assistant import server


class UploadedDocumentReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.storage = self.root / "storage"
        self.files = self.storage / "files"
        self.files.mkdir(parents=True)
        self.attachment_id = uuid.uuid4().hex
        self.path = self.files / (self.attachment_id + ".txt")
        self.path.write_text("abcdefghij", encoding="utf-8")
        self.root_patch = patch.object(server, "ROOT", self.root)
        self.root_patch.start()

    def tearDown(self):
        self.root_patch.stop()
        self.temp.cleanup()

    def test_reads_document_in_contiguous_chunks(self):
        first = server.read_uploaded_document(self.attachment_id, 0, 4)
        second = server.read_uploaded_document(self.attachment_id, 4, 4)
        third = server.read_uploaded_document(self.attachment_id, 8, 4)
        self.assertEqual(first["content"], "abcd")
        self.assertEqual(first["next_offset"], 4)
        self.assertFalse(first["eof"])
        self.assertEqual(second["content"], "efgh")
        self.assertEqual(third["content"], "ij")
        self.assertTrue(third["eof"])
        self.assertEqual(third["total_chars"], 10)

    def test_rejects_noncanonical_or_invalid_attachment_id(self):
        for value in ("../secret", "A" * 32, None, 123):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    server.read_uploaded_document(value)

    def test_rejects_invalid_offsets_and_limits(self):
        for offset, limit in ((-1, 10), (True, 10), (0, 0), (0, 8001), (11, 5)):
            with self.subTest(offset=offset, limit=limit):
                with self.assertRaises(ValueError):
                    server.read_uploaded_document(self.attachment_id, offset, limit)

    def test_rejects_symlinked_storage_directory(self):
        self.files.rename(self.root / "real-files")
        self.files.symlink_to(self.root / "real-files", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "غير آمن"):
            server.read_uploaded_document(self.attachment_id)

    def test_rejects_missing_document(self):
        with self.assertRaises(FileNotFoundError):
            server.read_uploaded_document(uuid.uuid4().hex)

    def test_rejects_binary_content_disguised_as_text(self):
        self.path.write_bytes(b"not text\x00")
        with self.assertRaises(ValueError):
            server.read_uploaded_document(self.attachment_id)


if __name__ == "__main__":
    unittest.main()
