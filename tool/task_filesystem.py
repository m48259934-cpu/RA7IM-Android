"""Safe text-file tools scoped to an individual skill task workspace."""

from pathlib import Path, PurePosixPath
import hashlib
import hmac
import os
import re
import tempfile

from engine.runtime.skill_workspace import get_workspace

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_READ_CHARS = 8000
MAX_FILES = 500
ALLOWED_ROOTS = {"work", "outputs"}
BLOCKED_NAMES = {
    ".env", ".env.local", "credentials.json", "secrets.json",
    "id_rsa", "id_ed25519",
}
BLOCKED_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}
TEXT_SUFFIXES = {
    ".txt", ".md", ".markdown", ".rst", ".csv", ".json", ".xml",
    ".html", ".htm", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx",
    ".jsx", ".css", ".yaml", ".yml", ".log", ".sql", ".toml", ".ini",
}


def _target(task_id, relative, create_parent=False):
    if not isinstance(relative, str) or not relative.strip() or len(relative) > 1000:
        raise ValueError("مسار ملف المهمة غير صالح")
    if "\\" in relative or "\x00" in relative:
        raise ValueError("صيغة المسار غير مسموحة")
    raw = PurePosixPath(relative)
    if raw.is_absolute() or len(raw.parts) < 2 or raw.parts[0] not in ALLOWED_ROOTS:
        raise ValueError("يسمح بالوصول داخل work/ أو outputs/ فقط")
    if any(
        part in ("", ".", "..") or part.startswith(".")
        or part.casefold() in BLOCKED_NAMES
        or Path(part).suffix.casefold() in BLOCKED_SUFFIXES
        for part in raw.parts
    ):
        raise ValueError("المسار يحتوي على جزء مخفي أو حساس أو غير مسموح")

    workspace = get_workspace(task_id).resolve(strict=True)
    root = workspace / raw.parts[0]
    if root.is_symlink():
        raise ValueError("مجلد المهمة لا يجوز أن يكون رابطًا رمزيًا")
    if create_parent:
        root.mkdir(parents=True, exist_ok=True)
    if not root.exists() or not root.is_dir():
        raise ValueError("مجلد work/ أو outputs/ غير موجود")

    current = root
    for part in raw.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة")
    if create_parent:
        current.parent.mkdir(parents=True, exist_ok=True)
        # Re-check every path component after creating parent directories.
        current = workspace.joinpath(*raw.parts)
        probe = workspace
        for part in raw.parts:
            probe = probe / part
            if probe.is_symlink():
                raise ValueError("الروابط الرمزية غير مسموحة")
    resolved = current.resolve(strict=False)
    if not resolved.is_relative_to(root.resolve(strict=True)):
        raise ValueError("المسار يخرج من مجلد المهمة المسموح")
    return workspace, resolved, str(raw)


def write_task_file(task_id, path, content):
    if not isinstance(content, str):
        raise ValueError("محتوى الملف يجب أن يكون نصًا")
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_FILE_BYTES:
        raise ValueError("حجم الملف يتجاوز 2 MB")
    _, target, relative = _target(task_id, path, create_parent=True)
    if target.exists():
        raise ValueError("الملف موجود مسبقًا؛ لا يسمح بالاستبدال")
    if target.suffix.casefold() not in TEXT_SUFFIXES:
        raise ValueError("امتداد الملف غير مدعوم للكتابة النصية")
    flags = "x"
    with target.open(flags, encoding="utf-8", newline="") as stream:
        stream.write(content)
    return {"ok": True, "task_id": task_id, "path": relative,
            "size": target.stat().st_size, "created": True}


def read_task_file(task_id, path, offset=0, limit=8000):
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("موضع القراءة غير صالح")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_READ_CHARS:
        raise ValueError("حجم جزء القراءة خارج النطاق")
    _, target, relative = _target(task_id, path)
    if not target.is_file() or target.suffix.casefold() not in TEXT_SUFFIXES:
        raise ValueError("الملف النصي غير موجود أو امتداده غير مدعوم")
    if target.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("الملف يتجاوز حد القراءة")
    raw_content = target.read_bytes()
    content = raw_content.decode("utf-8")
    if offset > len(content):
        raise ValueError("موضع القراءة يتجاوز نهاية الملف")
    chunk = content[offset:offset + limit]
    next_offset = offset + len(chunk)
    digest = hashlib.sha256(raw_content).hexdigest()
    return {"ok": True, "task_id": task_id, "path": relative,
            "offset": offset, "next_offset": next_offset,
            "total_chars": len(content), "content": chunk,
            "sha256": digest, "eof": next_offset >= len(content)}


def list_task_files(task_id, directory="work", limit=200):
    if directory not in ALLOWED_ROOTS:
        raise ValueError("يسمح باستعراض work/ أو outputs/ فقط")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_FILES:
        raise ValueError("حد عدد الملفات خارج النطاق")
    workspace = get_workspace(task_id).resolve(strict=True)
    root = workspace / directory
    if root.is_symlink():
        raise ValueError("مجلد المهمة لا يجوز أن يكون رابطًا رمزيًا")
    if not root.exists():
        return {"ok": True, "task_id": task_id, "files": [], "count": 0}
    results = []
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            raise ValueError("تم العثور على رابط رمزي داخل مساحة المهمة")
        if not item.is_file():
            continue
        relative = item.relative_to(workspace).as_posix()
        try:
            _, safe, _ = _target(task_id, relative)
        except ValueError:
            continue
        if safe.suffix.casefold() not in TEXT_SUFFIXES:
            continue
        results.append({"path": relative, "size": safe.stat().st_size})
        if len(results) >= limit:
            break
    return {"ok": True, "task_id": task_id, "files": results,
            "count": len(results), "truncated": len(results) == limit}


def inspect_task_image(task_id, path):
    """Return a bounded task image as a data URL for model-side visual inspection."""
    import base64

    image_mimes = {
        ".png": "image/png", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".webp": "image/webp",
    }
    _, target, relative = _target(task_id, path)
    suffix = target.suffix.casefold()
    if suffix not in image_mimes or not target.is_file():
        raise ValueError("الصورة غير موجودة أو نوعها غير مدعوم")
    size = target.stat().st_size
    if size <= 0 or size > 4 * 1024 * 1024:
        raise ValueError("حجم صورة المعاينة يتجاوز 4 MB أو غير صالح")
    image_bytes = target.read_bytes()
    if len(image_bytes) != size:
        raise PermissionError("تغيرت صورة المعاينة أثناء قراءتها؛ أعد الفحص")
    digest = hashlib.sha256(image_bytes).hexdigest()
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return {
        "ok": True, "task_id": task_id, "path": relative,
        "size": size, "mime_type": image_mimes[suffix],
        "sha256": digest,
        "_vision_image_url": f"data:{image_mimes[suffix]};base64,{encoded}",
    }



def revise_task_file(task_id, stage_id, path, expected_sha256, content, controller):
    """Revise an agent-authored artifact after verification, or after its verification failed."""
    if not isinstance(content, str):
        raise ValueError("محتوى الملف يجب أن يكون نصًا")
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_FILE_BYTES:
        raise ValueError("حجم الملف يتجاوز 2 MB")
    if not isinstance(expected_sha256, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256):
        raise ValueError("بصمة الملف المتوقعة غير صالحة")
    _, target, relative = _target(task_id, path)
    if target.suffix.casefold() not in TEXT_SUFFIXES:
        raise ValueError("امتداد الملف غير مدعوم للمراجعة النصية")
    if not target.is_file() or target.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("الملف غير موجود أو يتجاوز حد المراجعة")
    current_digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if not hmac.compare_digest(current_digest, expected_sha256.lower()):
        raise PermissionError("تغير الملف منذ قراءته؛ أعد قراءته قبل المراجعة")
    task = controller.get_task(task_id)
    if task.get("execution_authorized") is not True or task.get("state") != "running":
        raise PermissionError("تتطلب مراجعة الملف مهمة معتمدة وقيد التنفيذ")
    stage_matches = [
        item for item in task.get("stage_progress", [])
        if isinstance(item, dict) and item.get("stage_id") == stage_id
    ]
    if (
        len(stage_matches) != 1
        or stage_matches[0].get("status") not in {"verified", "verification_failed"}
    ):
        raise PermissionError(
            "يجب أن تكون المرحلة متحققة أو أن يكون فحصها قد فشل قبل مراجعة الملف"
        )
    artifacts = (stage_matches[0].get("result") or {}).get("artifacts")
    if not isinstance(artifacts, list) or relative not in artifacts:
        raise PermissionError("يمكن مراجعة الملفات المسجلة كمخرجات لهذه المرحلة فقط")
    preparation = (task.get("plan") or {}).get("execution_preparation") or {}
    manifest = preparation.get("execution_manifest")
    if not isinstance(manifest, list):
        raise ValueError("Execution manifest is invalid")
    if any(isinstance(item, dict) and item.get("stage_id") == stage_id for item in manifest):
        raise PermissionError("Command-backed stages must be repaired through their approved commands")

    fd, temporary = tempfile.mkstemp(
        prefix="ra7im-revision-", suffix=target.suffix, dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        latest_digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if not hmac.compare_digest(latest_digest, expected_sha256.lower()):
            raise PermissionError("تغير الملف أثناء المراجعة؛ لم يتم تطبيق التعديل")
        invalidation = controller.invalidate_stage_and_dependents(
            task_id, stage_id, "Agent revised a previously verified text artifact"
        )
        os.replace(temporary, target)
        temporary = None
        return {
            "ok": True, "task_id": task_id, "path": relative,
            "size": target.stat().st_size,
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "invalidated_stages": invalidation["invalidated_stages"],
            "next_step": "Re-read the affected stage instructions, complete the revised stage, and re-run every invalidated dependent stage.",
        }
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass


TOOLS = {
    "write_task_file": write_task_file,
    "read_task_file": read_task_file,
    "list_task_files": list_task_files,
    "inspect_task_image": inspect_task_image,
}
