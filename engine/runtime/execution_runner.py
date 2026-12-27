"""Controlled argv-based runner for a task workspace."""

import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

try:
    import resource
except ImportError:  # pragma: no cover - platform dependent
    resource = None

from engine.runtime.skill_workspace import get_workspace
from engine.runtime.local_sandbox import build_bubblewrap_argv

MAX_TIMEOUT = 300
MAX_OUTPUT = 1024 * 1024
MAX_CPU_SECONDS = 302
MAX_OPEN_FILES = 64
MAX_ADDRESS_SPACE = 2 * 1024 * 1024 * 1024
MAX_ARGS = 80
BLOCKED_EXECUTABLES = {
    "sh", "bash", "dash", "zsh", "fish",
    "busybox", "su", "sudo"
}


def _inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _safe_directory(workspace, relative):
    if not isinstance(relative, str) or not relative:
        relative = "outputs"

    relative_path = Path(relative)
    if relative_path.is_absolute() or "\\" in relative:
        raise ValueError("مسار مجلد العمل غير صالح")

    parts = relative_path.parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise ValueError("المسار يحتوي على انتقال غير مسموح")

    # Check every existing component before mkdir: creating first and checking
    # later could write through a pre-existing symlink outside the workspace.
    current = workspace
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة في مجلد العمل")
        if current.exists() and not current.is_dir():
            raise ValueError("مكوّن مسار العمل ليس مجلدًا")

    candidate = workspace.joinpath(*parts)
    candidate.mkdir(parents=True, exist_ok=True)
    resolved = candidate.resolve(strict=True)

    if not _inside(resolved, workspace):
        raise ValueError("مجلد العمل خارج مساحة المهمة")

    # Recheck after creation to fail closed if the path changed during mkdir.
    current = workspace
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة في مجلد العمل")

    return resolved


def _safe_private_directory(workspace, name):
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    workspace = workspace.resolve(strict=True)
    candidate = workspace / name
    if candidate.is_symlink():
        raise ValueError("مجلد runtime لا يجوز أن يكون رابطًا رمزيًا")
    if candidate.exists() and not candidate.is_dir():
        raise ValueError("مجلد runtime الموجود ليس مجلدًا")
    candidate.mkdir(exist_ok=True)
    resolved = candidate.resolve(strict=True)
    if resolved.parent != workspace or not resolved.is_dir():
        raise ValueError("مجلد runtime خارج مساحة المهمة")
    if candidate.is_symlink():
        raise ValueError("مجلد runtime تغير أثناء التحقق")
    return resolved


def _terminate_process_group(pgid, grace_seconds=0.1):
    """Stop every descendant left in the invocation's dedicated process group."""
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return
    if grace_seconds:
        time.sleep(grace_seconds)
    try:
        # Always escalate: a background child may ignore SIGTERM after its
        # parent has already exited, so waiting only for the parent is unsafe.
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run_skill_command(task_id, argv, cwd="outputs", timeout=120, allow_shell=False, on_started=None):
    workspace = get_workspace(task_id)

    if not isinstance(argv, list) or not argv or len(argv) > MAX_ARGS:
        raise ValueError("يجب إرسال الأمر كقائمة argv غير فارغة")

    if not all(isinstance(x, str) and x and "\x00" not in x for x in argv):
        raise ValueError("وسائط الأمر غير صالحة")

    executable = argv[0]
    if "/" in executable or "\\" in executable:
        raise ValueError("استخدم اسم البرنامج دون مسار مباشر")

    if executable.lower() in BLOCKED_EXECUTABLES:
        if not (
            allow_shell is True
            and executable.lower() == "bash"
            and len(argv) == 3
            and argv[1] == "-lc"
            and isinstance(argv[2], str)
            and 1 <= len(argv[2]) <= 32768
        ):
            raise ValueError("مفسرات الأوامر التفاعلية غير مسموحة")
    elif allow_shell:
        raise ValueError("وضع Bash مخصص لمفسر bash فقط")

    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool):
        raise ValueError("قيمة المهلة غير صالحة")

    timeout = max(1, min(int(timeout), MAX_TIMEOUT))
    workdir = _safe_directory(workspace, cwd)

    resolved_executable = shutil.which(executable)
    if not resolved_executable:
        return {
            "ok": False,
            "returncode": None,
            "error": f"البرنامج غير موجود: {executable}",
        }

    home = _safe_private_directory(workspace, ".runtime_home")
    temp = _safe_private_directory(workspace, ".runtime_tmp")

    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(home),
        "TMPDIR": str(temp),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }

    try:
        # Untrusted skill commands must run inside a kernel namespace sandbox.
        # Android/Termux without Bubblewrap fails closed; never silently fall
        # back to the host app's UID and filesystem.
        command = build_bubblewrap_argv(
            [resolved_executable, *argv[1:]], workspace, cwd
        )
    except (RuntimeError, ValueError, OSError) as exc:
        return {
            "ok": False,
            "returncode": None,
            "error": "Sandbox unavailable; execution refused: " + str(exc)[:1000],
            "sandboxed": False,
        }

    process = None

    def apply_child_limits():
        # POSIX limits are inherited by descendants in the process group.
        # File-backed output plus RLIMIT_FSIZE prevents unbounded PIPE capture
        # and caps each output stream at MAX_OUTPUT on supported platforms.
        if resource is None:
            return
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT, MAX_OUTPUT))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(
            resource.RLIMIT_CPU,
            (min(MAX_CPU_SECONDS, timeout + 1), min(MAX_CPU_SECONDS, timeout + 2)),
        )
        resource.setrlimit(resource.RLIMIT_NOFILE, (MAX_OPEN_FILES, MAX_OPEN_FILES))
        if hasattr(resource, "RLIMIT_AS"):
            # Per-process virtual address-space ceiling; inherited by child
            # processes as a limit, though not an aggregate task memory quota.
            resource.setrlimit(
                resource.RLIMIT_AS, (MAX_ADDRESS_SPACE, MAX_ADDRESS_SPACE)
            )

    try:
        # Temporary files avoid buffering arbitrary child output in Python
        # memory. RLIMIT_FSIZE bounds disk growth on POSIX/Android runtimes
        # that expose the resource module.
        with tempfile.TemporaryFile(mode="w+b") as stdout_file, \
             tempfile.TemporaryFile(mode="w+b") as stderr_file:
            process = subprocess.Popen(
                command,
                cwd=str(workspace),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stdout_file,
                stderr=stderr_file,
                shell=False,
                start_new_session=True,
                preexec_fn=apply_child_limits if resource is not None else None,
            )
            # Change task lifecycle only after the sandboxed process starts.
            # If sandbox setup fails, an approved task remains approved.
            if on_started is not None:
                try:
                    on_started()
                except BaseException:
                    _terminate_process_group(process.pid, grace_seconds=0)
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        pass
                    raise
            timed_out = False
            try:
                process.communicate(timeout=timeout)
                # A shell command can spawn detached/background descendants
                # and exit successfully. They must not outlive this invocation.
                _terminate_process_group(process.pid)
            except subprocess.TimeoutExpired:
                timed_out = True
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                still_running = False
                try:
                    process.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    still_running = True
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                if still_running:
                    process.communicate()

            def read_output(stream):
                stream.flush()
                stream.seek(0)
                data = stream.read(MAX_OUTPUT + 1)
                truncated = len(data) > MAX_OUTPUT
                return data[:MAX_OUTPUT].decode("utf-8", errors="replace"), truncated

            stdout, stdout_truncated = read_output(stdout_file)
            stderr, stderr_truncated = read_output(stderr_file)

        if timed_out:
            return {
                "ok": False,
                "returncode": process.returncode,
                "error": "انتهت مهلة تنفيذ الأمر؛ أُوقفت مجموعة العمليات",
                "stdout": stdout,
                "stderr": stderr,
                "stdout_truncated": stdout_truncated,
                "stderr_truncated": stderr_truncated,
            }

        return {
            "ok": process.returncode == 0,
            "returncode": process.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "stdout_truncated": stdout_truncated,
            "stderr_truncated": stderr_truncated,
            "cwd": str(workdir.relative_to(workspace)),
            "command": argv,
            "sandboxed": True,
        }

    except OSError as exc:
        return {
            "ok": False,
            "returncode": None,
            "error": str(exc)[:2000],
        }
