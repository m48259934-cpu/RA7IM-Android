"""Read-only media discovery and inspection for an approved task workspace."""

import json
import re
import shutil
import subprocess
from pathlib import PurePosixPath

from engine.runtime.skill_workspace import get_workspace

MAX_MEDIA_FILE_BYTES = 1024 * 1024 * 1024
MAX_PROBE_OUTPUT = 2 * 1024 * 1024
PROBE_TIMEOUT = 20


def _run_probe(argv, timeout=8):
    try:
        completed = subprocess.run(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, errors="replace",
            timeout=timeout, check=False, shell=False,
        )
        output = (completed.stdout or "") + "\n" + (completed.stderr or "")
        return {
            "ok": completed.returncode == 0,
            "returncode": completed.returncode,
            "output": output[:MAX_PROBE_OUTPUT],
            "truncated": len(output) > MAX_PROBE_OUTPUT,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": None, "error": "probe_timeout"}
    except OSError as exc:
        return {"ok": False, "returncode": None, "error": type(exc).__name__}


def _parse_names(output, marker):
    names = []
    for line in output.splitlines():
        if marker == "encoder" and re.match(r"^\s*[VAS.]\S{5}\s+", line):
            parts = line.split()
            if len(parts) > 1 and parts[1] != "=":
                names.append(parts[1])
        elif marker == "filter" and re.match(r"^\s*[TSC.]{3}\s+", line):
            parts = line.split()
            if len(parts) > 1 and parts[1] != "=":
                names.append(parts[1])
    return sorted(set(names))


def discover_media_capabilities():
    """Discover FFmpeg tools and a bounded list of compiled-in codecs/filters."""
    result = {
        "ok": True,
        "ffmpeg": {"available": False, "operational": False},
        "ffprobe": {"available": False, "operational": False},
        "encoders": [],
        "filters": [],
        "rendering_ready": False,
        "read_only": True,
        "installed_anything": False,
        "executed_skill_code": False,
    }

    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    result["ffmpeg"]["available"] = bool(ffmpeg)
    result["ffprobe"]["available"] = bool(ffprobe)

    if ffmpeg:
        version = _run_probe([ffmpeg, "-version"])
        result["ffmpeg"].update({
            "operational": version["ok"],
            "version": (version.get("output") or "").splitlines()[0][:300]
            if version.get("output") else None,
        })
        filters = _run_probe([ffmpeg, "-hide_banner", "-filters"])
        encoders = _run_probe([ffmpeg, "-hide_banner", "-encoders"])
        result["filters"] = _parse_names(filters.get("output", ""), "filter")[:120]
        result["encoders"] = _parse_names(encoders.get("output", ""), "encoder")[:120]
        result["filter_probe_ok"] = filters["ok"]
        result["encoder_probe_ok"] = encoders["ok"]

    if ffprobe:
        probe = _run_probe([ffprobe, "-version"])
        result["ffprobe"].update({
            "operational": probe["ok"],
            "version": (probe.get("output") or "").splitlines()[0][:300]
            if probe.get("output") else None,
        })

    result["rendering_ready"] = result["ffmpeg"]["operational"]
    result["inspection_ready"] = result["ffprobe"]["operational"]
    return result


def _resolve_media_file(task_id, relative_path):
    if not isinstance(relative_path, str) or not relative_path or len(relative_path) > 1024:
        raise ValueError("مسار ملف الوسائط غير صالح")
    if "\\" in relative_path or "\x00" in relative_path:
        raise ValueError("مسار ملف الوسائط غير صالح")

    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
        raise ValueError("يجب أن يكون المسار نسبيًا داخل مساحة المهمة")

    workspace = get_workspace(task_id)
    candidate = workspace.joinpath(*relative.parts)

    current = workspace
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("الروابط الرمزية غير مسموحة في ملفات الوسائط")

    resolved = candidate.resolve(strict=True)
    try:
        resolved.relative_to(workspace)
    except ValueError as exc:
        raise ValueError("ملف الوسائط خارج مساحة المهمة") from exc

    if not resolved.is_file():
        raise ValueError("المسار لا يشير إلى ملف عادي")
    size = resolved.stat().st_size
    if size <= 0 or size > MAX_MEDIA_FILE_BYTES:
        raise ValueError("حجم ملف الوسائط خارج الحدود المسموحة")
    return resolved, size


def inspect_media(task_id, path):
    """Inspect a workspace media file with ffprobe; never modifies the file."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"ok": False, "error": "ffprobe_not_found", "inspection_ready": False}

    media_path, size = _resolve_media_file(task_id, path)
    try:
        completed = subprocess.run(
            [
                ffprobe, "-v", "error", "-protocol_whitelist", "file",
                "-show_entries",
                "format=format_name,duration,size,bit_rate:stream=index,codec_type,codec_name,profile,width,height,pix_fmt,r_frame_rate,sample_rate,channels,channel_layout,duration,bit_rate",
                "-of", "json", str(media_path),
            ],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, errors="replace",
            timeout=PROBE_TIMEOUT, check=False, shell=False,
        )
    
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "ffprobe_timeout"}
    except OSError as exc:
        return {"ok": False, "error": "ffprobe_error", "details": type(exc).__name__}
    if completed.returncode != 0:
        return {
            "ok": False, "error": "ffprobe_failed",
            "details": (completed.stderr or "")[:2000],
            "returncode": completed.returncode,
        }
    if len(completed.stdout or "") > MAX_PROBE_OUTPUT:
        return {"ok": False, "error": "ffprobe_output_too_large"}

    try:
        data = json.loads(completed.stdout or "{}")
    except (ValueError, TypeError):
        return {"ok": False, "error": "invalid_ffprobe_json"}

    streams = data.get("streams", [])
    if not isinstance(streams, list):
        streams = []
    return {
        "ok": True,
        "path": path,
        "size_bytes": size,
        "format": data.get("format", {}),
        "streams": streams[:32],
        "stream_count": len(streams),
        "read_only": True,
        "modified_file": False,
        "executed_skill_code": False,
    }
