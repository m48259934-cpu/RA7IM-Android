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
OUTPUT_EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__",
    ".pytest_cache", ".runtime_home", ".runtime_tmp",
}
MAX_OUTPUT_FILES = 2000
MAX_OUTPUT_BYTES = 500 * 1024 * 1024
MAX_OUTPUT_READ = 512 * 1024


def _task_output_root(task_id):
    from engine.runtime.skill_workspace import get_workspace

    workspace = get_workspace(task_id)
    raw = workspace / "outputs"
    if raw.is_symlink() or not raw.exists() or not raw.is_dir():
        raise ValueError("مجلد مخرجات المهمة غير موجود أو غير آمن")
    root = raw.resolve(strict=True)
    if root.parent != workspace.resolve(strict=True):
        raise ValueError("مسار مخرجات المهمة غير آمن")
    return root


def _safe_output_path(task_id, relative):
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError("مسار المخرج غير صالح")
    if "\\" in relative or "\x00" in relative:
        raise ValueError("صيغة مسار المخرج غير مسموحة")
    raw = Path(relative)
    if raw.is_absolute() or any(part in ("", ".", "..") for part in raw.parts):
        raise ValueError("المسار المطلق أو الرجوع للخلف غير مسموح")
    if any(
        part.startswith(".")
        or part.casefold() in BLOCKED
        or Path(part).suffix.casefold() in BLOCKED_SUFFIXES
        for part in raw.parts
    ):
        raise ValueError("الوصول إلى الملفات المخفية أو الحساسة ممنوع")

    root = _task_output_root(task_id)
    candidate = root.joinpath(*raw.parts)
    current = root
    for part in raw.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة في المخرجات")
    resolved = candidate.resolve(strict=True)
    if not _inside(resolved, root) or not resolved.is_file():
        raise ValueError("ملف المخرج غير موجود")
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

    root = _task_output_root(task_id)
    results = []
    total_bytes = 0
    for current, dirs, names in __import__("os").walk(root, followlinks=False):
        current_path = Path(current)
        safe_dirs = []
        for name in dirs:
            child = current_path / name
            if name.startswith(".") or name in OUTPUT_EXCLUDED_DIRS or child.is_symlink():
                continue
            safe_dirs.append(name)
        dirs[:] = safe_dirs

        for name in sorted(names):
            item = current_path / name
            if item.is_symlink() or name.startswith(".") or not item.is_file():
                continue
            if name.casefold() in BLOCKED or item.suffix.casefold() in BLOCKED_SUFFIXES:
                continue
            try:
                resolved = item.resolve(strict=True)
                if not _inside(resolved, root):
                    continue
                size = resolved.stat().st_size
                if size <= 0:
                    continue
                total_bytes += size
                if total_bytes > MAX_OUTPUT_BYTES:
                    raise ValueError("إجمالي حجم المخرجات يتجاوز الحد المسموح")
                relative = resolved.relative_to(root).as_posix()
                results.append({
                    "path": relative,
                    "name": resolved.name,
                    "size": size,
                    "sha256": _hash_output(resolved),
                    "content_type": guess_type(resolved.name)[0] or "application/octet-stream",
                    "download_url": (
                        f"/api/tasks/{task_id}/outputs/{quote(relative, safe='/')}"
                    ),
                })
                if len(results) >= limit:
                    return {"ok": True, "task_id": task_id, "outputs": results,
                            "count": len(results), "truncated": True}
            except OSError:
                continue

    return {"ok": True, "task_id": task_id, "outputs": results,
            "count": len(results), "truncated": False}


def read_task_output(task_id, path, offset=0, limit=8000):
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("موضع القراءة غير صالح")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 8000:
        raise ValueError("حجم جزء القراءة خارج النطاق")
    target = _safe_output_path(task_id, path)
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
        "path": target.relative_to(_task_output_root(task_id)).as_posix(),
        "offset": offset,
        "next_offset": next_offset,
        "total_chars": len(content),
        "content": chunk,
        "eof": next_offset >= len(content),
    }


def resolve_task_output(task_id, path):
    return _safe_output_path(task_id, path)



TOOLS = {
    "list_project_files": list_project_files,
    "read_project_file": read_project_file,
    "search_project_files": search_project_files,
    "write_project_file": write_project_file,
    "list_task_outputs": list_task_outputs,
    "read_task_output": read_task_output,
}
