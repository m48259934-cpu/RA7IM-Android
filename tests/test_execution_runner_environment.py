import threading
import io
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine.runtime.execution_runner import run_skill_command


class ExecutionRunnerEnvironmentTests(unittest.TestCase):
    def _run(self, workspace, user_home, extra_env=None):
        completed = subprocess.CompletedProcess(
            args=["/usr/bin/python", "-V"],
            returncode=0,
            stdout="",
            stderr="",
        )
        fake_process = SimpleNamespace(stdout=io.BytesIO(b""), stderr=io.BytesIO(b""), pid=12345, returncode=0, wait=lambda timeout=None: 0)
        with patch(
            "engine.runtime.execution_runner.get_workspace",
            return_value=workspace,
        ), patch(
            "engine.runtime.execution_runner.shutil.which",
            return_value="/usr/bin/python",
        ), patch(
            "engine.runtime.execution_runner.Path.home",
            return_value=user_home,
        ), patch(
            "engine.runtime.execution_runner.subprocess.Popen",
            return_value=fake_process,
        ) as popen, patch.dict(
            "os.environ",
            extra_env or {},
            clear=False,
        ):
            result = run_skill_command(
                "task", ["python", "-V"], cwd="skill"
            )
        self.assertTrue(result["ok"])
        return popen.call_args.kwargs["env"]

    def test_runtime_home_symlink_is_rejected(self):
        with TemporaryDirectory() as directory, TemporaryDirectory() as outside:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            (workspace / ".runtime_home").symlink_to(outside, target_is_directory=True)
            user_home = root / "user-home"
            user_home.mkdir()
            with self.assertRaises(ValueError):
                self._run(workspace, user_home)

    def test_runtime_tmp_symlink_is_rejected(self):
        with TemporaryDirectory() as directory, TemporaryDirectory() as outside:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            (workspace / ".runtime_tmp").symlink_to(outside, target_is_directory=True)
            user_home = root / "user-home"
            user_home.mkdir()
            with self.assertRaises(ValueError):
                self._run(workspace, user_home)

    def test_task_local_playwright_cache_survives_isolated_home(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            task_cache = workspace / ".runtime_home" / ".cache" / "ms-playwright"
            task_cache.mkdir(parents=True)
            user_home = root / "user-home"
            user_home.mkdir()

            env = self._run(workspace, user_home)

            self.assertEqual(
                env["PLAYWRIGHT_BROWSERS_PATH"],
                str(task_cache.resolve()),
            )
            self.assertEqual(env["HOME"], str(workspace / ".runtime_home"))

    def test_existing_user_playwright_cache_is_preserved(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            user_home = root / "user-home"
            user_cache = user_home / ".cache" / "ms-playwright"
            user_cache.mkdir(parents=True)

            env = self._run(workspace, user_home)

            self.assertEqual(
                env["PLAYWRIGHT_BROWSERS_PATH"],
                str(user_cache.resolve()),
            )

    def test_configured_playwright_cache_takes_precedence(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            user_home = root / "user-home"
            user_home.mkdir()
            configured = root / "custom-browser-cache"
            configured.mkdir()

            env = self._run(
                workspace,
                user_home,
                {"PLAYWRIGHT_BROWSERS_PATH": str(configured)},
            )

            self.assertEqual(
                env["PLAYWRIGHT_BROWSERS_PATH"],
                str(configured.resolve()),
            )

    def test_termux_runtime_paths_are_preserved_without_inheriting_external_library_paths(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            user_home = root / "user-home"
            user_home.mkdir()

            prefix = root / "termux"
            library_dir = prefix / "lib"
            font_dir = prefix / "etc" / "fonts"
            library_dir.mkdir(parents=True)
            font_dir.mkdir(parents=True)
            (font_dir / "fonts.conf").write_text("<fontconfig/>", encoding="utf-8")
            untrusted_library_dir = root / "untrusted-libs"
            untrusted_library_dir.mkdir()

            env = self._run(
                workspace,
                user_home,
                {
                    "PREFIX": str(prefix),
                    "LD_LIBRARY_PATH": str(untrusted_library_dir),
                },
            )

            self.assertEqual(env["PREFIX"], str(prefix.resolve()))
            self.assertEqual(env["LD_LIBRARY_PATH"], str(library_dir.resolve()))
            self.assertEqual(env["FONTCONFIG_PATH"], str(font_dir.resolve()))
            self.assertEqual(
                env["FONTCONFIG_FILE"],
                str((font_dir / "fonts.conf").resolve()),
            )
            self.assertNotIn(str(untrusted_library_dir), env["LD_LIBRARY_PATH"])


    def test_explicit_system_chromium_path_is_preserved_for_skill_process(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            user_home = root / "user-home"
            user_home.mkdir()
            chromium = root / "chromium"
            chromium.write_text("#!/bin/sh\\nexit 0\\n", encoding="utf-8")
            chromium.chmod(0o755)

            env = self._run(
                workspace,
                user_home,
                {"RA7IM_CHROMIUM_EXECUTABLE": str(chromium)},
            )

            self.assertEqual(
                env["RA7IM_CHROMIUM_EXECUTABLE"],
                str(chromium.resolve()),
            )


    def test_stdout_path_keeps_full_output_while_memory_capture_is_bounded(self):
        payload = b"x" * (2 * 1024 * 1024 + 137)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            (workspace / "outputs").mkdir()
            user_home = root / "user-home"
            user_home.mkdir()
            fake_process = SimpleNamespace(
                stdout=io.BytesIO(payload),
                stderr=io.BytesIO(b""),
                pid=12345,
                returncode=0,
                wait=lambda timeout=None: 0,
            )
            with patch(
                "engine.runtime.execution_runner.get_workspace",
                return_value=workspace,
            ), patch(
                "engine.runtime.execution_runner.shutil.which",
                return_value="/usr/bin/python",
            ), patch(
                "engine.runtime.execution_runner.Path.home",
                return_value=user_home,
            ), patch(
                "engine.runtime.execution_runner.subprocess.Popen",
                return_value=fake_process,
            ):
                result = run_skill_command(
                    "task", ["python", "-c", "print('ignored')"],
                    cwd="skill", stdout_path="outputs/full.log",
                )

            self.assertTrue(result["ok"])
            self.assertEqual(len(result["stdout"].encode("utf-8")), 1024 * 1024)
            self.assertTrue(result["stdout_truncated"])
            self.assertEqual(
                (workspace / "outputs" / "full.log").read_bytes(),
                payload,
            )

    def test_stdout_write_failure_terminates_process_immediately(self):
        class FailingWriter:
            def write(self, chunk):
                raise OSError("disk full")

            def flush(self):
                pass

            def close(self):
                pass

        killed = threading.Event()

        class RunningProcess:
            stdout = io.BytesIO(b"output")
            stderr = io.BytesIO(b"")
            pid = 12345
            returncode = -9

            def wait(self, timeout=None):
                if timeout is None:
                    return self.returncode
                if killed.wait(timeout=timeout):
                    return self.returncode
                raise subprocess.TimeoutExpired("python", timeout)

        process = RunningProcess()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            (workspace / "outputs").mkdir()
            user_home = root / "user-home"
            user_home.mkdir()
            with (
                patch("engine.runtime.execution_runner.get_workspace", return_value=workspace),
                patch("engine.runtime.execution_runner.shutil.which", return_value="/usr/bin/python"),
                patch("engine.runtime.execution_runner.Path.home", return_value=user_home),
                patch("engine.runtime.execution_runner.subprocess.Popen", return_value=process),
                patch("pathlib.Path.open", return_value=FailingWriter()),
                patch("engine.runtime.execution_runner._terminate_process_group",
                      side_effect=lambda proc: killed.set()) as terminate,
            ):
                started = time.monotonic()
                result = run_skill_command(
                    "task", ["python", "-c", "pass"], cwd="skill",
                    timeout=30, stdout_path="outputs/render.log",
                )
                elapsed = time.monotonic() - started

        self.assertFalse(result["ok"])
        self.assertTrue(result.get("drain_error"))
        self.assertTrue(terminate.called)
        self.assertLess(elapsed, 1)

    def test_stdout_write_failure_fails_command_closed(self):
        class FailingWriter:
            def write(self, chunk):
                raise OSError("disk full")

            def flush(self):
                pass

            def close(self):
                pass

        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            (workspace / "outputs").mkdir()
            user_home = root / "user-home"
            user_home.mkdir()
            fake_process = SimpleNamespace(
                stdout=io.BytesIO(b"rendered output"),
                stderr=io.BytesIO(b""),
                pid=12345,
                returncode=0,
                wait=lambda timeout=None: 0,
            )
            with (
                patch("engine.runtime.execution_runner.get_workspace", return_value=workspace),
                patch("engine.runtime.execution_runner.shutil.which", return_value="/usr/bin/python"),
                patch("engine.runtime.execution_runner.Path.home", return_value=user_home),
                patch("engine.runtime.execution_runner.subprocess.Popen", return_value=fake_process),
                patch("pathlib.Path.open", return_value=FailingWriter()),
            ):
                result = run_skill_command(
                    "task", ["python", "-c", "print('ignored')"],
                    cwd="skill", stdout_path="outputs/render.log",
                )

            self.assertFalse(result["ok"])
            self.assertTrue(result.get("drain_error"))
            self.assertIn("disk full", result["error"])

    def test_bounded_drain_discards_excess_bytes_while_draining_stream(self):
        from engine.runtime.execution_runner import _drain_bounded
        payload = b"x" * (4 * 1024 * 1024)
        captured, total = _drain_bounded(io.BytesIO(payload), 1024)
        self.assertEqual(len(captured), 1024)
        self.assertEqual(total, len(payload))

    @unittest.skipUnless(__import__("os").name == "posix", "process-group cleanup requires POSIX")
    def test_descendant_holding_output_pipes_is_terminated_after_parent_exits(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"
            (workspace / "skill").mkdir(parents=True)
            user_home = root / "user-home"
            user_home.mkdir()
            script = (
                "import subprocess, sys; "
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])"
            )
            started = time.monotonic()
            with patch(
                "engine.runtime.execution_runner.get_workspace",
                return_value=workspace,
            ), patch(
                "engine.runtime.execution_runner.shutil.which",
                return_value=sys.executable,
            ), patch(
                "engine.runtime.execution_runner.Path.home",
                return_value=user_home,
            ):
                result = run_skill_command(
                    "task", ["python", "-c", script], cwd="skill", timeout=5
                )
            elapsed = time.monotonic() - started
            self.assertTrue(result["ok"], result)
            self.assertFalse(result.get("drain_incomplete", False))
            self.assertLess(elapsed, 6)

if __name__ == "__main__":
    unittest.main()
