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
        self.artifacts = []
        self.task = {
            "state": "completed",
            "verification_result": {"ok": True, "artifacts": self.artifacts},
        }
        self.workspace_patch = patch(
            "engine.runtime.skill_workspace.get_workspace",
            return_value=self.workspace,
        )
        self.task_patch = patch(
            "engine.runtime.execution_controller.controller.get_task",
            side_effect=lambda task_id: self.task,
        )
        self.workspace_patch.start()
        self.task_patch.start()

    def tearDown(self):
        self.workspace_patch.stop()
        self.task_patch.stop()
        self.temp.cleanup()

    def test_lists_only_verified_artifacts_with_hash_and_download_url(self):
        payload = b"final artifact"
        (self.outputs / "final.txt").write_bytes(payload)
        self.artifacts.append("outputs/final.txt")

        result = list_task_outputs(self.task_id)

        self.assertTrue(result["ok"])
        self.assertEqual(result["count"], 1)
        item = result["outputs"][0]
        self.assertEqual(item["path"], "outputs/final.txt")
        self.assertEqual(item["sha256"], hashlib.sha256(payload).hexdigest())
        self.assertEqual(
            item["download_url"],
            f"http://127.0.0.1:8765/api/tasks/{self.task_id}/outputs/outputs/final.txt",
        )

    def test_lists_nested_unicode_artifacts_and_encodes_download_url(self):
        folder = self.outputs / "نسخة نهائية"
        folder.mkdir()
        path = folder / "الفيديو.mp4"
        path.write_bytes(b"video")
        self.artifacts.append("outputs/نسخة نهائية/الفيديو.mp4")

        item = list_task_outputs(self.task_id)["outputs"][0]

        self.assertEqual(item["path"], "outputs/نسخة نهائية/الفيديو.mp4")
        self.assertIn("%D9", item["download_url"])

    def test_hidden_and_sensitive_paths_are_not_published(self):
        (self.outputs / ".secret.txt").write_text("hidden", encoding="utf-8")
        (self.outputs / "credentials.json").write_text("secret", encoding="utf-8")
        (self.outputs / "visible.txt").write_text("visible", encoding="utf-8")
        self.artifacts.extend([
            "outputs/.secret.txt",
            "outputs/credentials.json",
            "outputs/visible.txt",
        ])

        result = list_task_outputs(self.task_id)

        self.assertEqual([item["name"] for item in result["outputs"]], ["visible.txt"])

    def test_reads_text_output_in_verified_chunks(self):
        (self.outputs / "notes.txt").write_text("abcdefghij", encoding="utf-8")
        self.artifacts.append("outputs/notes.txt")

        first = read_task_output(self.task_id, "outputs/notes.txt", offset=0, limit=4)
        second = read_task_output(
            self.task_id, "outputs/notes.txt",
            offset=first["next_offset"], limit=4,
        )
        third = read_task_output(
            self.task_id, "outputs/notes.txt",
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
        self.artifacts.append("outputs/video.mp4")
        with self.assertRaises(ValueError):
            read_task_output(self.task_id, "outputs/video.mp4")

    def test_unverified_file_is_not_downloadable(self):
        (self.outputs / "unreviewed.txt").write_text("not verified", encoding="utf-8")
        with self.assertRaises(ValueError):
            resolve_task_output(self.task_id, "outputs/unreviewed.txt")

    def test_path_traversal_is_rejected(self):
        outside = self.workspace.parent / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        with self.assertRaises(ValueError):
            resolve_task_output(self.task_id, "../outside.txt")

    def test_symlink_artifact_is_rejected_and_not_listed(self):
        outside = self.workspace / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        link = self.outputs / "escape.txt"
        link.symlink_to(outside)
        self.artifacts.append("outputs/escape.txt")
        with self.assertRaises(ValueError):
            resolve_task_output(self.task_id, "outputs/escape.txt")
        self.assertEqual(list_task_outputs(self.task_id)["count"], 0)

    def test_task_must_be_completed_and_verified(self):
        self.task["state"] = "failed"
        with self.assertRaises(ValueError):
            list_task_outputs(self.task_id)
        self.task["state"] = "completed"
        self.task["verification_result"]["ok"] = False
        with self.assertRaises(ValueError):
            list_task_outputs(self.task_id)


if __name__ == "__main__":
    unittest.main()
