import tempfile
import unittest
import zipfile
from io import BytesIO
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

    def test_request_cache_extracts_once_and_returns_consistent_chunks(self):
        cache = {}
        with patch.object(server, "extract_document_text", wraps=server.extract_document_text) as extract:
            first = server.read_uploaded_document(self.attachment_id, 0, 4, cache=cache)
            # Simulate an upload file changing while the agent is reading it.
            self.path.write_text("XXXXXXXXXX", encoding="utf-8")
            second = server.read_uploaded_document(self.attachment_id, 4, 4, cache=cache)
            third = server.read_uploaded_document(self.attachment_id, 8, 4, cache=cache)

        self.assertEqual(first["content"], "abcd")
        self.assertEqual(second["content"], "efgh")
        self.assertEqual(third["content"], "ij")
        self.assertEqual(third["total_chars"], 10)
        self.assertEqual(extract.call_count, 1)

    def test_cache_is_isolated_between_requests(self):
        first_cache = {}
        second_cache = {}
        first = server.read_uploaded_document(self.attachment_id, 0, 4, cache=first_cache)
        self.path.write_text("klmnopqrst", encoding="utf-8")
        second = server.read_uploaded_document(self.attachment_id, 0, 4, cache=second_cache)
        self.assertEqual(first["content"], "abcd")
        self.assertEqual(second["content"], "klmn")

    def test_extracts_powerpoint_slides_in_order(self):
        package = BytesIO()
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr(
                "ppt/slides/slide2.xml",
                '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:p><a:r><a:t>الثانية</a:t></a:r></a:p></p:sld>',
            )
            archive.writestr(
                "ppt/slides/slide1.xml",
                '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:p><a:r><a:t>الأولى</a:t></a:r></a:p></p:sld>',
            )
        extracted = server.extract_document_text(package.getvalue(), ".pptx")
        self.assertLess(extracted.index("الأولى"), extracted.index("الثانية"))
        self.assertIn("[الشريحة 1]", extracted)
        self.assertIn("[الشريحة 2]", extracted)

    def test_reads_binary_opendocument_upload(self):
        package = BytesIO()
        content_xml = (
            '<office:document-content xmlns:office="urn:office" xmlns:text="urn:text">'
            '<office:body><office:text><text:p>محتوى ODT</text:p>'
            '</office:text></office:body></office:document-content>'
        )
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
            archive.writestr("content.xml", content_xml)
        self.path.unlink()
        odt_path = self.files / (self.attachment_id + ".odt")
        odt_path.write_bytes(package.getvalue())
        result = server.read_uploaded_document(self.attachment_id)
        self.assertEqual(result["format"], "odt")
        self.assertIn("محتوى ODT", result["content"])
        self.assertTrue(result["eof"])

    def test_pptx_is_an_allowed_uploaded_document_format(self):
        self.assertIn(".pptx", server.DOCUMENT_EXTENSIONS)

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
