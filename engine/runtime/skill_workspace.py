"""Per-task workspaces for skills attached to the current conversation."""

import re
import shutil
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS = (ROOT / "storage" / "skills").resolve()
PENDING_SKILLS = ROOT / "storage" / "pending_skills"
AUDIO = (ROOT / "storage" / "audio").resolve()
IMAGES = (ROOT / "storage" / "images").resolve()
FILES = (ROOT / "storage" / "files").resolve()
WORKSPACES = (ROOT / "storage" / "workspaces").resolve()

MAX_FILES = 500
MAX_TOTAL_BYTES = 100 * 1024 * 1024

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



def _valid_id(value):
    return (
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", value)
    )


def _copy_skill(source, destination):
    count = 0
    total = 0

    for item in sorted(source.rglob("*")):
        relative = item.relative_to(source)
        parts = relative.parts

        if item.is_symlink():
            raise ValueError("المهارة تحتوي على رابط رمزي غير مسموح")

        if any(
            part in IGNORED_DIRS or part.startswith(".")
            for part in parts
        ):
            continue

        if (
            item.name.casefold() in SENSITIVE_NAMES
            or item.suffix.casefold() in SENSITIVE_SUFFIXES
        ):
            continue

        target = destination / relative

        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue

        if not item.is_file():
            continue

        count += 1
        total += item.stat().st_size

        if count > MAX_FILES or total > MAX_TOTAL_BYTES:
            raise ValueError("حجم المهارة أو عدد ملفاتها يتجاوز الحد")

        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)

    if not (destination / "SKILL.md").is_file():
        raise ValueError("ملف SKILL.md غير موجود في جذر المهارة")

    return {"files": count, "bytes": total}


def _resolve_skill_source(skill_id, skill_attachment_id=None):
    if not _valid_id(skill_id):
        raise ValueError("معرّف المهارة غير صالح")

    if skill_attachment_id is None:
        raise ValueError("يجب إرفاق ملف المهارة في المحادثة الحالية")

    try:
        attachment_uuid = uuid.UUID(str(skill_attachment_id))
        if attachment_uuid.hex != skill_attachment_id:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValueError("معرّف مرفق المهارة غير صالح")

    pending_root = Path(PENDING_SKILLS)
    if pending_root.is_symlink():
        raise ValueError("مجلد المهارات المؤقتة غير آمن")

    pending_root = pending_root.resolve(strict=True)
    raw_pending = pending_root / attachment_uuid.hex

    if raw_pending.is_symlink():
        raise ValueError("مجلد المرفق لا يجوز أن يكون رابطًا رمزيًا")

    pending_dir = raw_pending.resolve(strict=True)
    if pending_dir.parent != pending_root or not pending_dir.is_dir():
        raise ValueError("مجلد المهارة المرفقة غير صالح")

    children = list(pending_dir.iterdir())
    if (
        len(children) != 1
        or children[0].is_symlink()
        or not children[0].is_dir()
    ):
        raise ValueError("بنية مجلد المهارة المرفقة غير صالحة")

    source = children[0].resolve(strict=True)
    if (
        source.parent != pending_dir
        or source.name != skill_id
        or not source.is_dir()
    ):
        raise ValueError("المهارة لا تطابق معرّف المرفق")

    return source, "attached"



INPUT_EXTENSIONS = {
    "audio": ({".mp3", ".wav", ".m4a"}, 100 * 1024 * 1024),
    "image": ({".jpg", ".jpeg", ".png", ".webp"}, 8 * 1024 * 1024),
    "file": ({
        ".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm",
        ".py", ".js", ".ts", ".tsx", ".jsx", ".css", ".yaml",
        ".yml", ".log", ".sql", ".toml", ".ini", ".pdf", ".docx",
        ".xlsx", ".pptx", ".odt", ".ods", ".odp",
    }, 10 * 1024 * 1024),
}


def _resolve_input_attachment(attachment):
    if not isinstance(attachment, dict):
        raise ValueError("مرفق إدخال غير صالح")
    attachment_type = attachment.get("type")
    source_info = INPUT_EXTENSIONS.get(attachment_type)
    if source_info is None:
        raise ValueError("نوع مرفق الإدخال غير مدعوم")
    source_dir = {"audio": AUDIO, "image": IMAGES, "file": FILES}[attachment_type]
    allowed_extensions, max_bytes = source_info
    attachment_id = attachment.get("attachment_id")
    try:
        normalized_id = uuid.UUID(str(attachment_id)).hex
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("معرّف مرفق الإدخال غير صالح") from exc
    if source_dir.is_symlink() or not source_dir.is_dir():
        raise ValueError("مجلد مرفق الإدخال غير آمن أو غير موجود")
    resolved_dir = source_dir.resolve(strict=True)
    matches = [
        item for item in resolved_dir.glob(normalized_id + ".*")
        if item.suffix.lower() in allowed_extensions
        and item.is_file() and not item.is_symlink()
    ]
    if len(matches) != 1:
        raise ValueError("تعذر تحديد مرفق الإدخال")
    resolved = matches[0].resolve(strict=True)
    try:
        resolved.relative_to(resolved_dir)
    except ValueError as exc:
        raise ValueError("مسار مرفق الإدخال غير آمن") from exc
    size = resolved.stat().st_size
    if size <= 0 or size > max_bytes:
        raise ValueError("حجم مرفق الإدخال غير صالح")
    return resolved


def _copy_input_attachments(attachments, inputs, workspace):
    copied = []
    for attachment in attachments or []:
        source_file = _resolve_input_attachment(attachment)
        target = inputs / source_file.name
        if target.is_symlink():
            raise ValueError("ملف الإدخال الموجود غير آمن")
        if target.exists() and not target.is_file():
            raise ValueError("مسار ملف الإدخال الموجود غير صالح")
        if not target.exists():
            shutil.copy2(source_file, target)
        copied.append({
            "type": attachment["type"],
            "name": target.name,
            "path": str(target.relative_to(workspace)),
            "size": target.stat().st_size,
        })
    return copied

def prepare_workspace(
    skill_id, task_id, attachments=None, skill_attachment_id=None
):
    source, source_type = _resolve_skill_source(
        skill_id, skill_attachment_id
    )

    try:
        task_id = uuid.UUID(str(task_id)).hex
    except (ValueError, TypeError, AttributeError):
        raise ValueError("معرّف المهمة غير صالح")

    WORKSPACES.mkdir(parents=True, exist_ok=True)
    workspace = WORKSPACES / task_id

    if workspace.exists():
        if workspace.is_symlink():
            raise ValueError("مساحة العمل لا يجوز أن تكون رابطًا رمزيًا")
        resolved_workspace = workspace.resolve(strict=True)
        if resolved_workspace.parent != WORKSPACES.resolve() or not resolved_workspace.is_dir():
            raise ValueError("مساحة العمل الموجودة غير صالحة")
        skill_copy = resolved_workspace / "skill"
        inputs = resolved_workspace / "inputs"
        if (
            skill_copy.is_symlink() or not skill_copy.is_dir()
            or inputs.is_symlink() or not inputs.is_dir()
            or (skill_copy / "SKILL.md").is_symlink()
            or not (skill_copy / "SKILL.md").is_file()
        ):
            raise ValueError("بنية مساحة العمل الموجودة غير صالحة")

        copied_attachments = _copy_input_attachments(
            attachments, inputs, resolved_workspace
        )

        return {
            "ok": True,
            "created": False,
            "task_id": task_id,
            "skill_id": skill_id,
            "workspace": str(resolved_workspace.relative_to(ROOT)),
            "skill_directory": "skill",
            "input_directory": "inputs",
            "output_directory": "outputs",
            "attachments": copied_attachments,
            "message": "مساحة العمل موجودة مسبقًا وتم تحديث مدخلاتها",
        }

    workspace.mkdir()
    try:
        skill_copy = workspace / "skill"
        stats = _copy_skill(source, skill_copy)

        inputs = workspace / "inputs"
        inputs.mkdir()

        copied_attachments = _copy_input_attachments(
            attachments, inputs, workspace
        )

        return {
            "ok": True,
            "created": True,
            "task_id": task_id,
            "skill_id": skill_id,
            "skill_source": source_type,
            "workspace": str(workspace.relative_to(ROOT)),
            "skill_directory": "skill",
            "input_directory": "inputs",
            "output_directory": "outputs",
            "skill_copy": stats,
            "attachments": copied_attachments,
        }

    except Exception:
        shutil.rmtree(workspace, ignore_errors=True)
        raise


def get_workspace(task_id):
    try:
        task_id = uuid.UUID(str(task_id)).hex
    except (ValueError, TypeError, AttributeError):
        raise ValueError("معرّف المهمة غير صالح")

    workspace = (WORKSPACES / task_id).resolve()
    if workspace.parent != WORKSPACES or not workspace.is_dir():
        raise ValueError("مساحة العمل غير موجودة")

    return workspace
