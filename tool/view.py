"""Safe read-only view tool for workspace files, directories and images."""
from __future__ import annotations
import base64
import os
import stat
from pathlib import Path
from .workspace_files import BLOCKED_NAMES, BLOCKED_SUFFIXES, VIRTUAL_ROOTS, _physical_root

MAX_VIEW_BYTES = 5 * 1024 * 1024
MAX_DIRECTORY_ITEMS = 200
MAX_VIEW_LINES = 2000
TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".json", ".xml",
    ".html", ".htm", ".py", ".js", ".ts", ".tsx", ".jsx", ".css", ".scss",
    ".yaml", ".yml", ".log", ".sql", ".toml", ".ini", ".cfg", ".sh",
    ".java", ".kt", ".gradle", ".properties", ".svg",
}
IMAGE_MIMES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp"}
IMAGE_SIGNATURES = {
    "image/png": lambda d: d.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": lambda d: d.startswith(b"\xff\xd8\xff"),
    "image/gif": lambda d: d.startswith((b"GIF87a", b"GIF89a")),
    "image/webp": lambda d: len(d) >= 12 and d[:4] == b"RIFF" and d[8:12] == b"WEBP",
}

def _resolve_view_path(path: str):
    if not isinstance(path, str) or not path.strip() or "\x00" in path or "\\" in path:
        raise ValueError("مسار العرض غير صالح")
    raw = path.strip()
    selected = relative = None
    for virtual in sorted(VIRTUAL_ROOTS, key=len, reverse=True):
        if raw == virtual:
            selected, relative = virtual, ""
            break
        if raw.startswith(virtual + "/"):
            selected, relative = virtual, raw[len(virtual) + 1:]
            break
    if selected is None:
        candidate = Path(raw)
        if candidate.is_absolute():
            raise ValueError("المسار المطلق خارج جذور مساحة الملفات غير مسموح")
        selected, relative = "/home/claude", raw
    parts = Path(relative).parts if relative else ()
    if any(part in ("", ".", "..") or part.startswith(".")
           or part.casefold() in BLOCKED_NAMES
           or Path(part).suffix.casefold() in BLOCKED_SUFFIXES for part in parts):
        raise ValueError("المسار يحتوي على جزء مخفي أو حساس أو غير مسموح")
    root = _physical_root(selected)
    target = root.joinpath(*parts)
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة في مساحة الملفات")
    resolved = target.resolve(strict=True)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("المسار خارج مساحة الملفات") from exc
    info = resolved.stat()
    if stat.S_ISDIR(info.st_mode):
        return resolved, "directory"
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("يسمح بعرض الملفات العادية والمجلدات فقط")
    if info.st_size > MAX_VIEW_BYTES:
        raise ValueError("الملف يتجاوز حد العرض البالغ 5MB")
    return resolved, "file"

def _read_bytes_no_follow(target: Path) -> bytes:
    fd = os.open(str(target), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_VIEW_BYTES:
            raise ValueError("الملف غير صالح أو يتجاوز حد العرض")
        chunks, remaining = [], MAX_VIEW_BYTES + 1
        while remaining:
            chunk = os.read(fd, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > MAX_VIEW_BYTES:
            raise ValueError("الملف يتجاوز حد العرض البالغ 5MB")
        return data
    finally:
        os.close(fd)

def _directory_listing(target: Path, path: str) -> dict:
    entries = []
    try:
        children = sorted(target.iterdir(), key=lambda item: item.name.casefold())
    except OSError as exc:
        raise ValueError("تعذر استعراض المجلد") from exc
    for child in children:
        if child.is_symlink():
            continue
        name = child.name
        if name.startswith(".") or name.casefold() in BLOCKED_NAMES or Path(name).suffix.casefold() in BLOCKED_SUFFIXES:
            continue
        try:
            info = child.stat(follow_symlinks=False)
        except OSError:
            continue
        if stat.S_ISDIR(info.st_mode):
            kind, size = "directory", None
        elif stat.S_ISREG(info.st_mode):
            kind, size = "file", info.st_size
        else:
            continue
        entries.append({"name": name, "type": kind, "size": size})
        if len(entries) > MAX_DIRECTORY_ITEMS:
            break
    truncated = len(entries) > MAX_DIRECTORY_ITEMS
    entries = entries[:MAX_DIRECTORY_ITEMS]
    return {"ok": True, "type": "directory", "path": path, "entries": entries,
            "count": len(entries), "truncated": truncated}

def view(path: str, view_range=None) -> dict:
    """Read UTF-8 text, display a supported image, or list a directory."""
    if view_range is not None and (
        not isinstance(view_range, list) or len(view_range) != 2
        or any(isinstance(v, bool) or not isinstance(v, int) for v in view_range)
        or view_range[0] < 1 or view_range[1] < view_range[0]
        or view_range[1] - view_range[0] + 1 > MAX_VIEW_LINES
    ):
        raise ValueError("view_range يجب أن يكون [بداية، نهاية] صالحًا وبحد أقصى 2000 سطر")
    target, kind = _resolve_view_path(path)
    if kind == "directory":
        if view_range is not None:
            raise ValueError("view_range متاح للملفات النصية فقط")
        return _directory_listing(target, path)
    suffix = target.suffix.casefold()
    data = _read_bytes_no_follow(target)
    if suffix in IMAGE_MIMES:
        mime = IMAGE_MIMES[suffix]
        if not IMAGE_SIGNATURES[mime](data):
            raise ValueError("محتوى الصورة لا يطابق امتداد الملف")
        if view_range is not None:
            raise ValueError("view_range غير متاح للصور")
        return {"ok": True, "type": "image", "path": path, "name": target.name,
                "size": len(data), "mime_type": mime,
                "image_data_url": "data:" + mime + ";base64," + base64.b64encode(data).decode("ascii")}
    if suffix not in TEXT_EXTENSIONS:
        raise ValueError("نوع الملف غير مدعوم للعرض النصي أو المرئي")
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("الملف ليس نص UTF-8 صالحًا") from exc
    lines = content.splitlines()
    total = len(lines)
    start, end = (1, min(total, MAX_VIEW_LINES)) if view_range is None else view_range
    if start > total and total > 0:
        raise ValueError("بداية view_range تتجاوز عدد أسطر الملف")
    selected = lines[start - 1:min(end, total)]
    numbered = "\n".join(f"{index}: {line}" for index, line in enumerate(selected, start))
    return {"ok": True, "type": "text", "path": path, "start_line": start,
            "end_line": min(end, total), "total_lines": total, "content": numbered,
            "truncated": end < total}

TOOLS = {"view": view}
