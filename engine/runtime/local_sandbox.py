"""Capability-gated local sandbox planning.

This module never labels a plain subprocess/workspace as a security sandbox.
On Linux, Bubblewrap can provide namespaces and a constrained filesystem view.
Android/Termux commonly lacks the required user-namespace support; in that case
callers must fail closed for untrusted skill execution or request an explicit,
user-visible compatibility override outside this module.
"""
from __future__ import annotations

import os
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class SandboxCapabilities:
    platform: str
    bubblewrap_available: bool
    user_namespaces_likely: bool
    kernel_sandbox_available: bool
    network_isolation_available: bool
    status: str
    explanation: str


def detect_sandbox_capabilities() -> dict:
    android = "ANDROID_ROOT" in os.environ or "ANDROID_DATA" in os.environ
    bwrap = shutil.which("bwrap")
    linux = sys.platform.startswith("linux")
    available = bool(linux and bwrap)
    result = SandboxCapabilities(
        platform="android" if android else sys.platform,
        bubblewrap_available=bool(bwrap),
        user_namespaces_likely=bool(linux and not android),
        kernel_sandbox_available=available,
        network_isolation_available=available,
        status="available" if available else "unavailable",
        explanation=(
            "Bubblewrap is present; runtime namespace probing is still required."
            if available else
            "No supported kernel sandbox detected. Workspace separation and "
            "resource limits are defense-in-depth, not isolation from the app."
        ),
    )
    return asdict(result)


def build_bubblewrap_argv(argv: list[str], workspace: str | Path,
                          workdir: str | Path = "outputs") -> list[str]:
    """Build a fail-closed, networkless bwrap command for a task workspace."""
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise RuntimeError("لا تتوفر Bubblewrap؛ لا يمكن تشغيل المهمة كـ Sandbox")
    if not isinstance(argv, list) or not argv or not all(
        isinstance(x, str) and x and "\\x00" not in x for x in argv
    ):
        raise ValueError("وسائط التنفيذ غير صالحة")

    root = Path(workspace).resolve(strict=True)
    relative = Path(workdir)
    if relative.is_absolute() or any(p in ("", ".", "..") for p in relative.parts):
        raise ValueError("مسار العمل غير صالح")
    cwd = (root / relative).resolve(strict=True)
    if root not in cwd.parents and cwd != root:
        raise ValueError("مسار العمل خارج مساحة المهمة")

    # Read-only host view; only this task workspace is writable. No network
    # namespace is shared. Do not expose the host's Docker/Podman sockets.
    command = [
        bwrap, "--die-with-parent", "--new-session", "--unshare-all",
        "--tmpfs", "/", "--proc", "/proc", "--dev", "/dev",
    ]
    # Expose only standard runtime directories, never host home, /data,
    # /storage, or application-private roots.
    for system_path in ("/usr", "/bin", "/sbin", "/lib", "/lib64"):
        if Path(system_path).exists():
            command.extend(["--ro-bind", system_path, system_path])
    command.extend([
        "--bind", str(root), str(root),
        "--tmpfs", "/tmp", "--chdir", str(cwd), "--", *argv,
    ])
    return command


def require_kernel_sandbox() -> None:
    caps = detect_sandbox_capabilities()
    if not caps["kernel_sandbox_available"]:
        raise RuntimeError(caps["explanation"])
