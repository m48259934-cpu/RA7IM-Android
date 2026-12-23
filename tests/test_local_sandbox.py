import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.runtime.local_sandbox import (
    build_bubblewrap_argv,
    detect_sandbox_capabilities,
    require_kernel_sandbox,
)


class LocalSandboxTests(unittest.TestCase):
    def test_capability_report_does_not_claim_isolation_without_bwrap(self):
        with patch("engine.runtime.local_sandbox.shutil.which", return_value=None):
            report = detect_sandbox_capabilities()
        self.assertEqual(report["status"], "unavailable")
        self.assertFalse(report["kernel_sandbox_available"])
        self.assertFalse(report["network_isolation_available"])

    def test_require_kernel_sandbox_fails_closed(self):
        with patch("engine.runtime.local_sandbox.shutil.which", return_value=None):
            with self.assertRaises(RuntimeError):
                require_kernel_sandbox()

    def test_bwrap_command_disables_network_and_binds_task_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "outputs").mkdir()
            with patch("engine.runtime.local_sandbox.shutil.which",
                       return_value="/usr/bin/bwrap"):
                command = build_bubblewrap_argv(
                    ["python3", "task.py"], root, "outputs"
                )
        self.assertIn("--unshare-all", command)
        self.assertIn("--ro-bind", command)
        self.assertIn("--bind", command)
        self.assertIn("--", command)
        self.assertEqual(command[-2:], ["python3", "task.py"])


if __name__ == "__main__":
    unittest.main()
