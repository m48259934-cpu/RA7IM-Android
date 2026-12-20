import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tool import task_filesystem


class TaskFilesystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name) / ("a" * 32)
        self.workspace.mkdir()
        self.task_id = "a" * 32
        self.get_workspace = patch.object(
            task_filesystem, "get_workspace", return_value=self.workspace
        )
        self.get_workspace.start()
        self.addCleanup(self.get_workspace.stop)
        self.addCleanup(self.temp.cleanup)

    def test_write_read_in_chunks_and_list(self):
        written = task_filesystem.write_task_file(
            self.task_id, "work/script.txt", "مرحبا بالعالم"
        )
        self.assertTrue(written["ok"])
        first = task_filesystem.read_task_file(
            self.task_id, "work/script.txt", offset=0, limit=5
        )
        self.assertEqual(first["content"], "مرحبا")
        self.assertFalse(first["eof"])
        second = task_filesystem.read_task_file(
            self.task_id, "work/script.txt",
            offset=first["next_offset"], limit=8000
        )
        self.assertEqual(second["content"], " بالعالم")
        self.assertTrue(second["eof"])
        listed = task_filesystem.list_task_files(self.task_id, "work")
        self.assertEqual(listed["count"], 1)
        self.assertEqual(listed["files"][0]["path"], "work/script.txt")

    def test_write_does_not_overwrite_existing_file(self):
        task_filesystem.write_task_file(self.task_id, "outputs/story.json", "{}")
        with self.assertRaises(ValueError):
            task_filesystem.write_task_file(
                self.task_id, "outputs/story.json", '{"changed": true}'
            )

    def test_rejects_paths_outside_task_work_and_outputs(self):
        for path in ("skill/SKILL.md", "../outside.txt", "/tmp/x.txt",
                     "work/../../outside.txt", "work/.env", "work/secret.pem"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    task_filesystem.write_task_file(self.task_id, path, "x")

    def test_rejects_binary_extensions_and_oversized_content(self):
        with self.assertRaises(ValueError):
            task_filesystem.write_task_file(self.task_id, "outputs/video.mp4", "x")
        with self.assertRaises(ValueError):
            task_filesystem.write_task_file(
                self.task_id, "work/large.txt",
                "x" * (task_filesystem.MAX_FILE_BYTES + 1)
            )

    def test_inspect_task_image_returns_bounded_data_url(self):
        path = self.workspace / "work" / "preview.png"
        path.parent.mkdir()
        path.write_bytes(b"fake-png-bytes")
        result = task_filesystem.inspect_task_image(
            self.task_id, "work/preview.png"
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["mime_type"], "image/png")
        self.assertTrue(result["_vision_image_url"].startswith("data:image/png;base64,"))

    def test_inspect_task_image_rejects_non_images_and_large_files(self):
        text_file = self.workspace / "work" / "script.txt"
        text_file.parent.mkdir(exist_ok=True)
        text_file.write_text("hello", encoding="utf-8")
        with self.assertRaises(ValueError):
            task_filesystem.inspect_task_image(self.task_id, "work/script.txt")
        image_file = self.workspace / "work" / "large.png"
        image_file.write_bytes(b"x" * (4 * 1024 * 1024 + 1))
        with self.assertRaises(ValueError):
            task_filesystem.inspect_task_image(self.task_id, "work/large.png")

    def test_rejects_symlinked_task_subdirectory(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        (self.workspace / "work").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            task_filesystem.write_task_file(self.task_id, "work/escape.txt", "x")


if __name__ == "__main__":
    unittest.main()
