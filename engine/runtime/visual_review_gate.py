"""Enforce visual review of rendered scene previews before video rendering."""

from pathlib import Path, PurePosixPath
import hashlib
import hmac


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_OUTPUT_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
VIDEO_OUTPUT_FLAGS = {"--out", "--output", "--video"}
AUDIO_INPUT_FLAGS = {"--audio", "--voice"}


def _option_values(argv, names):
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


def _has_option(argv, name):
    return any(token == name or (
        isinstance(token, str) and token.startswith(name + "=")
    ) for token in argv)


def _is_render_script(argv):
    return any(
        isinstance(arg, str) and arg.replace("\\", "/").endswith("render.py")
        for arg in argv
    )


def _is_video_render_entry(entry):
    argv = entry.get("argv") if isinstance(entry, dict) else None
    if not isinstance(argv, list) or not all(isinstance(arg, str) for arg in argv):
        return False
    output_values = _option_values(argv, VIDEO_OUTPUT_FLAGS)
    has_video_output = any(
        isinstance(value, str)
        and PurePosixPath(value.replace("\\", "/")).suffix.lower() in VIDEO_OUTPUT_SUFFIXES
        for value in output_values
    )
    executable = PurePosixPath(argv[0].replace("\\", "/")).name.lower()
    is_ffmpeg = executable in {"ffmpeg", "ffmpeg.exe"}
    # ffmpeg commonly receives its output as the final positional argument
    # rather than through --out/--output/--video.
    positional_video_output = (
        is_ffmpeg and
        PurePosixPath(argv[-1].replace("\\", "/")).suffix.lower()
        in VIDEO_OUTPUT_SUFFIXES
    )
    # Audio is optional; both render.py and direct ffmpeg video creation
    # must pass the same preview-review gate.
    return bool(
        (_is_render_script(argv) and has_video_output)
        or positional_video_output
    )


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
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        return None
    return path.as_posix()


def _manifest_entries(plan):
    preparation = plan.get("execution_preparation") if isinstance(plan, dict) else None
    manifest = preparation.get("execution_manifest") if isinstance(preparation, dict) else None
    return manifest if isinstance(manifest, list) else []


def _preview_command_before(entries, video_order):
    candidates = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        order = item.get("order")
        argv = item.get("argv")
        if (
            isinstance(order, bool) or not isinstance(order, int)
            or order >= video_order
            or not isinstance(argv, list)
            or not _is_render_script(argv)
        ):
            continue
        if _has_option(argv, "--stills") or _has_option(argv, "--preview"):
            candidates.append(item)
    if not candidates:
        raise PermissionError("يجب إنشاء معاينة المشاهد قبل إنتاج الفيديو")
    candidates.sort(key=lambda item: item["order"])
    return candidates[-1]


def _preview_paths_from_workspace(workspace):
    if workspace is None:
        raise PermissionError("مساحة العمل مطلوبة للتحقق من ملفات المعاينة")
    root = Path(workspace).resolve(strict=True)
    work_dir = root / "work"
    preview_dir = work_dir / "preview"
    if work_dir.is_symlink() or preview_dir.is_symlink():
        raise PermissionError("مجلد المعاينة يحتوي رابطًا رمزيًا غير مسموح")
    if not preview_dir.is_dir():
        raise PermissionError("لم يُنشأ مجلد work/preview")
    resolved_preview = preview_dir.resolve(strict=True)
    try:
        resolved_preview.relative_to(work_dir.resolve(strict=True))
    except ValueError as exc:
        raise PermissionError("مجلد المعاينة خارج مساحة work") from exc

    found = []
    for item in sorted(resolved_preview.rglob("*")):
        if item.is_symlink():
            raise PermissionError("ملفات المعاينة لا يجوز أن تستخدم روابط رمزية")
        if not item.is_file() or item.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        resolved = item.resolve(strict=True)
        try:
            resolved.relative_to(resolved_preview)
        except ValueError as exc:
            raise PermissionError("صورة المعاينة خارج مجلد المعاينة") from exc
        found.append(resolved.relative_to(root).as_posix())
        if len(found) > 200:
            raise PermissionError("عدد صور المعاينة يتجاوز الحد المسموح")
    if not found:
        raise PermissionError("لم تُنتج معاينة أي صور قابلة للفحص")
    return found


def required_preview_for_video_stage(plan, stage_id, workspace=None):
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
    video_order = video_entries[0].get("order")
    if isinstance(video_order, bool) or not isinstance(video_order, int):
        raise PermissionError("ترتيب أمر إنتاج الفيديو غير صالح")

    preview_entry = _preview_command_before(entries, video_order)
    argv = preview_entry["argv"]
    if _has_option(argv, "--stills"):
        values = _option_values(argv, {"--stills"})
        if len(values) != 1 or not values[0]:
            raise PermissionError("أمر المعاينة لا يحدد مسار الصورة")
        expected = _workspace_image_path(values[0])
        if expected is None:
            raise PermissionError("مسار صورة المعاينة خارج work/ أو نوعها غير مدعوم")
        return [expected]

    if _has_option(argv, "--preview"):
        return _preview_paths_from_workspace(workspace)

    raise PermissionError("صيغة أمر المعاينة غير مدعومة")


def require_visual_review(task_id, stage_id, plan, inspected_images, workspace=None):
    expected = required_preview_for_video_stage(plan, stage_id, workspace=workspace)
    if expected is None:
        return {"required": False, "passed": True, "paths": []}
    reviewed = inspected_images.get(task_id, {})
    if not isinstance(reviewed, dict):
        raise PermissionError("سجل مراجعة الصور غير صالح؛ أعد فحص المعاينة")
    root = Path(workspace).resolve(strict=True) if workspace is not None else None
    missing = []
    for relative in expected:
        expected_digest = reviewed.get(relative)
        target = root / relative if root is not None else None
        if (
            not isinstance(expected_digest, str)
            or len(expected_digest) != 64
            or target is None
        ):
            missing.append(relative)
            continue
        probe = root
        unsafe_path = False
        for part in PurePosixPath(relative).parts:
            probe = probe / part
            if probe.is_symlink():
                unsafe_path = True
                break
        if unsafe_path or not target.is_file():
            missing.append(relative)
            continue
        resolved_target = target.resolve(strict=True)
        try:
            resolved_target.relative_to(root)
        except ValueError:
            missing.append(relative)
            continue
        current_digest = hashlib.sha256(resolved_target.read_bytes()).hexdigest()
        if not hmac.compare_digest(current_digest, expected_digest):
            missing.append(relative)
    if missing:
        raise PermissionError(
            "تغيرت صورة المعاينة أو لم تُفحص نسختها الحالية؛ أعد فحص الصور قبل إنتاج الفيديو: "
            + ", ".join(missing[:20])
        )
    return {"required": True, "passed": True, "paths": expected, "content_bound": True}
