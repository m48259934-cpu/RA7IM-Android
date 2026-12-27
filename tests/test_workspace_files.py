import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tool import workspace_files
from tool.registry import dispatch_tool, validate_tool_arguments


class WorkspaceFileToolsTests(unittest.TestCase):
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

    def test_create_file_creates_relative_path_in_workspace(self):
        result = workspace_files.create_file("notes/hello.txt", "hello")
        target = self.workspace / "notes" / "hello.txt"
        self.assertTrue(result["ok"])
        self.assertEqual(result["operation"], "created")
        self.assertEqual(target.read_text(encoding="utf-8"), "hello")
        self.assertEqual(result["workspace"], "/home/claude")

    def test_create_file_can_target_final_outputs(self):
        result = workspace_files.create_file(
            "/mnt/user-data/outputs/report.md", "# Final"
        )
        self.assertEqual(
            (self.outputs / "report.md").read_text(encoding="utf-8"), "# Final"
        )
        self.assertEqual(result["workspace"], "/mnt/user-data/outputs")

    def test_rejects_symlinked_workspace_root_parent(self):
        real = self.root / "real-workspace"
        real.mkdir()
        link = self.root / "workspace-link"
        link.symlink_to(real, target_is_directory=True)
        with patch.dict(os.environ, {"RA7IM_WORKSPACE_DIR": str(link / "nested")}):
            with self.assertRaisesRegex(ValueError, "رابط رمزي"):
                workspace_files.create_file("blocked.txt", "no")
        self.assertFalse((real / "nested" / "blocked.txt").exists())

    def test_create_file_never_overwrites_existing_file(self):
        target = self.workspace / "existing.txt"
        target.write_text("original", encoding="utf-8")
        with self.assertRaisesRegex(FileExistsError, "لا يستبدل"):
            workspace_files.create_file("existing.txt", "replacement")
        self.assertEqual(target.read_text(encoding="utf-8"), "original")

    def test_uploads_are_read_only_for_both_tools(self):
        (self.uploads / "input.txt").write_text("source", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "للقراءة فقط"):
            workspace_files.create_file(
                "/mnt/user-data/uploads/new.txt", "no"
            )
        with self.assertRaisesRegex(ValueError, "للقراءة فقط"):
            workspace_files.str_replace(
                "/mnt/user-data/uploads/input.txt", "source", "changed"
            )
        self.assertEqual(
            (self.uploads / "input.txt").read_text(encoding="utf-8"), "source"
        )

    def test_rejects_traversal_absolute_outside_hidden_and_sensitive_paths(self):
        for path in (
            "../outside.txt", "/etc/passwd", "folder/../escape.txt",
            ".hidden.txt", "credentials.json", "private.pem",
        ):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    workspace_files.create_file(path, "x")

    def test_rejects_symlinked_parent_and_file(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "victim.txt").write_text("safe", encoding="utf-8")
        (self.workspace / "linked-dir").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            workspace_files.create_file("linked-dir/escape.txt", "bad")

        link = self.workspace / "linked-file.txt"
        link.symlink_to(outside / "victim.txt")
        with self.assertRaises(ValueError):
            workspace_files.str_replace("linked-file.txt", "safe", "bad")
        self.assertEqual((outside / "victim.txt").read_text(encoding="utf-8"), "safe")

    def test_str_replace_replaces_one_exact_occurrence(self):
        target = self.workspace / "sample.py"
        target.write_text("before\nvalue = 1\nafter\n", encoding="utf-8")
        result = workspace_files.str_replace(
            "sample.py", "value = 1", "value = 2"
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["replacements"], 1)
        self.assertEqual(
            target.read_text(encoding="utf-8"), "before\nvalue = 2\nafter\n"
        )

    def test_str_replace_rejects_missing_or_non_unique_match_without_changes(self):
        target = self.workspace / "sample.txt"
        target.write_text("same\nsame\n", encoding="utf-8")
        for old in ("absent", "same"):
            with self.subTest(old=old):
                with self.assertRaises(ValueError):
                    workspace_files.str_replace("sample.txt", old, "changed")
                self.assertEqual(target.read_text(encoding="utf-8"), "same\nsame\n")

    def test_str_replace_rejects_binary_and_oversized_files(self):
        binary = self.workspace / "binary.txt"
        binary.write_bytes(b"\xff\xfe")
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            workspace_files.str_replace("binary.txt", "x", "y")
        large = self.workspace / "large.txt"
        large.write_bytes(b"x" * (workspace_files.MAX_FILE_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "5MB"):
            workspace_files.str_replace("large.txt", "x", "y")

    def test_str_replace_does_not_accept_empty_old_text_or_noop(self):
        target = self.workspace / "sample.txt"
        target.write_text("value", encoding="utf-8")
        with self.assertRaises(ValueError):
            workspace_files.str_replace("sample.txt", "", "x")
        # A no-op replacement is harmless but must still be reported as a
        # single exact replacement, matching literal str_replace semantics.
        result = workspace_files.str_replace("sample.txt", "value", "value")
        self.assertEqual(result["replacements"], 1)
        self.assertEqual(target.read_text(encoding="utf-8"), "value")

    def test_tools_are_registered_and_dispatchable(self):
        create_args = {"path": "dispatch.txt", "content": "via registry"}
        replace_args = {
            "path": "dispatch.txt", "old_str": "registry", "new_str": "tool"
        }
        validate_tool_arguments("create_file", create_args)
        validate_tool_arguments("str_replace", replace_args)
        created = dispatch_tool("create_file", create_args)
        changed = dispatch_tool("str_replace", replace_args)
        self.assertTrue(created["ok"])
        self.assertTrue(changed["ok"])
        self.assertEqual(
            (self.workspace / "dispatch.txt").read_text(encoding="utf-8"),
            "via tool",
        )

    def test_schema_rejects_unknown_arguments(self):
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "create_file", {"path": "x.txt", "content": "x", "overwrite": True}
            )


if __name__ == "__main__":
    unittest.main()
