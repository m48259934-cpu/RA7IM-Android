import subprocess
import unittest
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

from engine.runtime import execution_runner


class ExecutionRunnerTimeoutTests(unittest.TestCase):
    def test_refuses_untrusted_command_when_kernel_sandbox_is_unavailable(self):
        workspace = Path("/tmp/ra7im-runner-test")
        with patch.object(execution_runner, "get_workspace", return_value=workspace), \
             patch.object(execution_runner, "_safe_directory", return_value=workspace), \
             patch.object(execution_runner, "_safe_private_directory", side_effect=lambda root, name: Path(root) / name), \
             patch.object(execution_runner.shutil, "which", return_value="/usr/bin/worker"), \
             patch.object(
                 execution_runner, "build_bubblewrap_argv",
                 side_effect=RuntimeError("Bubblewrap unavailable"),
             ), \
             patch.object(execution_runner.subprocess, "Popen") as popen:
            result = execution_runner.run_skill_command("task", ["worker"])

        self.assertFalse(result["ok"])
        self.assertFalse(result["sandboxed"])
        self.assertIn("Sandbox unavailable", result["error"])
        popen.assert_not_called()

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
             patch.object(execution_runner, "_safe_private_directory", side_effect=lambda root, name: Path(root) / name), \
             patch.object(execution_runner, "build_bubblewrap_argv", return_value=["/usr/bin/bwrap", "--"]), \
             patch.object(execution_runner.shutil, "which", return_value="/usr/bin/worker"), \
             patch.object(execution_runner.subprocess, "Popen", return_value=process) as popen, \
             patch.object(execution_runner.os, "killpg") as killpg:
            result = execution_runner.run_skill_command("task", ["worker"], timeout=1)

        self.assertFalse(result["ok"])
        self.assertIn("أُوقفت مجموعة العمليات", result["error"])
        popen.assert_called_once()
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertEqual(
            killpg.call_args_list,
            [
                unittest.mock.call(4321, execution_runner.signal.SIGTERM),
                unittest.mock.call(4321, execution_runner.signal.SIGKILL),
            ],
        )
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
             patch.object(execution_runner, "_safe_private_directory", side_effect=lambda root, name: Path(root) / name), \
             patch.object(execution_runner, "build_bubblewrap_argv", return_value=["/usr/bin/bwrap", "--"]), \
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



    def test_output_is_capped_without_pipe_capture(self):
        workspace = Path("/tmp/ra7im-runner-test")
        process = Mock()
        process.returncode = 0

        class OutputFile:
            def __init__(self, payload):
                self.payload = payload
                self.position = 0
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def write(self, value): pass
            def flush(self): pass
            def seek(self, position): self.position = position
            def read(self, size):
                result = self.payload[self.position:self.position + size]
                self.position += len(result)
                return result

        streams = [
            OutputFile(b"x" * (execution_runner.MAX_OUTPUT + 100)),
            OutputFile(b""),
        ]
        with patch.object(execution_runner, "get_workspace", return_value=workspace), \
             patch.object(execution_runner, "_safe_directory", return_value=workspace), \
             patch.object(execution_runner, "_safe_private_directory", side_effect=lambda root, name: Path(root) / name), \
             patch.object(execution_runner, "build_bubblewrap_argv", return_value=["/usr/bin/bwrap", "--"]), \
             patch.object(execution_runner.shutil, "which", return_value="/usr/bin/worker"), \
             patch.object(execution_runner.tempfile, "TemporaryFile", side_effect=streams), \
             patch.object(execution_runner.subprocess, "Popen", return_value=process) as popen, \
             patch.object(execution_runner.os, "killpg") as killpg:
            result = execution_runner.run_skill_command("task", ["worker"], timeout=1)

        self.assertTrue(result["ok"])
        self.assertEqual(len(result["stdout"]), execution_runner.MAX_OUTPUT)
        self.assertTrue(result["stdout_truncated"])
        self.assertFalse(result["stderr_truncated"])
        self.assertIs(popen.call_args.kwargs["stdout"], streams[0])
        self.assertIs(popen.call_args.kwargs["stderr"], streams[1])
        self.assertIsNot(popen.call_args.kwargs["stdout"], subprocess.PIPE)
        self.assertIsNot(popen.call_args.kwargs["stderr"], subprocess.PIPE)
        self.assertTrue(callable(popen.call_args.kwargs["preexec_fn"]))



    def test_bash_is_rejected_unless_explicitly_enabled(self):
        with patch.object(execution_runner, "get_workspace", return_value=Path("/tmp/runner")):
            with self.assertRaisesRegex(ValueError, "مفسرات الأوامر"):
                execution_runner.run_skill_command(
                    "task", ["bash", "-lc", "echo unsafe"]
                )

    def test_on_started_runs_only_after_sandboxed_process_launch(self):
        import io
        from contextlib import ExitStack

        workspace = Path("/tmp/ra7im-runner-test")
        process = Mock()
        process.returncode = 0
        started = Mock()
        with ExitStack() as stack:
            stack.enter_context(patch.object(execution_runner, "get_workspace", return_value=workspace))
            stack.enter_context(patch.object(execution_runner, "_safe_directory", return_value=workspace))
            stack.enter_context(patch.object(execution_runner, "_safe_private_directory", side_effect=lambda root, name: Path(root) / name))
            stack.enter_context(patch.object(execution_runner, "build_bubblewrap_argv", return_value=["/usr/bin/bwrap", "--"]))
            stack.enter_context(patch.object(execution_runner.shutil, "which", return_value="/usr/bin/worker"))
            stack.enter_context(patch.object(execution_runner.tempfile, "TemporaryFile", side_effect=[io.BytesIO(b""), io.BytesIO(b"")]))
            stack.enter_context(patch.object(execution_runner.subprocess, "Popen", return_value=process) as popen)
            stack.enter_context(patch.object(execution_runner.os, "killpg"))
            result = execution_runner.run_skill_command("task", ["worker"], on_started=started)

        self.assertTrue(result["ok"])
        started.assert_called_once_with()
        popen.assert_called_once()

    def test_on_started_is_not_called_when_sandbox_is_unavailable(self):
        from contextlib import ExitStack

        workspace = Path("/tmp/ra7im-runner-test")
        started = Mock()
        with ExitStack() as stack:
            stack.enter_context(patch.object(execution_runner, "get_workspace", return_value=workspace))
            stack.enter_context(patch.object(execution_runner, "_safe_directory", return_value=workspace))
            stack.enter_context(patch.object(execution_runner, "_safe_private_directory", side_effect=lambda root, name: Path(root) / name))
            stack.enter_context(patch.object(execution_runner.shutil, "which", return_value="/usr/bin/worker"))
            stack.enter_context(patch.object(execution_runner, "build_bubblewrap_argv", side_effect=RuntimeError("Bubblewrap unavailable")))
            popen = stack.enter_context(patch.object(execution_runner.subprocess, "Popen"))
            result = execution_runner.run_skill_command("task", ["worker"], on_started=started)

        self.assertFalse(result["ok"])
        started.assert_not_called()
        popen.assert_not_called()

    def test_explicit_bash_mode_runs_only_through_kernel_sandbox(self):
        import io

        workspace = Path("/tmp/ra7im-runner-test")
        process = Mock()
        process.returncode = 0
        command = ["bash", "-lc", "printf 'hello'"]
        with patch.object(execution_runner, "get_workspace", return_value=workspace), \
             patch.object(execution_runner, "_safe_directory", return_value=workspace), \
             patch.object(execution_runner, "_safe_private_directory", side_effect=lambda root, name: Path(root) / name), \
             patch.object(execution_runner.shutil, "which", return_value="/usr/bin/bash"), \
             patch.object(execution_runner, "build_bubblewrap_argv", return_value=["/usr/bin/bwrap", "--", *command]) as sandbox, \
             patch.object(execution_runner.tempfile, "TemporaryFile", side_effect=[io.BytesIO(b"hello"), io.BytesIO(b"")]), \
             patch.object(execution_runner.subprocess, "Popen", return_value=process) as popen, \
             patch.object(execution_runner.os, "killpg") as killpg:
            result = execution_runner.run_skill_command(
                "task", command, timeout=300, allow_shell=True
            )

        self.assertTrue(result["ok"])
        self.assertTrue(result["sandboxed"])
        self.assertEqual(sandbox.call_args.args[0], ["/usr/bin/bash", "-lc", "printf 'hello'"])
        self.assertEqual(popen.call_args.args[0][0], "/usr/bin/bwrap")
        self.assertFalse(popen.call_args.kwargs["shell"])
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        self.assertEqual(
            killpg.call_args_list,
            [
                unittest.mock.call(process.pid, execution_runner.signal.SIGTERM),
                unittest.mock.call(process.pid, execution_runner.signal.SIGKILL),
            ],
        )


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
