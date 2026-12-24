"""Safe lifecycle manager for a user-provided local llama.cpp GGUF model.

This module never downloads models and never binds llama-server to a non-loopback
interface. Model files must live under the configured models directory.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


DEFAULT_MODELS_DIR = Path(__file__).resolve().parent.parent / "storage" / "models"
MAX_MODEL_BYTES = 64 * 1024 * 1024 * 1024


class LocalModelError(RuntimeError):
    """A local model runtime could not be safely started or stopped."""


class LlamaCppRuntime:
    def __init__(self, models_dir=None, executable=None, host="127.0.0.1",
                 port=8081, popen=None, opener=None, clock=None, sleeper=None):
        if host != "127.0.0.1":
            raise ValueError("llama-server must bind to 127.0.0.1 only")
        if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
            raise ValueError("Local model port must be between 1024 and 65535")
        self.models_dir = Path(models_dir or DEFAULT_MODELS_DIR).expanduser().resolve()
        self.executable = executable
        self.host = host
        self.port = port
        self._popen = popen or subprocess.Popen
        self._opener = opener or urlopen
        self._clock = clock or time.monotonic
        self._sleep = sleeper or time.sleep
        self.process = None
        self.model_path = None

    def _resolve_executable(self):
        candidate = self.executable or shutil.which("llama-server")
        if not candidate:
            raise LocalModelError(
                "llama-server غير مثبت أو غير موجود في PATH؛ لم يتم تنزيل أي شيء."
            )
        resolved = shutil.which(candidate) if os.path.sep not in candidate else candidate
        if not resolved or not Path(resolved).is_file() or not os.access(resolved, os.X_OK):
            raise LocalModelError("ملف llama-server غير صالح أو غير قابل للتنفيذ")
        return str(Path(resolved).resolve())

    def _resolve_model(self, model_file):
        raw = Path(model_file).expanduser()
        candidate = raw if raw.is_absolute() else self.models_dir / raw
        # Reject symlinks before resolving, including a symlinked path component.
        probe = candidate
        while True:
            if probe.is_symlink():
                raise LocalModelError("روابط symlink غير مسموحة لملف النموذج")
            if probe == probe.parent:
                break
            probe = probe.parent
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(self.models_dir)
        except (OSError, ValueError) as exc:
            raise LocalModelError("يجب أن يكون ملف النموذج داخل storage/models") from exc
        if not resolved.is_file() or resolved.suffix.lower() != ".gguf":
            raise LocalModelError("يجب اختيار ملف GGUF صالح")
        size = resolved.stat().st_size
        if size <= 0 or size > MAX_MODEL_BYTES:
            raise LocalModelError("حجم ملف GGUF خارج الحدود المسموحة")
        return resolved

    @property
    def endpoint(self):
        return f"http://{self.host}:{self.port}/v1/chat/completions"

    def is_ready(self):
        try:
            with self._opener(f"http://{self.host}:{self.port}/health", timeout=1) as response:
                return 200 <= response.status < 300
        except (OSError, URLError, TimeoutError, ValueError):
            return False

    def start(self, model_file, *, context_size=None, threads=None, startup_timeout=30):
        if self.process is not None and self.process.poll() is None:
            raise LocalModelError("يوجد محرك نموذج محلي يعمل بالفعل")
        model = self._resolve_model(model_file)
        executable = self._resolve_executable()
        args = [executable, "--host", self.host, "--port", str(self.port),
                "--model", str(model)]
        if context_size is not None:
            if isinstance(context_size, bool) or not isinstance(context_size, int) or not 512 <= context_size <= 131072:
                raise ValueError("context_size خارج الحدود المسموحة")
            args += ["--ctx-size", str(context_size)]
        if threads is not None:
            if isinstance(threads, bool) or not isinstance(threads, int) or not 1 <= threads <= 256:
                raise ValueError("threads خارج الحدود المسموحة")
            args += ["--threads", str(threads)]
        self.process = self._popen(args, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   close_fds=True)
        self.model_path = model
        deadline = self._clock() + max(1, min(float(startup_timeout), 120))
        while self._clock() < deadline:
            if self.process.poll() is not None:
                self.process = None
                self.model_path = None
                raise LocalModelError("توقف llama-server قبل أن يصبح جاهزًا")
            if self.is_ready():
                return {"ok": True, "endpoint": self.endpoint,
                        "model": model.name, "pid": self.process.pid}
            self._sleep(0.25)
        self.stop()
        raise LocalModelError("انتهت مهلة انتظار جاهزية llama-server")

    def stop(self, timeout=5):
        process = self.process
        if process is None:
            return {"ok": True, "stopped": False}
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=max(1, min(float(timeout), 30)))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        self.process = None
        self.model_path = None
        return {"ok": True, "stopped": True}
