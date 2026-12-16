import hashlib
import json
import os
import tempfile
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {"assistant", "engine", "tool", "tests"}
EXTENSIONS = {".py", ".md", ".json", ".toml", ".txt"}
MAX_FILE = 512 * 1024


def _resolve(path, must_exist=True):
    if not isinstance(path, str) or not path or "\\" in path:
        raise ValueError("مسار غير صالح")
    p = Path(path)
    if p.is_absolute() or any(x in ("", ".", "..") or x.startswith(".") for x in p.parts):
        raise ValueError("المسار غير مسموح")
    if not p.parts or p.parts[0] not in ALLOWED:
        raise ValueError("المجلد خارج نطاق التطوير المسموح")
    if p.suffix.lower() not in EXTENSIONS:
        raise ValueError("امتداد الملف غير مسموح")
    if any(x.lower() in {"secrets", "credentials", ".env", "env.sh", "id_rsa", "id_ed25519"} for x in p.parts):
        raise ValueError("ملف حساس")
    target = ROOT / p
    current = ROOT
    for part in p.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("المسارات الرمزية غير مسموحة")
    if must_exist and not target.is_file():
        raise FileNotFoundError("الملف غير موجود")
    if target.exists() and not target.is_file():
        raise ValueError("المسار ليس ملفًا")
    return target


def _read(path):
    target = _resolve(path)
    data = target.read_bytes()
    if len(data) > MAX_FILE:
        raise ValueError("الملف أكبر من الحد المسموح")
    return data.decode("utf-8")


def list_engine_files(directory=None, limit=100):
    base = directory or ""
    if base and base not in ALLOWED:
        raise ValueError("المجلد غير مسموح")
    limit = max(1, min(int(limit or 100), 200))
    results = []
    roots = [ROOT / base] if base else [ROOT / x for x in sorted(ALLOWED)]
    for folder in roots:
        if not folder.is_dir() or folder.is_symlink():
            continue
        for item in folder.rglob("*"):
            if len(results) >= limit:
                return {"files": results, "count": len(results)}
            if not item.is_file() or item.is_symlink() or item.suffix.lower() not in EXTENSIONS:
                continue
            rel = item.relative_to(ROOT).as_posix()
            try:
                _resolve(rel)
                if item.stat().st_size <= MAX_FILE:
                    results.append(rel)
            except (ValueError, OSError):
                continue
    return {"files": results, "count": len(results)}


def read_engine_file(path):
    return {"path": path, "content": _read(path)}


def search_engine_files(query, directory=None, limit=30):
    if not isinstance(query, str) or not query.strip():
        raise ValueError("عبارة البحث مطلوبة")
    files = list_engine_files(directory, 200)["files"]
    matches = []
    for name in files:
        try:
            for number, line in enumerate(_read(name).splitlines(), 1):
                if query.casefold() in line.casefold():
                    matches.append({"path": name, "line": number, "text": line[:500]})
                    if len(matches) >= max(1, min(int(limit or 30), 100)):
                        return {"matches": matches}
        except (OSError, UnicodeError, ValueError):
            continue
    return {"matches": matches}


def propose_engine_file_change(path, content, reason):
    if not isinstance(content, str) or len(content.encode("utf-8")) > MAX_FILE:
        raise ValueError("المحتوى يتجاوز 512KB أو غير صالح")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("سبب التعديل مطلوب")
    target = _resolve(path, must_exist=False)
    if not target.parent.is_dir():
        raise ValueError("يجب أن يكون مجلد الملف موجودًا")
    original = target.read_bytes() if target.exists() else None
    if original is not None and len(original) > MAX_FILE:
        raise ValueError("الملف الأصلي أكبر من الحد المسموح")
    if target.suffix == ".py":
        compile(content, path, "exec")
    draft_id = uuid.uuid4().hex
    folder = ROOT / "storage" / "development_drafts"
    folder.mkdir(parents=True, exist_ok=True)
    draft = {
        "id": draft_id,
        "path": path,
        "content": content,
        "reason": reason[:2000],
        "original_sha256": hashlib.sha256(original).hexdigest() if original is not None else None,
        "status": "proposed"
    }
    (folder / (draft_id + ".json")).write_text(
        json.dumps(draft, ensure_ascii=False), encoding="utf-8"
    )
    return {
        "ok": True,
        "draft_id": draft_id,
        "path": path,
        "status": "awaiting_explicit_approval",
        "approval_endpoint": "/api/development/" + draft_id + "/approve"
    }


_DRAFT_APPLY_LOCK = threading.Lock()


def _apply_engine_change_locked(draft_id):
    if not isinstance(draft_id, str) or len(draft_id) != 32:
        raise ValueError("معرّف التعديل غير صالح")
    try:
        uuid.UUID(hex=draft_id)
    except ValueError:
        raise ValueError("معرّف التعديل غير صالح")
    folder = ROOT / "storage" / "development_drafts"
    draft_path = folder / (draft_id + ".json")
    draft = json.loads(draft_path.read_text(encoding="utf-8"))
    if draft.get("status") != "proposed":
        raise ValueError("هذا الاقتراح عولج سابقًا")
    target = (_resolve_project_root_path(draft["path"]) if draft.get("scope") == "project" else _resolve(draft["path"], must_exist=False))
    current = target.read_bytes() if target.exists() else None
    current_hash = hashlib.sha256(current).hexdigest() if current is not None else None
    if current_hash != draft.get("original_sha256"):
        raise RuntimeError("تغير الملف منذ إنشاء الاقتراح؛ أُوقف التطبيق")
    content = draft["content"]
    if target.suffix == ".py":
        compile(content, draft["path"], "exec")
    if current is not None:
        backup = ROOT / "storage" / "development_backups" / draft_id / draft["path"]
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(current)
    fd, temporary = tempfile.mkstemp(prefix=".ra7im-", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    draft["status"] = "applied"
    draft.pop("content", None)
    draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "status": "applied", "path": draft["path"]}


def read_engine_change_draft(draft_id):
    if not isinstance(draft_id, str) or len(draft_id) != 32:
        raise ValueError("معرّف التعديل غير صالح")
    try:
        uuid.UUID(hex=draft_id)
    except ValueError:
        raise ValueError("معرّف التعديل غير صالح")
    folder = ROOT / "storage" / "development_drafts"
    draft_path = folder / (draft_id + ".json")
    if folder.is_symlink() or draft_path.is_symlink():
        raise ValueError("مسار مسودة التعديل غير آمن")
    draft = json.loads(draft_path.read_text(encoding="utf-8"))
    if draft.get("id") != draft_id:
        raise ValueError("بيانات مسودة التعديل غير متطابقة")
    content = draft.get("content")
    if content is not None and (not isinstance(content, str) or len(content.encode("utf-8")) > MAX_FILE):
        raise ValueError("محتوى مسودة التعديل غير صالح")
    return {
        "ok": True,
        "draft_id": draft_id,
        "path": draft.get("path"),
        "reason": draft.get("reason", ""),
        "status": draft.get("status"),
        "content": content,
        "content_available": isinstance(content, str),
    }


def apply_engine_change(draft_id):
    # The HTTP server is threaded; serialize approvals so two rapid taps cannot
    # apply the same one-time draft concurrently.
    with _DRAFT_APPLY_LOCK:
        return _apply_engine_change_locked(draft_id)


PROJECT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm",
    ".py", ".js", ".ts", ".tsx", ".jsx", ".css", ".yaml", ".yml",
    ".log", ".sql", ".toml", ".ini",
}


def _resolve_project(path, must_exist=True):
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        raise ValueError("مسار ملف المشروع غير صالح")
    raw = Path(path)
    if raw.is_absolute() or any(part in ("", ".", "..") or part.startswith(".") for part in raw.parts):
        raise ValueError("المسار المطلق أو الرجوع للخلف أو الملفات المخفية غير مسموح")
    if raw.parts[:2] == ("storage", "projects"):
        raw = Path(*raw.parts[2:])
    if not raw.parts or raw.suffix.lower() not in PROJECT_EXTENSIONS:
        raise ValueError("الملف خارج صيغ المشاريع النصية المدعومة")
    if any(part.casefold() in {"credentials.json", "secrets.json", "env.sh", "id_rsa", "id_ed25519"}
           or Path(part).suffix.lower() in {".pem", ".key", ".p12", ".pfx", ".keystore"}
           for part in raw.parts):
        raise ValueError("الوصول إلى ملف حساس ممنوع")
    storage_root = ROOT / "storage"
    project_root = storage_root / "projects"
    if storage_root.is_symlink() or project_root.is_symlink():
        raise ValueError("مسار مساحة المشاريع يحتوي على رابط رمزي غير مسموح")
    base = project_root.resolve(strict=True)
    try:
        base.relative_to(ROOT.resolve(strict=True))
    except ValueError as exc:
        raise ValueError("مساحة المشاريع خارج مجلد RA7IM") from exc
    candidate = base.joinpath(*raw.parts)
    current = base
    for part in raw.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة")
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise ValueError("المسار خارج مساحة المشاريع") from exc
    if must_exist and not resolved.is_file():
        raise FileNotFoundError("ملف المشروع غير موجود")
    if resolved.exists() and not resolved.is_file():
        raise ValueError("المسار ليس ملفًا")
    return resolved


def propose_project_file_change(path, content, reason):
    if not isinstance(content, str) or len(content.encode("utf-8")) > MAX_FILE:
        raise ValueError("المحتوى يتجاوز 512KB أو غير صالح")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("سبب التعديل مطلوب")
    target = _resolve_project(path, must_exist=True)
    original = target.read_bytes()
    if len(original) > MAX_FILE:
        raise ValueError("الملف الأصلي أكبر من الحد المسموح")
    if target.suffix.lower() == ".py":
        compile(content, str(path), "exec")
    draft_id = uuid.uuid4().hex
    folder = ROOT / "storage" / "development_drafts"
    folder.mkdir(parents=True, exist_ok=True)
    draft = {
        "id": draft_id,
        "scope": "project",
        "path": target.relative_to(ROOT).as_posix(),
        "content": content,
        "reason": reason[:2000],
        "original_sha256": hashlib.sha256(original).hexdigest(),
        "status": "proposed"
    }
    with (folder / (draft_id + ".json")).open("x", encoding="utf-8") as stream:
        json.dump(draft, stream, ensure_ascii=False)
    return {
        "ok": True, "draft_id": draft_id, "path": draft["path"],
        "reason": draft["reason"], "status": "awaiting_explicit_approval",
        "approval_endpoint": "/api/development/" + draft_id + "/approve"
    }


def _resolve_project_root_path(path):
    prefix = "storage/projects/"
    if not isinstance(path, str) or not path.startswith(prefix):
        raise ValueError("مسودة المشروع خارج مساحة المشاريع")
    return _resolve_project(path[len(prefix):], must_exist=True)
