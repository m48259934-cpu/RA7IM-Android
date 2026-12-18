"""Safe, generic reader for installed skills. Never executes skill code."""

import os
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SKILLS_ROOT = (PROJECT_ROOT / "storage" / "skills").resolve()

MAX_FILES = 500
MAX_FILE_SIZE = 512 * 1024
MAX_TOTAL_TEXT = 5 * 1024 * 1024

TEXT_EXTENSIONS = {
    ".md", ".txt", ".py", ".js", ".mjs", ".cjs",
    ".html", ".htm", ".css", ".json", ".yaml", ".yml",
    ".toml", ".ini", ".cfg", ".sh", ".xml", ".svg",
    ".ts", ".tsx", ".jsx", ".java", ".kt", ".sql",
    ".c", ".h", ".cpp", ".rs", ".go", ".rb", ".php",
    ".bat", ".ps1", ".rst", ".csv"
}

IGNORED_DIRS = {
    ".git", ".venv", "venv", "node_modules",
    "__pycache__", ".pytest_cache"
}

SENSITIVE_NAMES = {
    ".env", ".env.local", "credentials.json",
    "secrets.json", "id_rsa", "id_ed25519"
}

SENSITIVE_SUFFIXES = {
    ".pem", ".key", ".p12", ".pfx", ".keystore"
}


def _inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _is_text(path, data):
    if path.suffix.lower() in TEXT_EXTENSIONS:
        return True

    if b"\x00" in data:
        return False

    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def read_skill(skill_id, skills_root=None):
    """Read skill instructions from the installed or supplied controlled root."""

    if not isinstance(skill_id, str):
        return {"ok": False, "error": "Invalid skill ID"}

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", skill_id):
        return {"ok": False, "error": "Invalid skill ID"}

    base = Path(skills_root).resolve() if skills_root is not None else SKILLS_ROOT

    try:
        root = (base / skill_id).resolve(strict=True)
    except (OSError, RuntimeError):
        return {"ok": False, "error": "Skill not found"}

    if not _inside(root, base) or not root.is_dir():
        return {"ok": False, "error": "Invalid skill directory"}

    files = []
    errors = []
    incomplete_reasons = []
    total_text = 0
    file_count = 0
    skill_md = None
    truncated = False

    def record_walk_error(exc):
        failed_path = getattr(exc, "filename", None)
        try:
            relative = Path(failed_path).relative_to(root).as_posix() if failed_path else "."
        except (ValueError, TypeError):
            relative = "."
        incomplete_reasons.append("directory_read_error:" + relative)
        errors.append({
            "path": relative,
            "error": type(exc).__name__,
        })

    for current, dirs, names in os.walk(
        root, followlinks=False, onerror=record_walk_error
    ):
        current_path = Path(current)

        dirs[:] = sorted(
            name for name in dirs
            if name not in IGNORED_DIRS
            and not name.startswith(".")
            and not (current_path / name).is_symlink()
        )

        for name in sorted(names):
            path = current_path / name
            relative = path.relative_to(root).as_posix()

            file_count += 1
            if file_count > MAX_FILES:
                truncated = True
                break

            if path.is_symlink() or name.startswith("."):
                continue

            if name.lower() in SENSITIVE_NAMES:
                files.append({
                    "path": relative,
                    "kind": "excluded_sensitive",
                })
                continue

            if path.suffix.lower() in SENSITIVE_SUFFIXES:
                files.append({
                    "path": relative,
                    "kind": "excluded_sensitive",
                })
                continue

            try:
                resolved = path.resolve(strict=True)
                if not _inside(resolved, root) or not resolved.is_file():
                    continue

                size = resolved.stat().st_size

                if size > MAX_FILE_SIZE:
                    incomplete_reasons.append("oversize_file:" + relative)
                    files.append({
                        "path": relative,
                        "size": size,
                        "kind": "oversize",
                    })
                    continue

                data = resolved.read_bytes()

                if not _is_text(path, data):
                    files.append({
                        "path": relative,
                        "size": size,
                        "kind": "binary",
                    })
                    continue

                if total_text + len(data) > MAX_TOTAL_TEXT:
                    files.append({
                        "path": relative,
                        "size": size,
                        "kind": "text_limit",
                    })
                    truncated = True
                    incomplete_reasons.append("text_limit:" + relative)
                    continue

                content = data.decode("utf-8-sig")
                total_text += len(data)

                files.append({
                    "path": relative,
                    "size": size,
                    "kind": "text",
                    "content": content,
                })

                if relative.lower() == "skill.md":
                    skill_md = content

            except (OSError, UnicodeError, RuntimeError) as exc:
                incomplete_reasons.append("read_error:" + relative)
                errors.append({
                    "path": relative,
                    "error": type(exc).__name__,
                })

        if file_count > MAX_FILES:
            break

    if skill_md is None:
        return {
            "ok": False,
            "error": "SKILL.md not found or unreadable",
            "skill_id": skill_id,
            "files": files,
            "errors": errors,
        }

    if truncated:
        incomplete_reasons.append("file_or_text_limit_reached")

    read_complete = not incomplete_reasons and not errors

    return {
        "ok": True,
        "skill_id": skill_id,
        "skill_md": skill_md,
        "files": files,
        "file_count": len(files),
        "text_bytes": total_text,
        "truncated": truncated,
        "errors": errors,
        "read_complete": read_complete,
        "incomplete_reasons": incomplete_reasons,
        "executed_code": False,
    }
