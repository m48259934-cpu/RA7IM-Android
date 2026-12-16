import tempfile
import unittest
from pathlib import Path

from tool.local_model_files import resolve_model_file


class LocalModelFilesTests(unittest.TestCase):
    def test_resolves_regular_model_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "onnx").mkdir()
            model = root / "onnx" / "model_quantized.onnx"
            model.write_bytes(b"onnx")
            self.assertEqual(resolve_model_file("onnx/model_quantized.onnx", root), model.resolve())

    def test_rejects_traversal_and_absolute_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "safe.json").write_text("{}", encoding="utf-8")
            for value in ("../secret", "/etc/passwd", "onnx/../../secret", "onnx\\secret"):
                with self.subTest(value=value):
                    with self.assertRaises(ValueError):
                        resolve_model_file(value, root)

    def test_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root.parent / (root.name + "-outside")
            outside.write_text("secret", encoding="utf-8")
            try:
                (root / "linked.json").symlink_to(outside)
                with self.assertRaises(ValueError):
                    resolve_model_file("linked.json", root)
            finally:
                outside.unlink(missing_ok=True)

    def test_rejects_missing_model_file(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                resolve_model_file("missing.json", directory)


if __name__ == "__main__":
    unittest.main()
