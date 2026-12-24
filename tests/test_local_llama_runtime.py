import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from tool.local_llama_runtime import LlamaCppRuntime, LocalModelError


class LocalLlamaRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "models"
        self.root.mkdir()
        self.model = self.root / "tiny.gguf"
        self.model.write_bytes(b"GGUF-test")

    def tearDown(self):
        self.temp.cleanup()

    def test_rejects_non_loopback_host(self):
        with self.assertRaises(ValueError):
            LlamaCppRuntime(self.root, host="0.0.0.0")

    def test_rejects_model_outside_models_directory(self):
        outside = Path(self.temp.name) / "outside.gguf"
        outside.write_bytes(b"x")
        runtime = LlamaCppRuntime(self.root, executable="/bin/true")
        with self.assertRaises(LocalModelError):
            runtime._resolve_model(outside)

    def test_rejects_non_gguf_and_empty_file(self):
        bad = self.root / "empty.gguf"
        bad.touch()
        runtime = LlamaCppRuntime(self.root, executable="/bin/true")
        with self.assertRaises(LocalModelError):
            runtime._resolve_model(bad)

    def test_rejects_symlink(self):
        link = self.root / "link.gguf"
        link.symlink_to(self.model)
        runtime = LlamaCppRuntime(self.root, executable="/bin/true")
        with self.assertRaises(LocalModelError):
            runtime._resolve_model(link)

    def test_start_uses_loopback_and_local_file_without_api_key(self):
        process = Mock()
        process.poll.return_value = None
        process.pid = 123
        ready = Mock()
        ready.__enter__ = Mock(return_value=Mock(status=200))
        ready.__exit__ = Mock(return_value=False)
        popen = Mock(return_value=process)
        runtime = LlamaCppRuntime(self.root, executable="/bin/true",
                                  popen=popen, opener=Mock(return_value=ready))
        result = runtime.start("tiny.gguf")
        self.assertTrue(result["ok"])
        args = popen.call_args.args[0]
        self.assertIn("127.0.0.1", args)
        self.assertIn(str(self.model), args)
        self.assertNotIn("--api-key", args)
        runtime.stop()
        process.terminate.assert_called_once()

    def test_missing_runtime_is_reported_without_download(self):
        runtime = LlamaCppRuntime(self.root, executable=None)
        runtime.executable = "/definitely/missing/llama-server"
        with self.assertRaises(LocalModelError):
            runtime._resolve_executable()


if __name__ == "__main__":
    unittest.main()
