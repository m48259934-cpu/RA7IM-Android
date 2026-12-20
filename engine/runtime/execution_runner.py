"""Controlled argv-based runner for a task workspace."""

import os
import shutil
import subprocess
import tempfile
import threading
import signal
import time
from pathlib import Path

from engine.runtime.skill_workspace import get_workspace

MAX_TIMEOUT = 300
MAX_OUTPUT = 1024 * 1024
OUTPUT_DRAIN_GRACE_SECONDS = 1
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


def _safe_stdout_target(workspace, relative):
    if not isinstance(relative, str) or not relative:
        raise ValueError("مسار stdout غير صالح")
    parts = Path(relative).parts
    if (len(parts) != 2 or parts[0] not in {"work", "outputs"}
            or parts[1] in {"", ".", ".."} or parts[1].startswith(".")
            or "/" in parts[1] or "\\" in parts[1]):
        raise ValueError("يُسمح بملف مباشر داخل work أو outputs فقط")
    parent = _safe_directory(workspace, parts[0])
    target = parent / parts[1]
    if target.is_symlink() or target.exists():
        raise ValueError("ملف stdout موجود مسبقًا أو غير آمن")
    try:
        target.resolve(strict=False).relative_to(workspace)
    except ValueError as exc:
        raise ValueError("مسار stdout خارج مساحة المهمة") from exc
    return target


def _add_termux_runtime_environment(env):
    """Expose only trusted Termux runtime library/font paths to task processes."""
    prefix_value = os.environ.get("PREFIX")
    if not prefix_value:
        return

    prefix = Path(prefix_value)
    try:
        if not prefix.is_absolute() or prefix.is_symlink() or not prefix.is_dir():
            return
        resolved_prefix = prefix.resolve(strict=True)
    except (OSError, RuntimeError):
        return

    env["PREFIX"] = str(resolved_prefix)

    # Termux native executables and Python extensions commonly depend on
    # shared libraries under $PREFIX/lib. Do not inherit arbitrary
    # LD_LIBRARY_PATH entries from the parent process.
    library_dir = resolved_prefix / "lib"
    if library_dir.is_dir() and not library_dir.is_symlink():
        try:
            env["LD_LIBRARY_PATH"] = str(library_dir.resolve(strict=True))
        except (OSError, RuntimeError):
            pass

    # Fontconfig in Termux uses its own configuration tree. Preserve the
    # trusted prefix paths so Chromium can render Arabic with installed fonts.
    font_dir = resolved_prefix / "etc" / "fonts"
    if font_dir.is_dir() and not font_dir.is_symlink():
        try:
            env["FONTCONFIG_PATH"] = str(font_dir.resolve(strict=True))
            font_config = font_dir / "fonts.conf"
            if font_config.is_file() and not font_config.is_symlink():
                env["FONTCONFIG_FILE"] = str(font_config.resolve(strict=True))
        except (OSError, RuntimeError):
            pass



def _drain_bounded(stream, limit, destination=None):
    """Drain the full child pipe; cap memory capture, not redirected file output."""
    captured = bytearray()
    total = 0
    try:
        while True:
            chunk = stream.read(64 * 1024)
            if not chunk:
                break
            remaining = max(0, limit - len(captured))
            if remaining:
                captured.extend(chunk[:remaining])
            if destination is not None:
                destination.write(chunk)
            total += len(chunk)
    finally:
        stream.close()
    return bytes(captured), total


def _drain_to_result(stream, limit, destination, result, errors):
    """Run a drain in a thread while reporting failures to the caller."""
    try:
        result.append(_drain_bounded(stream, limit, destination))
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {str(exc)[:500]}")


def _decode_output(data):
    return data.decode("utf-8", errors="replace")


def _terminate_process_group(process):
    """Stop the complete command process group, not only its direct parent."""
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except ProcessLookupError:
        pass
    except OSError:
        try:
            process.kill()
        except OSError:
            pass

def run_skill_command(task_id, argv, cwd="outputs", timeout=120, stdout_path=None):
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

    # Runtime-owned directories must be created and resolved with the same
    # workspace containment and symlink checks as command working directories.
    # A prior task stage must not be able to redirect HOME or TMPDIR outside
    # this task by planting a symlink at either path.
    home = _safe_directory(workspace, ".runtime_home")
    temp = _safe_directory(workspace, ".runtime_tmp")

    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(home),
        "TMPDIR": str(temp),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }

    _add_termux_runtime_environment(env)

    # A configured system Chromium may live outside PATH. Preserve only an
    # existing executable explicitly selected by the local environment.
    for variable in ("RA7IM_CHROMIUM_EXECUTABLE", "CHROMIUM_EXECUTABLE_PATH"):
        configured = os.environ.get(variable)
        if not configured:
            continue
        candidate = Path(configured)
        try:
            if (
                candidate.is_absolute()
                and candidate.is_file()
                and not candidate.is_symlink()
                and os.access(candidate, os.X_OK)
            ):
                env[variable] = str(candidate.resolve(strict=True))
        except (OSError, RuntimeError):
            continue

    # HOME is isolated per task, but Playwright may already have been installed
    # by the user or by an earlier approved setup step. Preserve only an
    # existing browser-cache directory so rendering can reuse that installation.
    browser_cache_candidates = []
    configured_browser_cache = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if configured_browser_cache and configured_browser_cache != "0":
        browser_cache_candidates.append(Path(configured_browser_cache))
    browser_cache_candidates.extend([
        home / ".cache" / "ms-playwright",
        Path.home() / ".cache" / "ms-playwright",
    ])
    for browser_cache in browser_cache_candidates:
        if browser_cache.is_dir() and not browser_cache.is_symlink():
            env["PLAYWRIGHT_BROWSERS_PATH"] = str(
                browser_cache.resolve(strict=True)
            )
            break

    command = [resolved_executable, *argv[1:]]
    stdout_stream = None
    stdout_capture = bytearray()
    stderr_capture = bytearray()
    stdout_total = 0
    stderr_total = 0
    timed_out = False
    stdout_thread = None
    stderr_thread = None

    try:
        if stdout_path is not None:
            target = _safe_stdout_target(workspace, stdout_path)
            stdout_stream = target.open("xb")

        process = subprocess.Popen(
            command,
            cwd=str(workdir),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            start_new_session=(os.name == "posix"),
        )

        stdout_result = []
        stderr_result = []
        drain_errors = []
        stdout_thread = threading.Thread(
            target=_drain_to_result,
            args=(process.stdout, MAX_OUTPUT, stdout_stream, stdout_result, drain_errors),
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=_drain_to_result,
            args=(process.stderr, MAX_OUTPUT, None, stderr_result, drain_errors),
            daemon=True,
        )
        stdout_thread.start()
        stderr_thread.start()

        deadline = time.monotonic() + timeout
        while True:
            if drain_errors:
                _terminate_process_group(process)
                process.wait()
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                _terminate_process_group(process)
                process.wait()
                break
            try:
                process.wait(timeout=min(0.05, remaining))
                break
            except subprocess.TimeoutExpired:
                continue

        # A completed command may leave descendants holding inherited pipe
        # descriptors open. Bound the drain wait, then terminate the command
        # process group and give the readers one final bounded chance to reach EOF.
        stdout_thread.join(timeout=OUTPUT_DRAIN_GRACE_SECONDS)
        stderr_thread.join(timeout=OUTPUT_DRAIN_GRACE_SECONDS)
        if stdout_thread.is_alive() or stderr_thread.is_alive():
            _terminate_process_group(process)
            stdout_thread.join(timeout=OUTPUT_DRAIN_GRACE_SECONDS)
            stderr_thread.join(timeout=OUTPUT_DRAIN_GRACE_SECONDS)

        drain_incomplete = stdout_thread.is_alive() or stderr_thread.is_alive()
        if stdout_result:
            stdout_bytes, stdout_total = stdout_result[0]
            stdout_capture.extend(stdout_bytes)
        if stderr_result:
            stderr_bytes, stderr_total = stderr_result[0]
            stderr_capture.extend(stderr_bytes)

        if stdout_stream is not None:
            stdout_stream.flush()
            stdout_stream.close()
            stdout_stream = None

        stdout = _decode_output(stdout_capture)
        stderr = _decode_output(stderr_capture)
        if drain_errors:
            return {
                "ok": False,
                "returncode": process.returncode,
                "error": "فشل تصريف مخرجات الأمر: " + "; ".join(drain_errors)[:1000],
                "stdout": stdout,
                "stderr": stderr,
                "stdout_truncated": stdout_total > MAX_OUTPUT,
                "stderr_truncated": stderr_total > MAX_OUTPUT,
                "drain_error": True,
            }
        if drain_incomplete:
            return {
                "ok": False,
                "returncode": process.returncode,
                "error": "تعذر إغلاق منافذ إخراج الأمر بعد تنظيف العمليات الفرعية",
                "stdout": stdout,
                "stderr": stderr,
                "stdout_truncated": stdout_total > MAX_OUTPUT,
                "stderr_truncated": stderr_total > MAX_OUTPUT,
                "drain_incomplete": True,
            }
        if timed_out:
            return {
                "ok": False,
                "returncode": None,
                "error": "انتهت مهلة تنفيذ الأمر",
                "stdout": stdout,
                "stderr": stderr,
                "stdout_truncated": stdout_total > MAX_OUTPUT,
                "stderr_truncated": stderr_total > MAX_OUTPUT,
            }

        return {
            "ok": process.returncode == 0,
            "returncode": process.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "stdout_truncated": stdout_total > MAX_OUTPUT,
            "stderr_truncated": stderr_total > MAX_OUTPUT,
            "cwd": str(workdir.relative_to(workspace)),
            "command": argv,
            "stdout_path": stdout_path,
        }

    except OSError as exc:
        if stdout_stream is not None:
            stdout_stream.close()
            stdout_stream = None
        return {
            "ok": False,
            "returncode": None,
            "error": str(exc)[:2000],
        }
