import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tool.filesystem import (
    list_task_outputs,
    read_task_output,
    resolve_task_output,
)


class TaskOutputFilesystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        self.outputs = self.workspace / "outputs"
        self.outputs.mkdir()
        self.task_id = "a" * 32
        self.patch = patch(
            "engine.runtime.skill_workspace.get_workspace",
            return_value=self.workspace,
        )
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_lists_real_output_with_hash_and_download_url(self):
        payload = b"final artifact"
        (self.outputs / "final.txt").write_bytes(payload)

        result = list_task_outputs(self.task_id)

        self.assertTrue(result["ok"])
        self.assertEqual(result["count"], 1)
        item = result["outputs"][0]
        self.assertEqual(item["path"], "final.txt")
        self.assertEqual(item["sha256"], hashlib.sha256(payload).hexdigest())
        self.assertEqual(
            item["download_url"],
            f"/api/tasks/{self.task_id}/outputs/final.txt",
        )

    def test_lists_nested_outputs_and_url_encodes_unicode(self):
        folder = self.outputs / "نسخة نهائية"
        folder.mkdir()
        (folder / "الفيديو.mp4").write_bytes(b"video")

        item = list_task_outputs(self.task_id)["outputs"][0]

        self.assertEqual(item["path"], "نسخة نهائية/الفيديو.mp4")
        self.assertIn("%D9", item["download_url"])

    def test_hidden_and_sensitive_files_are_not_listed(self):
        (self.outputs / ".secret.txt").write_text("hidden", encoding="utf-8")
        (self.outputs / "credentials.json").write_text("secret", encoding="utf-8")
        (self.outputs / "visible.txt").write_text("visible", encoding="utf-8")

        result = list_task_outputs(self.task_id)

        self.assertEqual([item["name"] for item in result["outputs"]], ["visible.txt"])

    def test_reads_text_output_in_verified_chunks(self):
        (self.outputs / "notes.txt").write_text("abcdefghij", encoding="utf-8")

        first = read_task_output(self.task_id, "notes.txt", offset=0, limit=4)
        second = read_task_output(
            self.task_id, "notes.txt",
            offset=first["next_offset"], limit=4,
        )
        third = read_task_output(
            self.task_id, "notes.txt",
            offset=second["next_offset"], limit=4,
        )

        self.assertEqual(first["content"], "abcd")
        self.assertFalse(first["eof"])
        self.assertEqual(second["content"], "efgh")
        self.assertFalse(second["eof"])
        self.assertEqual(third["content"], "ij")
        self.assertTrue(third["eof"])

    def test_binary_output_cannot_be_read_as_text(self):
        (self.outputs / "video.mp4").write_bytes(b"binary")
        with self.assertRaises(ValueError):
            read_task_output(self.task_id, "video.mp4")

    def test_path_traversal_is_rejected(self):
        outside = self.workspace / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        with self.assertRaises(ValueError):
            resolve_task_output(self.task_id, "../outside.txt")

    def test_symlink_output_is_rejected(self):
        outside = self.workspace / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        link = self.outputs / "escape.txt"
        link.symlink_to(outside)
        with self.assertRaises(ValueError):
            resolve_task_output(self.task_id, "escape.txt")

    def test_missing_outputs_directory_fails_closed(self):
        self.outputs.rmdir()
        with self.assertRaises(ValueError):
            list_task_outputs(self.task_id)


if __name__ == "__main__":
    unittest.main()
