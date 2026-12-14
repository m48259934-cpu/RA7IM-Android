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


TOOLS = {
    "list_project_files": list_project_files,
    "read_project_file": read_project_file,
    "search_project_files": search_project_files,
    "write_project_file": write_project_file,
}
