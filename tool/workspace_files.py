"""Safe user-workspace file creation and exact replacement tools.

Virtual layout follows the Claude-style container contract:
- /mnt/user-data/uploads: read-only user inputs
- /home/claude: writable temporary workspace
- /mnt/user-data/outputs: writable final deliverables

On Android/Termux, these virtual roots map to app-private storage unless
explicit RA7IM_*_DIR environment overrides are provided.
"""
from __future__ import annotations

import os
import stat
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_FILE_BYTES = 5 * 1024 * 1024
BLOCKED_NAMES = {
    ".env", ".env.local", "env.sh", "credentials.json", "secrets.json",
    "id_rsa", "id_ed25519",
}
BLOCKED_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}
_WRITE_LOCK = threading.RLock()

VIRTUAL_ROOTS = {
    "/mnt/user-data/uploads": "RA7IM_UPLOADS_DIR",
    "/home/claude": "RA7IM_WORKSPACE_DIR",
    "/mnt/user-data/outputs": "RA7IM_OUTPUTS_DIR",
}


def _physical_root(virtual: str) -> Path:
    env_name = VIRTUAL_ROOTS[virtual]
    configured = os.environ.get(env_name)
    if configured:
        root = Path(configured).expanduser()
    else:
        local_names = {
            "/mnt/user-data/uploads": "uploads",
            "/home/claude": "workspace",
            "/mnt/user-data/outputs": "outputs",
        }
        root = ROOT / "storage" / "user_data" / local_names[virtual]
    root = root.absolute()
    # Check every existing component, not only the leaf: a symlinked parent
    # would otherwise redirect the configured workspace outside its boundary.
    current = Path(root.anchor)
    for part in root.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise ValueError("جذر مساحة الملفات يحتوي على رابط رمزي")
    root.mkdir(parents=True, exist_ok=True)
    current = Path(root.anchor)
    for part in root.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise ValueError("جذر مساحة الملفات تغير إلى رابط رمزي")
    resolved = root.resolve(strict=True)
    if not resolved.is_dir():
        raise ValueError("جذر مساحة الملفات ليس مجلدًا")
    return resolved


def _parse_path(path: str, *, write: bool):
    if not isinstance(path, str) or not path.strip() or "\x00" in path or "\\" in path:
        raise ValueError("مسار الملف غير صالح")
    raw = path.strip()
    selected = None
    relative = None
    for virtual in sorted(VIRTUAL_ROOTS, key=len, reverse=True):
        if raw == virtual:
            relative = ""
            selected = virtual
            break
        if raw.startswith(virtual + "/"):
            relative = raw[len(virtual) + 1:]
            selected = virtual
            break
    if selected is None:
        p = Path(raw)
        if p.is_absolute():
            raise ValueError("المسار المطلق خارج جذور مساحة الملفات غير مسموح")
        selected = "/home/claude"
        relative = raw

    if selected == "/mnt/user-data/uploads" and write:
        raise ValueError("مجلد uploads للقراءة فقط")
    parts = Path(relative).parts if relative else ()
    if not parts or any(
        part in ("", ".", "..") or part.startswith(".")
        or part.casefold() in BLOCKED_NAMES
        or Path(part).suffix.casefold() in BLOCKED_SUFFIXES
        for part in parts
    ):
        raise ValueError("المسار يحتوي على جزء مخفي أو حساس أو غير مسموح")

    base = _physical_root(selected)
    current = base
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة في مساحة الملفات")
    target = base.joinpath(*parts)
    resolved = target.resolve(strict=False)
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise ValueError("المسار خارج مساحة الملفات") from exc
    if target.exists() and not target.is_file():
        raise ValueError("المسار الموجود ليس ملفًا")
    return selected, base, target, resolved


def _ensure_parent(base: Path, target: Path) -> None:
    relative = target.parent.relative_to(base)
    current = base
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة في مسار الملف")
        if current.exists() and not current.is_dir():
            raise ValueError("أحد مكونات المسار ليس مجلدًا")
        current.mkdir(exist_ok=True)
    if target.parent.resolve(strict=True) != target.parent:
        raise ValueError("تغير مسار مجلد الملف أثناء التحقق")


def _read_regular_file(target: Path) -> tuple[str, bytes]:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(target), flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("المسار ليس ملفًا عاديًا")
        if info.st_size > MAX_FILE_BYTES:
            raise ValueError("الملف يتجاوز حد 5MB")
        chunks = []
        remaining = MAX_FILE_BYTES + 1
        while remaining:
            chunk = os.read(fd, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > MAX_FILE_BYTES:
            raise ValueError("الملف يتجاوز حد 5MB")
        try:
            return data.decode("utf-8"), data
        except UnicodeDecodeError as exc:
            raise ValueError("str_replace يدعم الملفات النصية UTF-8 فقط") from exc
    finally:
        os.close(fd)


def create_file(path: str, content: str) -> dict:
    """Create a new UTF-8 file; never overwrite an existing path."""
    if not isinstance(content, str):
        raise ValueError("محتوى الملف يجب أن يكون نصًا")
    data = content.encode("utf-8")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("حجم الملف يتجاوز حد 5MB")
    selected, base, target, _ = _parse_path(path, write=True)
    with _WRITE_LOCK:
        _ensure_parent(base, target)
        # Revalidate immediately before the exclusive create.
        _, checked_base, checked_target, _ = _parse_path(path, write=True)
        if checked_base != base or checked_target != target:
            raise ValueError("تغير مسار الملف أثناء التحقق")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(str(target), flags, 0o600)
        except FileExistsError as exc:
            raise FileExistsError("الملف موجود مسبقًا؛ create_file لا يستبدل الملفات") from exc
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            try:
                target.unlink()
            except OSError:
                pass
            raise
    return {
        "ok": True,
        "operation": "created",
        "path": path,
        "workspace": selected,
        "size": len(data),
    }


def str_replace(path: str, old_str: str, new_str: str) -> dict:
    """Replace one and only one exact text occurrence in a UTF-8 file."""
    if not isinstance(old_str, str) or not old_str:
        raise ValueError("old_str يجب ألا يكون فارغًا")
    if not isinstance(new_str, str):
        raise ValueError("new_str يجب أن يكون نصًا")
    if len(old_str.encode("utf-8")) > MAX_FILE_BYTES or len(new_str.encode("utf-8")) > MAX_FILE_BYTES:
        raise ValueError("نص الاستبدال يتجاوز حد 5MB")
    _, base, target, _ = _parse_path(path, write=True)
    with _WRITE_LOCK:
        if not target.is_file() or target.is_symlink():
            raise FileNotFoundError("ملف التعديل غير موجود أو غير مسموح")
        original, original_bytes = _read_regular_file(target)
        occurrences = original.count(old_str)
        if occurrences == 0:
            raise ValueError("النص القديم غير موجود؛ لم يُعدّل الملف")
        if occurrences != 1:
            raise ValueError(f"النص القديم غير فريد؛ عدد التطابقات: {occurrences}")
        updated = original.replace(old_str, new_str, 1)
        data = updated.encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise ValueError("حجم الملف بعد التعديل يتجاوز حد 5MB")
        # Refuse a stale write if another process changed the file after reading.
        if target.is_symlink() or _read_regular_file(target)[1] != original_bytes:
            raise RuntimeError("تغير الملف أثناء التعديل؛ أُوقف الاستبدال")
        fd, temporary = tempfile.mkstemp(prefix=".ra7im-edit-", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if target.is_symlink() or _read_regular_file(target)[1] != original_bytes:
                raise RuntimeError("تغير الملف قبل تثبيت التعديل؛ أُوقف الاستبدال")
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return {
        "ok": True,
        "operation": "replaced",
        "path": path,
        "replacements": 1,
        "size": len(data),
    }


TOOLS = {
    "create_file": create_file,
    "str_replace": str_replace,
}
