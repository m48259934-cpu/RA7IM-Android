import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tool import view as view_module
from tool.registry import dispatch_tool, validate_tool_arguments


class ViewToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.uploads = self.root / "uploads"
        self.workspace = self.root / "workspace"
        self.outputs = self.root / "outputs"
        for folder in (self.uploads, self.workspace, self.outputs):
            folder.mkdir()
        self.env = patch.dict(os.environ, {
            "RA7IM_UPLOADS_DIR": str(self.uploads),
            "RA7IM_WORKSPACE_DIR": str(self.workspace),
            "RA7IM_OUTPUTS_DIR": str(self.outputs),
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_reads_text_file_with_numbered_lines(self):
        (self.workspace / "notes.txt").write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
        result = view_module.view("notes.txt")
        self.assertEqual(result["type"], "text")
        self.assertEqual(result["total_lines"], 3)
        self.assertEqual(result["content"], "1: alpha\n2: beta\n3: gamma")

    def test_view_range_is_inclusive_and_one_based(self):
        (self.workspace / "lines.txt").write_text("one\ntwo\nthree\nfour", encoding="utf-8")
        result = view_module.view("lines.txt", [2, 3])
        self.assertEqual(result["start_line"], 2)
        self.assertEqual(result["end_line"], 3)
        self.assertEqual(result["content"], "2: two\n3: three")

    def test_view_range_rejects_invalid_values(self):
        (self.workspace / "lines.txt").write_text("one\ntwo", encoding="utf-8")
        for invalid in ([0, 1], [3, 2], [1], [1, 2001], [True, 2], "1-2"):
            with self.subTest(view_range=invalid):
                with self.assertRaises(ValueError):
                    view_module.view("lines.txt", invalid)

    def test_view_range_rejects_start_after_end_of_nonempty_file(self):
        (self.workspace / "short.txt").write_text("only line", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "تتجاوز"):
            view_module.view("short.txt", [2, 3])

    def test_lists_directory_without_hidden_or_symlink_entries(self):
        folder = self.workspace / "project"
        folder.mkdir()
        (folder / "readme.md").write_text("hello", encoding="utf-8")
        (folder / ".private").write_text("secret", encoding="utf-8")
        outside = self.root / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        (folder / "linked.txt").symlink_to(outside)
        (folder / "child").mkdir()
        result = view_module.view("project")
        self.assertEqual(result["type"], "directory")
        self.assertEqual({item["name"] for item in result["entries"]}, {"readme.md", "child"})

    def test_reads_image_as_data_url_for_multimodal_dispatch(self):
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j1ioAAAAASUVORK5CYII="
        )
        (self.workspace / "pixel.png").write_bytes(png)
        result = view_module.view("pixel.png")
        self.assertEqual(result["type"], "image")
        self.assertEqual(result["mime_type"], "image/png")
        self.assertTrue(result["image_data_url"].startswith("data:image/png;base64,"))

    def test_rejects_mismatched_image_extension(self):
        (self.workspace / "fake.png").write_bytes(b"not an image")
        with self.assertRaisesRegex(ValueError, "لا يطابق"):
            view_module.view("fake.png")

    def test_rejects_binary_and_unsupported_files(self):
        (self.workspace / "data.bin").write_bytes(b"\\x00\\x01")
        with self.assertRaisesRegex(ValueError, "غير مدعوم"):
            view_module.view("data.bin")
        (self.workspace / "bad.txt").write_bytes(bytes([255, 254]))
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            view_module.view("bad.txt")

    def test_rejects_hidden_sensitive_traversal_and_outside_paths(self):
        for path in ("../outside.txt", ".hidden", "credentials.json", "private.pem", "/etc/passwd"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    view_module.view(path)

    def test_rejects_symlinked_file_and_directory(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_text("secret", encoding="utf-8")
        (self.workspace / "linked-file.txt").symlink_to(outside / "secret.txt")
        (self.workspace / "linked-dir").symlink_to(outside, target_is_directory=True)
        for path in ("linked-file.txt", "linked-dir"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    view_module.view(path)

    def test_uploads_are_readable_but_remain_unmodified(self):
        source = self.uploads / "source.txt"
        source.write_text("read only", encoding="utf-8")
        result = view_module.view("/mnt/user-data/uploads/source.txt")
        self.assertIn("read only", result["content"])
        self.assertEqual(source.read_text(encoding="utf-8"), "read only")

    def test_tool_is_registered_validated_and_dispatchable(self):
        arguments = {"path": "registered.txt", "view_range": [1, 1]}
        validate_tool_arguments("view", arguments)
        (self.workspace / "registered.txt").write_text("registered", encoding="utf-8")
        result = dispatch_tool("view", arguments)
        self.assertEqual(result["content"], "1: registered")
        with self.assertRaises(ValueError):
            validate_tool_arguments("view", {"path": "x", "unknown": True})


if __name__ == "__main__":
    unittest.main()
