from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Literal

from fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
import uvicorn

ROOT = Path(os.environ.get("RA7IM_PROJECT_ROOT", Path(__file__).resolve().parents[1])).resolve()
HOST = "127.0.0.1"
PORT = int(os.environ.get("RA7IM_BRIDGE_PORT", "8766"))
TOKEN = os.environ.get("RA7IM_BRIDGE_TOKEN", "")

if len(TOKEN) < 32:
    raise RuntimeError("Set RA7IM_BRIDGE_TOKEN to a random secret of at least 32 characters.")

mcp = FastMCP("RA7IM Termux Bridge")


def project_path(relative_path: str) -> Path:
    candidate = (ROOT / relative_path).resolve()
    if candidate != ROOT and ROOT not in candidate.parents:
        raise ValueError("Path escapes the RA7IM project directory.")
    if any(part.startswith(".") for part in Path(relative_path).parts):
        raise ValueError("Hidden paths are not accessible through the bridge.")
    return candidate


@mcp.tool()
def bridge_health() -> dict:
    """Return bridge status and the configured project root (no secrets)."""
    return {"ok": True, "project_root": str(ROOT), "python": os.sys.version.split()[0]}


@mcp.tool()
def list_project_files(directory: str = ".", limit: int = 200) -> dict:
    """List non-hidden files under the RA7IM project; never follows symlinks."""
    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    base = project_path(directory)
    if not base.is_dir():
        raise ValueError("Directory does not exist")
    items = []
    for path in sorted(base.rglob("*")):
        if len(items) >= limit:
            break
        if path.is_symlink() or any(part.startswith(".") for part in path.relative_to(ROOT).parts):
            continue
        if path.is_file():
            items.append({"path": str(path.relative_to(ROOT)), "size": path.stat().st_size})
    return {"files": items, "count": len(items), "truncated": len(items) == limit}


@mcp.tool()
def read_project_file(path: str, max_chars: int = 30000) -> dict:
    """Read a UTF-8 text file from the project; bounded to 30,000 characters."""
    if not 1 <= max_chars <= 30000:
        raise ValueError("max_chars must be between 1 and 30000")
    target = project_path(path)
    if target.is_symlink() or not target.is_file():
        raise ValueError("File does not exist or is a symlink")
    data = target.read_bytes()
    if len(data) > 2_000_000:
        raise ValueError("File exceeds the 2 MB safety limit")
    text = data.decode("utf-8")
    return {"path": path, "sha256": hashlib.sha256(data).hexdigest(), "content": text[:max_chars], "truncated": len(text) > max_chars}


@mcp.tool()
def write_project_file(path: str, content: str, expected_sha256: str, confirm_overwrite: bool = False) -> dict:
    """Write one project file only after the caller supplies its current SHA-256 and confirms overwrite. Existing file is backed up."""
    target = project_path(path)
    if not confirm_overwrite:
        raise ValueError("Explicit confirm_overwrite=true is required.")
    if target.is_symlink() or not target.is_file():
        raise ValueError("Only existing regular files can be updated by this tool.")
    current = target.read_bytes()
    actual = hashlib.sha256(current).hexdigest()
    if actual != expected_sha256:
        raise ValueError("File changed since it was read; fetch it again before writing.")
    if len(content.encode("utf-8")) > 2_000_000:
        raise ValueError("New content exceeds the 2 MB safety limit.")
    backup_dir = ROOT / ".ra7im-bridge-backups"
    backup_dir.mkdir(mode=0o700, exist_ok=True)
    backup = backup_dir / (target.name + "." + actual[:12] + ".bak")
    backup.write_bytes(current)
    temporary = target.with_name(target.name + ".ra7im-tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, target)
    new_hash = hashlib.sha256(target.read_bytes()).hexdigest()
    return {"ok": True, "path": path, "backup": str(backup.relative_to(ROOT)), "sha256": new_hash}


CHECKS = {
    "git_status": ["git", "status", "--short", "--branch"],
    "git_last_commit": ["git", "log", "-1", "--format=%H%n%cs%n%s"],
    "python_syntax": ["python", "-m", "py_compile", "assistant/server.py", "tool/agent.py", "tool/registry.py"],
    "document_tests": ["python", "-m", "unittest", "tests.test_document_extraction", "-v"],
    "frontend_build": ["npm", "run", "build"],
}


@mcp.tool()
def run_project_check(check: Literal["git_status", "git_last_commit", "python_syntax", "document_tests", "frontend_build"]) -> dict:
    """Run only a predefined, non-interactive project check. No arbitrary shell commands are accepted."""
    command = CHECKS[check]
    cwd = ROOT / "ra7im-web" if check == "frontend_build" else ROOT
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=900, check=False)
    output = (result.stdout + "\n" + result.stderr)[-20000:]
    return {"check": check, "command": command, "returncode": result.returncode, "ok": result.returncode == 0, "output": output}


class BearerGuard(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/health":
            return JSONResponse({"ok": True, "service": "ra7im-termux-bridge"})
        supplied = request.headers.get("authorization", "")
        expected = "Bearer " + TOKEN
        if not __import__("hmac").compare_digest(supplied, expected):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)


if __name__ == "__main__":
    app = mcp.streamable_http_app()
    app.add_middleware(BearerGuard)
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
