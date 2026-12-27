"""Persistent, approval-gated library for user-uploaded skills."""
import json
import re
import shutil
import uuid
from pathlib import Path

from engine.runtime.skill_reader import list_skill_metadata, read_skill

SCRIPT_SUFFIXES = {
    ".py", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs",
    ".rb", ".pl", ".php", ".ps1", ".bat", ".cmd",
}
SKILL_ID_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def _registry_path(root):
    return root / ".registry.json"


def _load_registry(root):
    path = _registry_path(root)
    if not path.exists():
        return {}
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 256 * 1024:
        raise ValueError("سجل المهارات غير آمن")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("سجل المهارات غير صالح")
    return data


def _save_registry(root, registry):
    path = _registry_path(root)
    temporary = root / ".registry.json.tmp"
    temporary.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    temporary.replace(path)


def _contains_scripts(skill_dir):
    for item in skill_dir.rglob("*"):
        if item.is_symlink():
            raise ValueError("المهارة تحتوي على رابط رمزي غير مسموح")
        if item.is_file():
            relative = item.relative_to(skill_dir)
            if (relative.parts and relative.parts[0].casefold() == "scripts") or item.suffix.casefold() in SCRIPT_SUFFIXES:
                return True
    return False


def list_installed_skills(skills_root):
    root = Path(skills_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    registry = _load_registry(root)
    metadata = list_skill_metadata(root)
    skills = []
    for item in metadata.get("skills", []):
        skill_id = item["skill_id"]
        entry = registry.get(skill_id, {})
        skills.append({
            **item,
            "source": entry.get("source", "مجلد المهارات"),
            "enabled": bool(entry.get("enabled", False)),
            "contains_scripts": bool(entry.get("contains_scripts", False)),
        })
    return {"ok": True, "skills": skills}


def approve_pending_skill(scan_id, pending_root, skills_root):
    if not isinstance(scan_id, str) or not re.fullmatch(r"[a-f0-9]{32}", scan_id):
        raise ValueError("معرّف فحص المهارة غير صالح")
    pending_base = Path(pending_root).resolve()
    library = Path(skills_root).resolve()
    pending_base.mkdir(parents=True, exist_ok=True)
    library.mkdir(parents=True, exist_ok=True)
    scan_dir = pending_base / scan_id
    if scan_dir.is_symlink() or not scan_dir.is_dir():
        raise FileNotFoundError("ملف فحص المهارة غير موجود")
    candidates = [p for p in scan_dir.iterdir() if p.is_dir() and not p.is_symlink()]
    if len(candidates) != 1:
        raise ValueError("بنية المهارة المؤقتة غير صالحة")
    source = candidates[0]
    skill_id = source.name
    if not SKILL_ID_RE.fullmatch(skill_id) or not (source / "SKILL.md").is_file():
        raise ValueError("بيانات المهارة المؤقتة غير صالحة")
    destination = library / skill_id
    if destination.exists() or destination.is_symlink():
        raise ValueError("توجد مهارة مثبتة بهذا الاسم")
    contains_scripts = _contains_scripts(source)
    shutil.move(str(source), str(destination))
    shutil.rmtree(scan_dir, ignore_errors=True)
    registry = _load_registry(library)
    registry[skill_id] = {
        "source": "رفع ZIP",
        "enabled": not contains_scripts,
        "contains_scripts": contains_scripts,
    }
    _save_registry(library, registry)
    return {
        "id": skill_id, "name": skill_id,
        "enabled": not contains_scripts,
        "contains_scripts": contains_scripts,
        "source": "رفع ZIP",
    }



def stage_enabled_skill(skill_id, pending_root, skills_root):
    """Create a request-scoped, read-only source copy for an enabled skill."""
    if not isinstance(skill_id, str) or not SKILL_ID_RE.fullmatch(skill_id):
        raise ValueError("معرّف المهارة غير صالح")
    pending_raw = Path(pending_root)
    library_raw = Path(skills_root)
    if pending_raw.is_symlink() or library_raw.is_symlink():
        raise ValueError("مجلد المهارات غير آمن")
    pending = pending_raw.resolve()
    library = library_raw.resolve(strict=True)
    available = list_installed_skills(library).get("skills", [])
    metadata = next(
        (item for item in available
         if item.get("skill_id") == skill_id and item.get("enabled") is True),
        None,
    )
    if metadata is None:
        raise PermissionError("المهارة غير مثبتة أو غير مفعّلة")
    source_raw = library / skill_id
    if source_raw.is_symlink():
        raise ValueError("مجلد المهارة المثبتة غير آمن")
    source = source_raw.resolve(strict=True)
    try:
        source.relative_to(library)
    except ValueError as exc:
        raise ValueError("مصدر المهارة خارج المكتبة") from exc
    # Revalidate the complete installed tree at the trust boundary. A skill
    # may have changed since installation/activation; never dereference a
    # newly introduced symlink while staging it for a request.
    _contains_scripts(source)

    pending.mkdir(parents=True, exist_ok=True)
    attachment_id = uuid.uuid4().hex
    pending_dir = pending / attachment_id
    pending_dir.mkdir(mode=0o700)
    skill_root = pending_dir / skill_id
    try:
        shutil.copytree(source, skill_root, symlinks=True)
        # Preserve links during the copy, then reject them before any reader
        # or task pipeline can consume the staged tree.
        _contains_scripts(skill_root)
        reader_data = read_skill(skill_id, pending_dir)
        if not reader_data.get("ok"):
            raise ValueError("تعذرت قراءة المهارة المثبتة")
        return {
            "id": attachment_id,
            "name": metadata.get("name", skill_id),
            "skill_id": skill_id,
            "skill_root": str(skill_root.resolve(strict=True)),
            "data": reader_data,
            "source": "installed",
        }
    except Exception:
        shutil.rmtree(pending_dir, ignore_errors=True)
        raise


def set_skill_enabled(skill_id, enabled, confirm_scripts, skills_root):
    if not isinstance(skill_id, str) or not SKILL_ID_RE.fullmatch(skill_id):
        raise ValueError("معرّف المهارة غير صالح")
    if not isinstance(enabled, bool) or not isinstance(confirm_scripts, bool):
        raise ValueError("قيمة التفعيل غير صالحة")
    root = Path(skills_root).resolve()
    folder = root / skill_id
    if folder.is_symlink() or not folder.is_dir() or not (folder / "SKILL.md").is_file():
        raise FileNotFoundError("المهارة غير مثبتة")
    contains_scripts = _contains_scripts(folder)
    if enabled and contains_scripts and not confirm_scripts:
        raise PermissionError("تتضمن المهارة سكربتات تنفيذية؛ يلزم تأكيد التحذير قبل التفعيل")
    registry = _load_registry(root)
    entry = registry.get(skill_id, {"source": "مجلد المهارات"})
    entry.update({"enabled": enabled, "contains_scripts": contains_scripts})
    registry[skill_id] = entry
    _save_registry(root, registry)
    return {"ok": True, "skill_id": skill_id, "enabled": enabled,
            "contains_scripts": contains_scripts}
