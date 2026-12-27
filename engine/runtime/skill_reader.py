"""Progressive, data-only reader for user-provided skills.

Discovery reads metadata only. Full instructions and reference documents are
opened explicitly; scripts and assets are never traversed or executed.
"""
import re
from pathlib import Path, PurePosixPath

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SKILLS_ROOT = (PROJECT_ROOT / "storage" / "skills").resolve()
MAX_METADATA_BYTES = 64 * 1024
MAX_INSTRUCTIONS_BYTES = 256 * 1024
MAX_REFERENCE_BYTES = 256 * 1024
TEXT_EXTENSIONS = {
    ".md", ".txt", ".rst", ".json", ".yaml", ".yml", ".toml", ".csv"
}
SENSITIVE_NAMES = {".env", ".env.local", "credentials.json", "secrets.json",
                   "id_rsa", "id_ed25519"}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}


def _inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _skill_root(skill_id, skills_root=None):
    if not isinstance(skill_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", skill_id
    ):
        raise ValueError("Invalid skill ID")
    base = Path(skills_root).resolve() if skills_root is not None else SKILLS_ROOT
    root = (base / skill_id).resolve(strict=True)
    if not _inside(root, base) or not root.is_dir() or (base / skill_id).is_symlink():
        raise ValueError("Invalid skill directory")
    return root


def _read_text_file(path, root, limit):
    if path.is_symlink():
        raise ValueError("Symbolic links are not readable")
    resolved = path.resolve(strict=True)
    if not _inside(resolved, root) or not resolved.is_file():
        raise ValueError("File is outside the skill or is not regular")
    size = resolved.stat().st_size
    if size > limit:
        raise ValueError("Skill document exceeds the size limit")
    if path.name.startswith(".") or path.name.casefold() in SENSITIVE_NAMES:
        raise ValueError("Sensitive or hidden files are not readable")
    if path.suffix.casefold() in SENSITIVE_SUFFIXES:
        raise ValueError("Sensitive files are not readable")
    if path.suffix.casefold() not in TEXT_EXTENSIONS:
        raise ValueError("Only documented text formats can be read")
    data = resolved.read_bytes()
    if b"\x00" in data:
        raise ValueError("Binary files are not readable")
    return data.decode("utf-8-sig")


def _frontmatter(skill_md):
    if not skill_md.startswith("---"):
        raise ValueError("SKILL.md must begin with YAML frontmatter")
    parts = skill_md.split("---", 2)
    if len(parts) != 3:
        raise ValueError("Malformed SKILL.md frontmatter")
    try:
        import yaml
        metadata = yaml.safe_load(parts[1])
    except Exception as exc:
        raise ValueError("Invalid SKILL.md frontmatter") from exc
    if not isinstance(metadata, dict):
        raise ValueError("Skill metadata must be a YAML mapping")
    name = metadata.get("name")
    description = metadata.get("description")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Skill name is missing")
    if not isinstance(description, str) or not description.strip():
        raise ValueError("Skill description is missing")
    return {"name": name.strip(), "description": description.strip()}


def _read_frontmatter_only(path, root):
    """Read only the bounded YAML header; never load the instruction body."""
    if path.is_symlink():
        raise ValueError("Symbolic links are not readable")
    resolved = path.resolve(strict=True)
    if not _inside(resolved, root) or not resolved.is_file():
        raise ValueError("File is outside the skill or is not regular")
    if path.name.startswith(".") or path.suffix.casefold() != ".md":
        raise ValueError("Invalid skill metadata file")
    header = bytearray()
    with resolved.open("rb") as stream:
        first = stream.readline(MAX_METADATA_BYTES + 1)
        if first.rstrip(b"\\r\\n") != b"---":
            raise ValueError("SKILL.md must begin with YAML frontmatter")
        header.extend(first)
        while len(header) <= MAX_METADATA_BYTES:
            line = stream.readline(MAX_METADATA_BYTES + 1)
            if not line:
                raise ValueError("Malformed SKILL.md frontmatter")
            header.extend(line)
            if line.rstrip(b"\\r\\n") == b"---":
                break
        else:
            raise ValueError("Skill metadata exceeds the size limit")
    if len(header) > MAX_METADATA_BYTES:
        raise ValueError("Skill metadata exceeds the size limit")
    try:
        return _frontmatter(header.decode("utf-8-sig"))
    except UnicodeError as exc:
        raise ValueError("Skill metadata is not valid UTF-8") from exc


def list_skill_metadata(skills_root=None):
    """Return only name/description for immediate skill discovery."""
    base = Path(skills_root).resolve() if skills_root is not None else SKILLS_ROOT
    if not base.exists():
        return {"ok": True, "skills": [], "metadata_only": True}
    skills = []
    for child in sorted(base.iterdir(), key=lambda item: item.name.casefold()):
        if child.is_symlink() or not child.is_dir() or child.name.startswith("."):
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", child.name):
            continue
        entry = child / "SKILL.md"
        try:
            metadata = _read_frontmatter_only(entry, child.resolve())
            skills.append({"skill_id": child.name, **metadata})
        except (OSError, UnicodeError, ValueError):
            continue
    return {"ok": True, "skills": skills, "metadata_only": True}


def read_skill(skill_id, skills_root=None):
    """Read the complete SKILL.md only; references and scripts stay unopened."""
    try:
        root = _skill_root(skill_id, skills_root)
        entry = root / "SKILL.md"
        content = _read_text_file(entry, root, MAX_INSTRUCTIONS_BYTES)
        metadata = _frontmatter(content)
    except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
        return {"ok": False, "error": str(exc), "skill_id": skill_id}
    return {
        "ok": True, "skill_id": skill_id, "metadata": metadata,
        "skill_md": content,
        "files": [{"path": "SKILL.md", "kind": "text",
                   "size": len(content.encode("utf-8")), "content": content}],
        "file_count": 1, "text_bytes": len(content.encode("utf-8")),
        "truncated": False, "errors": [], "executed_code": False,
        "disclosure_level": "instructions",
    }


def read_skill_reference(skill_id, relative_path, skills_root=None):
    """Read one explicitly requested reference beneath references/ only."""
    if not isinstance(relative_path, str) or not relative_path.strip():
        return {"ok": False, "error": "A reference path is required"}
    normalized = relative_path.replace("\\", "/")
    rel = PurePosixPath(normalized)
    if (rel.is_absolute() or ":" in normalized or
        any(part in ("", ".", "..") or part.startswith(".") for part in rel.parts) or
        not rel.parts or rel.parts[0].casefold() != "references"):
        return {"ok": False, "error": "Invalid reference path"}
    try:
        root = _skill_root(skill_id, skills_root)
        target = root.joinpath(*rel.parts)
        content = _read_text_file(target, root, MAX_REFERENCE_BYTES)
    except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
        return {"ok": False, "error": str(exc), "skill_id": skill_id}
    return {
        "ok": True, "skill_id": skill_id, "path": rel.as_posix(),
        "content": content, "executed_code": False,
        "disclosure_level": "reference",
    }
