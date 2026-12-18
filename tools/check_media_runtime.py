#!/usr/bin/env python3
"""Run a safe, generic FFmpeg render smoke test on the current device.

Creates a tiny synthetic test video in a unique directory under storage/.
It does not read user media, invoke a shell, install packages, or overwrite files.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


TIMEOUT_SECONDS = 45
MAX_LOG_CHARS = 5000


def run(argv, timeout=TIMEOUT_SECONDS):
    try:
        result = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
        return {
            "returncode": result.returncode,
            "stdout": (result.stdout or "")[:MAX_LOG_CHARS],
            "stderr": (result.stderr or "")[:MAX_LOG_CHARS],
        }
    except subprocess.TimeoutExpired:
        return {"returncode": None, "error": "timeout"}
    except OSError as exc:
        return {"returncode": None, "error": type(exc).__name__}


def names_from_table(output, kind):
    found = set()
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        flags = parts[0]
        if kind == "encoder" and len(flags) == 6 and set(flags) <= set("VASDF."):
            if parts[1] != "=":
                found.add(parts[1])
    return found


def main():
    report = {
        "device_render_smoke_test": True,
        "read_user_media": False,
        "installed_packages": False,
        "shell_used": False,
        "render_attempted": False,
    }

    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    report["ffmpeg_found"] = bool(ffmpeg)
    report["ffprobe_found"] = bool(ffprobe)

    if not ffmpeg or not ffprobe:
        report["ok"] = False
        report["reason"] = "ffmpeg_or_ffprobe_missing"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    version = run([ffmpeg, "-version"])
    probe_version = run([ffprobe, "-version"])
    enc_result = run([ffmpeg, "-hide_banner", "-encoders"])
    filters_result = run([ffmpeg, "-hide_banner", "-filters"])

    report["ffmpeg_operational"] = version["returncode"] == 0
    report["ffprobe_operational"] = probe_version["returncode"] == 0
    report["ffmpeg_version"] = (version.get("stdout") or "").splitlines()[:1]
    report["ffprobe_version"] = (probe_version.get("stdout") or "").splitlines()[:1]
    report["encoder_probe_ok"] = enc_result["returncode"] == 0
    report["filter_probe_ok"] = filters_result["returncode"] == 0

    if not report["ffmpeg_operational"] or not report["ffprobe_operational"]:
        report["ok"] = False
        report["reason"] = "media_binary_not_operational"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 3

    encoders = names_from_table(enc_result.get("stdout", "") + enc_result.get("stderr", ""), "encoder")
    video_encoder = next(
        (name for name in ("libx264", "mpeg4", "libopenh264", "libx265") if name in encoders),
        None,
    )
    audio_encoder = next(
        (name for name in ("aac", "libmp3lame", "libopus") if name in encoders),
        None,
    )
    report["selected_video_encoder"] = video_encoder
    report["selected_audio_encoder"] = audio_encoder
    report["encoder_count"] = len(encoders)

    if not video_encoder:
        report["ok"] = False
        report["reason"] = "no_supported_video_encoder_found"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 4

    project_root = Path(__file__).resolve().parents[1]
    output_root = project_root / "storage" / "media_runtime_checks"
    output_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="smoke_", dir=str(output_root)))
    output_file = work_dir / "ra7im_render_smoke.mp4"

    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24",
    ]
    if audio_encoder:
        command += [
            "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=44100",
            "-map", "0:v:0", "-map", "1:a:0",
        ]
    else:
        command += ["-map", "0:v:0"]

    command += [
        "-t", "2", "-c:v", video_encoder,
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
    ]
    if audio_encoder:
        command += ["-c:a", audio_encoder]
    command += [str(output_file)]

    report["render_attempted"] = True
    render = run(command)
    report["render_returncode"] = render["returncode"]
    if render.get("error"):
        report["render_error"] = render["error"]
    if render.get("stderr"):
        report["render_log"] = render["stderr"]

    if render["returncode"] != 0 or not output_file.is_file():
        report["ok"] = False
        report["reason"] = "ffmpeg_render_failed"
        report["artifact_path"] = str(output_file)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 5

    report["artifact_path"] = str(output_file)
    report["artifact_size_bytes"] = output_file.stat().st_size
    inspection = run([
        ffprobe, "-v", "error", "-protocol_whitelist", "file",
        "-show_entries",
        "format=format_name,duration,size:stream=index,codec_type,codec_name,width,height,sample_rate,channels",
        "-of", "json", str(output_file),
    ])
    if inspection["returncode"] != 0:
        report["ok"] = False
        report["reason"] = "ffprobe_validation_failed"
        report["ffprobe_log"] = inspection.get("stderr", "")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 6

    try:
        metadata = json.loads(inspection["stdout"])
    except (ValueError, TypeError):
        report["ok"] = False
        report["reason"] = "invalid_ffprobe_json"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 7

    streams = metadata.get("streams", [])
    video_streams = [item for item in streams if item.get("codec_type") == "video"]
    audio_streams = [item for item in streams if item.get("codec_type") == "audio"]
    report["media_metadata"] = metadata
    report["video_stream_verified"] = bool(video_streams)
    report["audio_stream_verified"] = bool(audio_streams)
    report["duration_seconds"] = (metadata.get("format") or {}).get("duration")
    report["ok"] = bool(video_streams and report["artifact_size_bytes"] > 0)
    report["reason"] = "render_and_probe_verified" if report["ok"] else "rendered_file_missing_video_stream"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 8


if __name__ == "__main__":
    sys.exit(main())
