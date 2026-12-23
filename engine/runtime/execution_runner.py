"""Controlled argv-based runner for a task workspace."""

import os
import shutil
import signal
import subprocess
from pathlib import Path

from engine.runtime.skill_workspace import get_workspace

MAX_TIMEOUT = 300
MAX_OUTPUT = 1024 * 1024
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


def run_skill_command(task_id, argv, cwd="outputs", timeout=120):
    workspace = get_workspace(task_id)

    if not isinstance(argv, list) or not argv or len(argv) > MAX_ARGS:
        raise ValueError("يجب إرسال الأمر كقائمة argv غير فارغة")

    if not all(isinstance(x, str) and x and "\x00" not in x for x in argv):
        raise ValueError("وسائط الأمر غير صالحة")

    executable = argv[0]
    if "/" in executable or "\\" in executable:
        raise ValueError("استخدم اسم البرنامج دون مسار مباشر")

    if executable.lower() in BLOCKED_EXECUTABLES:
        raise ValueError("مفسرات الأوامر التفاعلية غير مسموحة")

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

    command = [resolved_executable, *argv[1:]]

    process = None
    try:
        # Isolate the command in its own process group so timeout cleanup also
        # terminates descendants instead of leaving background work running.
        process = subprocess.Popen(
            command,
            cwd=str(workdir),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            shell=False,
            start_new_session=True,
        )
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                stdout, stderr = process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                stdout, stderr = process.communicate()
            return {
                "ok": False,
                "returncode": process.returncode,
                "error": "انتهت مهلة تنفيذ الأمر؛ أُوقفت مجموعة العمليات",
                "stdout": str(stdout or exc.stdout or "")[:MAX_OUTPUT],
                "stderr": str(stderr or exc.stderr or "")[:MAX_OUTPUT],
            }

        stdout = stdout or ""
        stderr = stderr or ""
        return {
            "ok": process.returncode == 0,
            "returncode": process.returncode,
            "stdout": stdout[:MAX_OUTPUT],
            "stderr": stderr[:MAX_OUTPUT],
            "stdout_truncated": len(stdout) > MAX_OUTPUT,
            "stderr_truncated": len(stderr) > MAX_OUTPUT,
            "cwd": str(workdir.relative_to(workspace)),
            "command": argv,
        }

    except OSError as exc:
        return {
            "ok": False,
            "returncode": None,
            "error": str(exc)[:2000],
        }
