import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = (ROOT / "storage" / "projects").resolve()

MAX_READ = 512 * 1024
MAX_WRITE = 2 * 1024 * 1024

BLOCKED = {
    ".env", ".env.local", "env.sh",
    "credentials.json", "secrets.json",
    "id_rsa", "id_ed25519",
}

BLOCKED_SUFFIXES = {
    ".pem", ".key", ".p12", ".pfx", ".keystore",
}


def _inside(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def safe_path(relative, write=False):
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError("مسار الملف غير صالح")

    if "\\" in relative or "\x00" in relative:
        raise ValueError("صيغة المسار غير مسموحة")

    raw = Path(relative)

    if raw.is_absolute() or ".." in raw.parts:
        raise ValueError("المسار المطلق أو الرجوع للخلف غير مسموح")

    parts = raw.parts

    if not parts or any(
        part.startswith(".")
        or part.casefold() in BLOCKED
        or Path(part).suffix.casefold() in BLOCKED_SUFFIXES
        for part in parts
    ):
        raise ValueError("الوصول إلى الملفات المخفية أو الحساسة ممنوع")

    candidate = ROOT.joinpath(*parts)

    # رفض الروابط الرمزية في جميع أجزاء المسار.
    current = ROOT
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة")

    resolved = candidate.resolve(strict=False)

    if not _inside(resolved, PROJECTS):
        raise ValueError("الوصول مسموح داخل مساحة المشاريع فقط")

    if write and not _inside(resolved, PROJECTS):
        raise ValueError("الكتابة مسموحة داخل مساحة المشاريع فقط")

    return resolved


def _safe_file(item):
    if item.is_symlink() or not item.is_file():
        return False

    try:
        relative = item.relative_to(ROOT)
    except ValueError:
        return False

    if any(
        part.startswith(".")
        or part.casefold() in BLOCKED
        or Path(part).suffix.casefold() in BLOCKED_SUFFIXES
        for part in relative.parts
    ):
        return False

    return True


def list_project_files(directory="storage/projects", limit=200):
    path = safe_path(directory)

    if not path.is_dir():
        raise ValueError("المجلد غير موجود")

    limit = max(1, min(int(limit), 500))
    results = []

    for item in sorted(path.rglob("*")):
        if not _safe_file(item):
            continue

        results.append({
            "path": str(item.relative_to(ROOT)),
            "size": item.stat().st_size,
        })

        if len(results) >= limit:
            break

    return {"files": results, "count": len(results)}


def read_project_file(path):
    target = safe_path(path)

    if not _safe_file(target):
        raise ValueError("الملف غير موجود أو غير مسموح")

    size = target.stat().st_size

    if size > MAX_READ:
        raise ValueError("الملف أكبر من حد القراءة المسموح")

    return {
        "path": str(target.relative_to(ROOT)),
        "content": target.read_text(encoding="utf-8"),
        "size": size,
    }


def search_project_files(query, directory="storage/projects", limit=50):
    if not isinstance(query, str) or not query.strip():
        raise ValueError("عبارة البحث فارغة")

    root = safe_path(directory)

    if not root.is_dir():
        raise ValueError("مجلد البحث غير موجود")

    limit = max(1, min(int(limit), 100))
    results = []

    for item in root.rglob("*"):
        if not _safe_file(item):
            continue

        try:
            if item.stat().st_size > MAX_READ:
                continue

            for number, line in enumerate(
                item.read_text(encoding="utf-8").splitlines(), 1
            ):
                if query.casefold() in line.casefold():
                    results.append({
                        "path": str(item.relative_to(ROOT)),
                        "line": number,
                        "text": line[:500],
                    })

                    if len(results) >= limit:
                        return {"matches": results, "count": len(results)}

        except (UnicodeError, OSError):
            continue

    return {"matches": results, "count": len(results)}


def write_project_file(path, content):
    target = safe_path(path, write=True)

    if not isinstance(content, str):
        raise ValueError("محتوى الملف يجب أن يكون نصًا")

    if len(content.encode("utf-8")) > MAX_WRITE:
        raise ValueError("حجم الملف يتجاوز الحد المسموح")

    target.parent.mkdir(parents=True, exist_ok=True)

    # إعادة التحقق بعد إنشاء المجلدات.
    target = safe_path(path, write=True)

    if target.exists():
        raise ValueError("الملف موجود مسبقًا ولا يمكن استبداله")

    with target.open("x", encoding="utf-8") as output:
        output.write(content)

    return {
        "ok": True,
        "path": str(target.relative_to(ROOT)),
        "size": target.stat().st_size,
    }




OUTPUT_TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".csv", ".json", ".xml",
    ".html", ".htm", ".py", ".js", ".ts", ".tsx", ".jsx", ".css",
    ".yaml", ".yml", ".log", ".sql", ".toml", ".ini",
}
MAX_OUTPUT_FILES = 200
MAX_OUTPUT_BYTES = 500 * 1024 * 1024
MAX_OUTPUT_READ = 512 * 1024
OUTPUT_DOWNLOAD_BASE = "http://127.0.0.1:8765"


def _verified_artifact_paths(task_id):
    from engine.runtime.execution_controller import controller

    task = controller.get_task(task_id)
    verification = task.get("verification_result")
    if task.get("state") != "completed" or not isinstance(verification, dict) or verification.get("ok") is not True:
        raise ValueError("لا يمكن عرض المخرجات قبل اكتمال التحقق النهائي بنجاح")
    artifacts = verification.get("artifacts")
    if not isinstance(artifacts, list):
        return []
    return [item for item in artifacts if isinstance(item, str)]


def _safe_task_artifact_path(task_id, relative, artifacts=None):
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError("مسار المخرج غير صالح")
    if "\\" in relative or "\x00" in relative:
        raise ValueError("صيغة مسار المخرج غير مسموحة")
    raw = Path(relative)
    if raw.is_absolute() or not raw.parts or any(part in ("", ".", "..") for part in raw.parts):
        raise ValueError("المسار المطلق أو الرجوع للخلف غير مسموح")
    if (
        raw.parts[0] == "inputs"
        or any(
            part.startswith(".")
            or part.casefold() in BLOCKED
            or Path(part).suffix.casefold() in BLOCKED_SUFFIXES
            for part in raw.parts
        )
    ):
        raise ValueError("الوصول إلى الملفات المخفية أو الحساسة ممنوع")

    allowed = artifacts if artifacts is not None else _verified_artifact_paths(task_id)
    if relative not in allowed:
        raise ValueError("الملف ليس ضمن المخرجات التي اجتازت التحقق")

    from engine.runtime.skill_workspace import get_workspace

    workspace = get_workspace(task_id).resolve(strict=True)
    candidate = workspace.joinpath(*raw.parts)
    current = workspace
    for part in raw.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة في المخرجات")
    resolved = candidate.resolve(strict=True)
    if not _inside(resolved, workspace) or not resolved.is_file():
        raise ValueError("ملف المخرج غير موجود داخل مساحة المهمة")
    size = resolved.stat().st_size
    if size <= 0 or size > MAX_OUTPUT_BYTES:
        raise ValueError("حجم ملف المخرج غير صالح")
    return resolved


def _hash_output(path):
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def list_task_outputs(task_id, limit=200):
    from mimetypes import guess_type
    from urllib.parse import quote

    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("حد عدد المخرجات غير صالح")
    if not 1 <= limit <= MAX_OUTPUT_FILES:
        raise ValueError("حد عدد المخرجات خارج النطاق")

    artifacts = _verified_artifact_paths(task_id)
    results = []
    seen = set()
    total_bytes = 0
    for relative in artifacts:
        if relative in seen:
            continue
        seen.add(relative)
        try:
            target = _safe_task_artifact_path(task_id, relative, artifacts)
        except (ValueError, OSError):
            continue
        size = target.stat().st_size
        total_bytes += size
        if total_bytes > MAX_OUTPUT_BYTES:
            raise ValueError("إجمالي حجم المخرجات يتجاوز الحد المسموح")
        results.append({
            "path": relative,
            "name": target.name,
            "size": size,
            "sha256": _hash_output(target),
            "content_type": guess_type(target.name)[0] or "application/octet-stream",
            "download_url": (
                f"{OUTPUT_DOWNLOAD_BASE}/api/tasks/{task_id}/outputs/{quote(relative, safe='/')}"
            ),
        })
        if len(results) >= limit:
            return {"ok": True, "task_id": task_id, "outputs": results,
                    "count": len(results), "truncated": len(artifacts) > len(results)}

    return {"ok": True, "task_id": task_id, "outputs": results,
            "count": len(results), "truncated": False}


def read_task_output(task_id, path, offset=0, limit=8000):
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("موضع القراءة غير صالح")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 8000:
        raise ValueError("حجم جزء القراءة خارج النطاق")
    target = _safe_task_artifact_path(task_id, path)
    if target.suffix.casefold() not in OUTPUT_TEXT_EXTENSIONS:
        raise ValueError("قراءة المحتوى النصي غير متاحة لهذا النوع من الملفات")
    if target.stat().st_size > MAX_OUTPUT_READ:
        raise ValueError("الملف النصي أكبر من حد القراءة")
    content = target.read_text(encoding="utf-8")
    if offset > len(content):
        raise ValueError("موضع القراءة يتجاوز نهاية الملف")
    chunk = content[offset:offset + limit]
    next_offset = offset + len(chunk)
    return {
        "ok": True,
        "task_id": task_id,
        "path": path,
        "offset": offset,
        "next_offset": next_offset,
        "total_chars": len(content),
        "content": chunk,
        "eof": next_offset >= len(content),
    }



def present_files(task_id, paths):
    """Return verified task artifacts as user-facing download cards."""
    if not isinstance(paths, list) or not paths or len(paths) > MAX_OUTPUT_FILES:
        raise ValueError("يجب تحديد ملف واحد على الأقل وبحد أقصى 200 ملف")
    if any(not isinstance(item, str) or not item.strip() for item in paths):
        raise ValueError("قائمة مسارات الملفات غير صالحة")
    if len(set(paths)) != len(paths):
        raise ValueError("قائمة الملفات تحتوي على مسارات مكررة")
    available = list_task_outputs(task_id, limit=MAX_OUTPUT_FILES)
    by_path = {item["path"]: item for item in available["outputs"]}
    missing = [item for item in paths if item not in by_path]
    if missing:
        raise ValueError("لا يمكن تقديم ملفات غير موجودة ضمن مخرجات المهمة المتحققة: " + ", ".join(missing[:5]))
    files = [dict(by_path[item]) for item in paths]
    return {"ok": True, "task_id": task_id, "files": files, "count": len(files),
            "presentation": "download_cards", "verified_artifacts_only": True}

def resolve_task_output(task_id, path):
    return _safe_task_artifact_path(task_id, path)


TOOLS = {
    "list_project_files": list_project_files,
    "read_project_file": read_project_file,
    "search_project_files": search_project_files,
    "write_project_file": write_project_file,
    "list_task_outputs": list_task_outputs,
    "present_files": present_files,
    "read_task_output": read_task_output,
}
