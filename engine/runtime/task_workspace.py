"""Safe, approval-gated file access for an individual skill task workspace.

The skill source is readable, but writes are limited to the task work and output areas.
"""

from pathlib import Path, PurePosixPath

from engine.runtime.execution_controller import controller
from engine.runtime.skill_workspace import get_workspace

MAX_READ_BYTES = 256 * 1024
MAX_WRITE_BYTES = 2 * 1024 * 1024
MAX_LIST = 300
SENSITIVE_NAMES = {
    ".env", ".env.local", "credentials.json", "secrets.json",
    "id_rsa", "id_ed25519",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}


def _relative_path(value, allow_empty=False):
    if not isinstance(value, str) or len(value) > 500:
        raise ValueError("Invalid workspace path")
    value = value.strip()
    if not value and allow_empty:
        return PurePosixPath(".")
    if not value or "\\" in value or "\x00" in value or ":" in value:
        raise ValueError("Invalid workspace path")
    path = PurePosixPath(value)
    if path.is_absolute() or any(
        part in ("", ".", "..") or part.startswith(".")
        or part.casefold() in SENSITIVE_NAMES
        or Path(part).suffix.casefold() in SENSITIVE_SUFFIXES
        for part in path.parts
    ):
        raise ValueError("Workspace path is not allowed")
    return path


def _root(task_id):
    root = get_workspace(task_id).resolve(strict=True)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Task workspace is not a safe directory")
    return root


def _target(root, relative, write=False):
    path = _relative_path(relative)
    if write and not (
        path.parts[:2] == ("skill", "work")
        or path.parts[0] == "outputs"
    ):
        raise PermissionError("Writes are allowed only in skill/work and outputs")
    current = root
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Symbolic links are not allowed in task workspaces")
    resolved = current.resolve(strict=False)
    if not resolved.is_relative_to(root):
        raise ValueError("Workspace path escapes the task workspace")
    return current


def _require_approval(task_id):
    task = controller.get_task(task_id)
    if (
        task.get("execution_authorized") is not True
        or task.get("state") not in {"approved", "running"}
    ):
        raise PermissionError("Explicit task approval is required before writing files")
    return task


def list_task_workspace_files(task_id, directory="", limit=200):
    root = _root(task_id)
    relative = _relative_path(directory, allow_empty=True)
    folder = root if str(relative) == "." else _target(root, str(relative))
    if not folder.is_dir():
        raise ValueError("Workspace directory does not exist")
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("Invalid file listing limit")
    limit = max(1, min(limit, MAX_LIST))
    files = []
    for item in sorted(folder.rglob("*")):
        if item.is_symlink():
            raise ValueError("Symbolic link detected in task workspace")
        if not item.is_file():
            continue
        rel = item.relative_to(root).as_posix()
        if any(part.startswith(".") for part in PurePosixPath(rel).parts):
            continue
        files.append({"path": rel, "size": item.stat().st_size})
        if len(files) >= limit:
            break
    return {"task_id": task_id, "directory": directory, "files": files, "count": len(files)}


def read_task_workspace_file(task_id, path, offset=0, limit=8000):
    root = _root(task_id)
    target = _target(root, path)
    if not target.is_file():
        raise ValueError("Workspace file does not exist")
    if target.stat().st_size > MAX_READ_BYTES:
        raise ValueError("Workspace file exceeds the read limit")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("Invalid file offset")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 8000:
        raise ValueError("Invalid file read limit")
    content = target.read_text(encoding="utf-8")
    if offset > len(content):
        raise ValueError("File offset exceeds file length")
    chunk = content[offset:offset + limit]
    next_offset = offset + len(chunk)
    return {
        "task_id": task_id, "path": path, "content": chunk,
        "offset": offset, "next_offset": next_offset,
        "total_chars": len(content), "eof": next_offset >= len(content),
    }


def write_task_workspace_file(task_id, path, content):
    _require_approval(task_id)
    if not isinstance(content, str):
        raise ValueError("File content must be text")
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_WRITE_BYTES:
        raise ValueError("Workspace file exceeds the write limit")
    root = _root(task_id)
    target = _target(root, path, write=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Re-check every path component after creating directories.
    target = _target(root, path, write=True)
    if target.exists() and not target.is_file():
        raise ValueError("Target is not a regular file")
    if target.exists() and target.is_symlink():
        raise ValueError("Symbolic links cannot be overwritten")
    target.write_text(content, encoding="utf-8")
    return {
        "ok": True, "task_id": task_id, "path": path,
        "size": target.stat().st_size, "created": True,
    }
