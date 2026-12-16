import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from engine.runtime.execution_runner import _safe_directory


class ExecutionDirectorySecurityTests(unittest.TestCase):
    def test_rejects_symlink_before_creating_child_directory(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            outside = root / "outside"
            workspace.mkdir()
            outside.mkdir()
            (workspace / "outputs").symlink_to(outside, target_is_directory=True)

            with self.assertRaises(ValueError):
                _safe_directory(workspace, "outputs/new-child")

            self.assertFalse((outside / "new-child").exists())

    def test_rejects_nested_symlink_before_writing_through_it(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            outside = root / "outside"
            workspace.mkdir()
            outside.mkdir()
            outputs = workspace / "outputs"
            outputs.mkdir()
            (outputs / "nested").symlink_to(outside, target_is_directory=True)

            with self.assertRaises(ValueError):
                _safe_directory(workspace, "outputs/nested/child")

            self.assertFalse((outside / "child").exists())

    def test_creates_normal_nested_execution_directory(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            workspace.mkdir()

            result = _safe_directory(workspace, "outputs/rendered")

            self.assertEqual(result, workspace / "outputs" / "rendered")
            self.assertTrue(result.is_dir())


if __name__ == "__main__":
    unittest.main()
