"""Enforce visual review of a generated storyboard before video rendering."""

from pathlib import PurePosixPath


VIDEO_OUTPUT_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
VIDEO_OUTPUT_FLAGS = {"--out", "--output", "--video"}
AUDIO_INPUT_FLAGS = {"--audio", "--voice"}


def _option_values(argv, names):
    """Return values for both --flag value and --flag=value forms."""
    values = []
    for index, token in enumerate(argv):
        if token in names:
            value = argv[index + 1] if index + 1 < len(argv) else None
            if isinstance(value, str) and value.startswith("--"):
                value = None
            values.append(value)
            continue
        for name in names:
            prefix = name + "="
            if isinstance(token, str) and token.startswith(prefix):
                values.append(token[len(prefix):])
                break
    return values


def _is_video_render_entry(entry):
    argv = entry.get("argv") if isinstance(entry, dict) else None
    if not isinstance(argv, list) or not all(isinstance(arg, str) for arg in argv):
        return False
    audio_values = _option_values(argv, AUDIO_INPUT_FLAGS)
    output_values = _option_values(argv, VIDEO_OUTPUT_FLAGS)
    if not audio_values or not output_values:
        return False
    is_render_script = any(arg.replace("\\", "/").endswith("render.py") for arg in argv)
    has_video_output = any(
        isinstance(value, str)
        and PurePosixPath(value.replace("\\", "/")).suffix.lower() in VIDEO_OUTPUT_SUFFIXES
        for value in output_values
    )
    return is_render_script or has_video_output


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
    if not target:
        return None

    video_entries = [item for item in target if _is_video_render_entry(item)]
    if not video_entries:
        return None
    if len(video_entries) != 1:
        raise PermissionError("مرحلة إنتاج الفيديو تحتوي أوامر فيديو ملتبسة")

    video_entry = video_entries[0]
    video_order = video_entry.get("order")
    if isinstance(video_order, bool) or not isinstance(video_order, int):
        raise PermissionError("ترتيب أمر إنتاج الفيديو غير صالح")

    stills = [
        item for item in entries
        if isinstance(item, dict)
        and item.get("stage_id") != stage_id
        and isinstance(item.get("order"), int)
        and not isinstance(item.get("order"), bool)
        and item["order"] < video_order
        and isinstance(item.get("argv"), list)
        and _option_values(item["argv"], {"--stills"})
    ]
    if not stills:
        raise PermissionError(
            "يجب إنشاء لوحة معاينة المشاهد قبل إنتاج الفيديو"
        )
    stills.sort(key=lambda item: item["order"])
    stills_values = _option_values(stills[-1]["argv"], {"--stills"})
    if len(stills_values) != 1 or not stills_values[0]:
        raise PermissionError("أمر معاينة المشاهد لا يحدد ملف الصورة")
    expected = _workspace_image_path(stills_values[0])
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
