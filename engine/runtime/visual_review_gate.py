"""Enforce visual review of a generated storyboard before video rendering."""

from pathlib import PurePosixPath


def _workspace_image_path(value):
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip().replace("\\", "/")
    if normalized.startswith("../"):
        normalized = normalized[3:]
    path = PurePosixPath(normalized)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        return None
    if len(path.parts) < 2 or path.parts[0] != "work":
        return None
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
        return None
    return path.as_posix()


def _manifest_entries(plan):
    preparation = plan.get("execution_preparation") if isinstance(plan, dict) else None
    manifest = preparation.get("execution_manifest") if isinstance(preparation, dict) else None
    return manifest if isinstance(manifest, list) else []


def required_preview_for_video_stage(plan, stage_id):
    """Return the exact work/ image emitted by the prior stills command."""
    entries = _manifest_entries(plan)
    target = [
        item for item in entries
        if isinstance(item, dict) and item.get("stage_id") == stage_id
    ]
    if len(target) != 1:
        return None

    argv = target[0].get("argv")
    if not isinstance(argv, list):
        return None
    executable = str(argv[0]).rsplit("/", 1)[-1].lower() if argv else ""
    if executable not in {"python", "python3"}:
        return None
    if not any(str(arg).endswith("render.py") for arg in argv):
        return None
    if "--audio" not in argv or "--out" not in argv:
        return None

    try:
        video_order = int(target[0].get("order"))
    except (TypeError, ValueError):
        return None

    stills = [
        item for item in entries
        if isinstance(item, dict)
        and item.get("stage_id") != stage_id
        and isinstance(item.get("order"), int)
        and item["order"] < video_order
        and isinstance(item.get("argv"), list)
        and "--stills" in item["argv"]
    ]
    if not stills:
        raise PermissionError(
            "يجب إنشاء لوحة معاينة المشاهد قبل إنتاج الفيديو"
        )
    stills.sort(key=lambda item: item["order"])
    argv = stills[-1]["argv"]
    index = argv.index("--stills")
    if index + 1 >= len(argv):
        raise PermissionError("أمر معاينة المشاهد لا يحدد ملف الصورة")
    expected = _workspace_image_path(argv[index + 1])
    if expected is None:
        raise PermissionError("مسار لوحة المعاينة خارج work/ أو نوعه غير مدعوم")
    return expected


def require_visual_review(task_id, stage_id, plan, inspected_images):
    expected = required_preview_for_video_stage(plan, stage_id)
    if expected is None:
        return {"required": False, "passed": True, "path": None}
    reviewed = inspected_images.get(task_id, set())
    if expected not in reviewed:
        raise PermissionError(
            "يجب فحص صورة لوحة المشاهد بصريًا باستخدام inspect_task_image "
            "قبل الموافقة على إنتاج الفيديو: " + expected
        )
    return {"required": True, "passed": True, "path": expected}
