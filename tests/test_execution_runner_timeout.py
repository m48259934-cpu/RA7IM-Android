import subprocess
import unittest
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

from engine.runtime import execution_runner


class ExecutionRunnerTimeoutTests(unittest.TestCase):
    def test_timeout_terminates_entire_process_group(self):
        process = Mock()
        process.pid = 4321
        process.returncode = -15
        process.communicate.side_effect = [
            subprocess.TimeoutExpired(["worker"], 1),
            ("partial output", ""),
        ]
        workspace = Path("/tmp/ra7im-runner-test")

        with patch.object(execution_runner, "get_workspace", return_value=workspace), \
             patch.object(execution_runner, "_safe_directory", return_value=workspace), \
             patch.object(execution_runner.shutil, "which", return_value="/usr/bin/worker"), \
             patch.object(execution_runner.subprocess, "Popen", return_value=process) as popen, \
             patch.object(execution_runner.os, "killpg") as killpg:
            result = execution_runner.run_skill_command("task", ["worker"], timeout=1)

        self.assertFalse(result["ok"])
        self.assertIn("أُوقفت مجموعة العمليات", result["error"])
        popen.assert_called_once()
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        killpg.assert_called_once_with(4321, execution_runner.signal.SIGTERM)
        self.assertEqual(process.communicate.call_count, 2)

    def test_timeout_escalates_to_sigkill_when_group_does_not_exit(self):
        process = Mock()
        process.pid = 9876
        process.returncode = -9
        process.communicate.side_effect = [
            subprocess.TimeoutExpired(["worker"], 1),
            subprocess.TimeoutExpired(["worker"], 2),
            ("", "terminated"),
        ]
        workspace = Path("/tmp/ra7im-runner-test")

        with patch.object(execution_runner, "get_workspace", return_value=workspace), \
             patch.object(execution_runner, "_safe_directory", return_value=workspace), \
             patch.object(execution_runner.shutil, "which", return_value="/usr/bin/worker"), \
             patch.object(execution_runner.subprocess, "Popen", return_value=process), \
             patch.object(execution_runner.os, "killpg") as killpg:
            result = execution_runner.run_skill_command("task", ["worker"], timeout=1)

        self.assertFalse(result["ok"])
        self.assertEqual(
            killpg.call_args_list,
            [
                unittest.mock.call(9876, execution_runner.signal.SIGTERM),
                unittest.mock.call(9876, execution_runner.signal.SIGKILL),
            ],
        )
        self.assertEqual(process.communicate.call_count, 3)



class RuntimeDirectorySafetyTests(unittest.TestCase):
    def test_rejects_runtime_directory_symlink_to_outside_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = root / "workspace"
            outside = root / "outside"
            workspace.mkdir()
            outside.mkdir()
            (workspace / ".runtime_home").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValueError):
                execution_runner._safe_private_directory(workspace, ".runtime_home")
            self.assertEqual(list(outside.iterdir()), [])

    def test_rejects_runtime_directory_that_is_a_file(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            (workspace / ".runtime_tmp").write_text("not a directory")
            with self.assertRaises(ValueError):
                execution_runner._safe_private_directory(workspace, ".runtime_tmp")

    def test_creates_runtime_directory_inside_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            result = execution_runner._safe_private_directory(workspace, ".runtime_home")
            self.assertEqual(result, workspace / ".runtime_home")
            self.assertTrue(result.is_dir())

if __name__ == "__main__":
    unittest.main()
