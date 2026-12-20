"""Safe, deterministic workspace verification for RA7IM tasks."""

import hashlib
import json
import os
import math
import shutil
import signal
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path


MAX_FILES = 2000
MAX_TOTAL_BYTES = 500 * 1024 * 1024
EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "node_modules",
    "__pycache__", ".pytest_cache",
}


def _workspace_root(workspace):
    root = Path(workspace).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Workspace is not a directory")
    return root


def _hash_file(path):
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def snapshot_workspace(workspace):
    """Capture file hashes before execution. Inputs are excluded."""
    root = _workspace_root(workspace)
    files = {}
    errors = []
    total = 0

    for current, dirs, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        safe_dirs = []

        for name in dirs:
            path = current_path / name
            if name == "inputs":
                continue
            if path.is_symlink():
                errors.append(f"Symlink directory rejected: {path.relative_to(root)}")
                continue
            if name not in EXCLUDED_DIRS:
                safe_dirs.append(name)

        dirs[:] = safe_dirs

        for name in names:
            path = current_path / name
            relative = path.relative_to(root).as_posix()

            if path.is_symlink():
                errors.append(f"Symlink file rejected: {relative}")
                continue

            try:
                if not path.is_file():
                    continue
                resolved = path.resolve(strict=True)
                if not resolved.is_relative_to(root):
                    errors.append(f"Path escaped workspace: {relative}")
                    continue

                size, digest = _hash_file(path)
                total += size

                if len(files) >= MAX_FILES:
                    errors.append("Workspace file limit exceeded")
                    break
                if total > MAX_TOTAL_BYTES:
                    errors.append("Workspace size limit exceeded")
                    break

                files[relative] = {
                    "size": size,
                    "sha256": digest,
                }
            except (OSError, ValueError) as exc:
                errors.append(f"{relative}: {str(exc)[:300]}")

        if errors and (
            "Workspace file limit exceeded" in errors
            or "Workspace size limit exceeded" in errors
        ):
            break

    return {
        "ok": not errors,
        "version": 1,
        "files": files,
        "file_count": len(files),
        "total_bytes": total,
        "errors": errors[:100],
    }


class _HTMLCheck(HTMLParser):
    pass


VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v", ".mpeg", ".mpg", ".ts"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus"}

MAX_FFPROBE_STDOUT = 1024 * 1024
MAX_FFPROBE_STDERR = 64 * 1024
FFPROBE_DRAIN_GRACE_SECONDS = 1


def _kill_ffprobe_process_group(process):
    """Kill ffprobe and any descendants that may still hold inherited pipes."""
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except (ProcessLookupError, OSError):
        try:
            process.kill()
        except OSError:
            pass


def _drain_probe_stream(stream, limit, result, errors):
    captured = bytearray()
    total = 0
    try:
        while True:
            chunk = stream.read(64 * 1024)
            if not chunk:
                break
            if len(captured) < limit:
                captured.extend(chunk[:limit - len(captured)])
            total += len(chunk)
        result.append((bytes(captured), total))
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {str(exc)[:500]}")
    finally:
        try:
            stream.close()
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {str(exc)[:500]}")


def _run_ffprobe(command, timeout=20):
    """Run ffprobe with bounded capture, concurrent pipe draining and timeout cleanup."""
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        start_new_session=(os.name == "posix"),
    )
    stdout_result, stderr_result, drain_errors = [], [], []
    threads = [
        threading.Thread(target=_drain_probe_stream,
                         args=(process.stdout, MAX_FFPROBE_STDOUT, stdout_result, drain_errors),
                         daemon=True),
        threading.Thread(target=_drain_probe_stream,
                         args=(process.stderr, MAX_FFPROBE_STDERR, stderr_result, drain_errors),
                         daemon=True),
    ]
    for thread in threads:
        thread.start()
    timed_out = False
    deadline = time.monotonic() + timeout
    while True:
        if drain_errors:
            _kill_ffprobe_process_group(process)
            process.wait()
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            timed_out = True
            _kill_ffprobe_process_group(process)
            process.wait()
            break
        try:
            process.wait(timeout=min(0.05, remaining))
            break
        except subprocess.TimeoutExpired:
            continue

    # A completed ffprobe can leave descendants holding inherited pipe
    # descriptors open. Never join reader threads indefinitely: allow normal
    # EOF briefly, then terminate the process group and bound the final join.
    for thread in threads:
        thread.join(timeout=FFPROBE_DRAIN_GRACE_SECONDS)
    if any(thread.is_alive() for thread in threads):
        _kill_ffprobe_process_group(process)
        for thread in threads:
            thread.join(timeout=FFPROBE_DRAIN_GRACE_SECONDS)

    stdout, stdout_total = stdout_result[0] if stdout_result else (b"", 0)
    stderr, stderr_total = stderr_result[0] if stderr_result else (b"", 0)
    drain_incomplete = any(thread.is_alive() for thread in threads)
    return {
        "returncode": process.returncode,
        "stdout": stdout.decode("utf-8", errors="replace"),
        "stderr": stderr.decode("utf-8", errors="replace"),
        "stdout_truncated": stdout_total > MAX_FFPROBE_STDOUT,
        "stderr_truncated": stderr_total > MAX_FFPROBE_STDERR,
        "timed_out": timed_out,
        "drain_incomplete": drain_incomplete,
        "drain_error": bool(drain_errors),
        "drain_errors": drain_errors[:10],
    }


def _validate_media_file(path):
    """Probe media containers and streams without executing file contents."""
    suffix = path.suffix.lower()
    if suffix not in VIDEO_EXTENSIONS and suffix not in AUDIO_EXTENSIONS:
        return None

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return False, "ffprobe is required to verify media outputs"

    try:
        result = _run_ffprobe([
            ffprobe, "-v", "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,sample_rate",
            "-of", "json", str(path),
        ])
        if result["timed_out"]:
            return False, "ffprobe timed out while verifying the media output"
        if result.get("drain_incomplete"):
            return False, "ffprobe output pipes did not close after process cleanup"
        if result.get("drain_error"):
            detail = "; ".join(result.get("drain_errors", []))
            return False, f"ffprobe output could not be drained safely: {detail[:300]}"
        if result["stdout_truncated"]:
            return False, "ffprobe output exceeded the 1 MiB safety limit"
        if result["returncode"] != 0:
            detail = (result["stderr"] or "ffprobe rejected the media file").strip()
            return False, detail[:500]

        payload = json.loads(result["stdout"] or "{}")
        streams = payload.get("streams")
        media_format = payload.get("format")
        if not isinstance(streams, list) or not isinstance(media_format, dict):
            return False, "ffprobe returned incomplete media metadata"

        try:
            duration = float(media_format.get("duration", 0))
        except (TypeError, ValueError):
            duration = 0
        if not math.isfinite(duration) or duration <= 0:
            return False, "Media duration is missing or not positive"

        if suffix in VIDEO_EXTENSIONS:
            video_streams = [
                item for item in streams
                if isinstance(item, dict)
                and item.get("codec_type") == "video"
                and isinstance(item.get("codec_name"), str)
                and item.get("codec_name")
                and isinstance(item.get("width"), int)
                and item.get("width", 0) > 0
                and isinstance(item.get("height"), int)
                and item.get("height", 0) > 0
            ]
            if not video_streams:
                return False, "No valid video stream with dimensions was detected"
            stream = video_streams[0]
            return True, (
                f"Valid {stream['codec_name']} video, "
                f"{stream['width']}x{stream['height']}, duration {duration:.3f}s"
            )

        audio_streams = [
            item for item in streams
            if isinstance(item, dict)
            and item.get("codec_type") == "audio"
            and isinstance(item.get("codec_name"), str)
            and item.get("codec_name")
            and str(item.get("sample_rate", "")).isdigit()
            and int(item.get("sample_rate", 0)) > 0
        ]
        if not audio_streams:
            return False, "No valid audio stream with a sample rate was detected"
        return True, (
            f"Valid {audio_streams[0]['codec_name']} audio, "
            f"{audio_streams[0]['sample_rate']} Hz, duration {duration:.3f}s"
        )
    except (OSError, ValueError, TypeError) as exc:
        return False, f"Media verification failed: {type(exc).__name__}: {str(exc)[:300]}"


def _probe_media_metadata(path):
    """Return validated ffprobe metadata for duration and stream checks."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return False, "ffprobe is required to verify media synchronization"
    try:
        result = _run_ffprobe([
            ffprobe, "-v", "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,sample_rate,avg_frame_rate,duration",
            "-of", "json", str(path),
        ])
        if result["timed_out"]:
            return False, "ffprobe timed out while verifying media synchronization"
        if result.get("drain_incomplete"):
            return False, "ffprobe output pipes did not close after process cleanup"
        if result.get("drain_error"):
            detail = "; ".join(result.get("drain_errors", []))
            return False, f"ffprobe output could not be drained safely: {detail[:300]}"
        if result["stdout_truncated"]:
            return False, "ffprobe output exceeded the 1 MiB safety limit"
        if result["returncode"] != 0:
            detail = (result["stderr"] or "ffprobe rejected the media file").strip()
            return False, detail[:500]
        payload = json.loads(result["stdout"] or "{}")
        media_format = payload.get("format")
        streams = payload.get("streams")
        if not isinstance(media_format, dict) or not isinstance(streams, list):
            return False, "ffprobe returned incomplete media metadata"
        duration = float(media_format.get("duration", 0))
        if not math.isfinite(duration) or duration <= 0:
            return False, "Media duration is missing or not positive"
        return True, {"duration": duration, "streams": streams}
    except (OSError, ValueError, TypeError) as exc:
        return False, f"Media metadata probe failed: {type(exc).__name__}: {str(exc)[:300]}"


def _media_stream_duration(stream):
    """Return a positive finite stream duration, or None when ffprobe omits it."""
    if not isinstance(stream, dict):
        return None
    try:
        value = float(stream.get("duration", 0))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def _verify_video_audio_sync(workspace, video_names):
    """Compare each rendered video with the task's single source narration audio."""
    root = _workspace_root(workspace)
    inputs_root = root / "inputs"
    if not inputs_root.is_dir() or inputs_root.is_symlink():
        return None

    audio_inputs = []
    for current, directories, names in os.walk(inputs_root, followlinks=False):
        current_path = Path(current)
        directories[:] = [
            name for name in directories
            if not (current_path / name).is_symlink()
        ]
        for name in names:
            candidate = current_path / name
            if (
                candidate.suffix.lower() in AUDIO_EXTENSIONS
                and candidate.is_file()
                and not candidate.is_symlink()
            ):
                try:
                    candidate.resolve(strict=True).relative_to(inputs_root.resolve(strict=True))
                except (OSError, ValueError):
                    continue
                audio_inputs.append(candidate)

    if not audio_inputs:
        return None
    if len(audio_inputs) != 1:
        return False, (
            f"Cannot identify one narration master: found {len(audio_inputs)} audio inputs"
        )

    audio_ok, audio_data = _probe_media_metadata(audio_inputs[0])
    if not audio_ok:
        return False, f"Source narration audio could not be verified: {audio_data}"
    source_audio_streams = [
        item for item in audio_data["streams"]
        if isinstance(item, dict) and item.get("codec_type") == "audio"
    ]
    if not source_audio_streams:
        return False, "Source narration file contains no audio stream"
    source_stream_duration = _media_stream_duration(source_audio_streams[0])
    if source_stream_duration is None:
        return False, "Source narration audio stream duration is unavailable"

    evidence = []
    for name in video_names:
        video_path = (root / name).resolve(strict=True)
        try:
            video_path.relative_to(root)
        except ValueError:
            return False, f"Video output escapes the task workspace: {name}"
        if not video_path.is_file() or (root / name).is_symlink():
            return False, f"Video output is missing or unsafe: {name}"

        video_ok, video_data = _probe_media_metadata(video_path)
        if not video_ok:
            return False, f"{name}: video metadata could not be verified: {video_data}"

        video_streams = [
            item for item in video_data["streams"]
            if isinstance(item, dict) and item.get("codec_type") == "video"
        ]
        rendered_audio_streams = [
            item for item in video_data["streams"]
            if isinstance(item, dict) and item.get("codec_type") == "audio"
        ]
        if not video_streams:
            return False, f"{name}: no video stream was detected"
        if not rendered_audio_streams:
            return False, f"{name}: rendered video has no narration/audio stream"

        video_duration = video_data["duration"]
        audio_duration = audio_data["duration"]
        rendered_audio_duration = _media_stream_duration(rendered_audio_streams[0])
        rendered_video_duration = _media_stream_duration(video_streams[0])
        if rendered_audio_duration is None or rendered_video_duration is None:
            return False, f"{name}: rendered audio/video stream duration is unavailable"
        frame_rate = video_streams[0].get("avg_frame_rate", "")
        frame_tolerance = 0.0
        if isinstance(frame_rate, str) and "/" in frame_rate:
            try:
                numerator, denominator = frame_rate.split("/", 1)
                fps = float(numerator) / float(denominator)
                if math.isfinite(fps) and fps > 0:
                    frame_tolerance = 1.0 / fps
            except (ValueError, ZeroDivisionError):
                pass
        tolerance = max(0.12, frame_tolerance)
        checks = (
            ("container", video_duration, audio_duration),
            ("video stream", rendered_video_duration, source_stream_duration),
            ("audio stream", rendered_audio_duration, source_stream_duration),
        )
        deltas = []
        for label, actual, expected in checks:
            difference = abs(actual - expected)
            if difference > tolerance:
                return False, (
                    f"{name}: {label} duration {actual:.3f}s differs from "
                    f"source narration {expected:.3f}s by {difference:.3f}s "
                    f"(allowed {tolerance:.3f}s)"
                )
            deltas.append(f"{label} delta {difference:.3f}s")
        evidence.append(
            f"{name}: " + ", ".join(deltas) + f" (allowed {tolerance:.3f}s)"
        )

    return True, "; ".join(evidence)


def _validate_changed_file(path):
    suffix = path.suffix.lower()

    try:
        media_result = _validate_media_file(path)
        if media_result is not None:
            return media_result
        if suffix == ".json":
            with path.open("r", encoding="utf-8") as stream:
                json.load(stream)
            return True, "Valid JSON"

        if suffix == ".svg":
            ET.parse(path)
            return True, "Valid SVG/XML"

        if suffix in {".html", ".htm"}:
            parser = _HTMLCheck()
            with path.open("r", encoding="utf-8") as stream:
                parser.feed(stream.read())
                parser.close()
            return True, "HTML parser accepted the file"

        return True, "No format-specific parser available"

    except Exception as exc:
        return False, f"{type(exc).__name__}: {str(exc)[:300]}"


def verify_workspace(workspace, baseline):
    """Compare the workspace with its pre-execution snapshot."""
    if not isinstance(baseline, dict) or baseline.get("ok") is not True:
        raise ValueError("A valid workspace baseline is required")

    before = baseline.get("files")
    if not isinstance(before, dict):
        raise ValueError("Invalid workspace baseline files")

    after = snapshot_workspace(workspace)
    changed = []
    removed = []

    for name, metadata in after["files"].items():
        if before.get(name) != metadata:
            changed.append(name)

    for name in before:
        if name not in after["files"]:
            removed.append(name)

    nonempty = [
        name for name in changed
        if after["files"][name]["size"] > 0
    ]
    empty = [
        name for name in changed
        if after["files"][name]["size"] == 0
    ]

    format_checks = []
    root = _workspace_root(workspace)

    for name in nonempty[:90]:
        path = root / name
        passed, evidence = _validate_changed_file(path)
        format_checks.append({
            "id": "format:" + name,
            "passed": passed,
            "evidence": evidence,
        })

    checks = [
        {
            "id": "workspace_scan",
            "passed": after["ok"],
            "evidence": (
                f"Scanned {after['file_count']} files"
                if after["ok"] else "; ".join(after["errors"][:10])
            ),
        },
        {
            "id": "changed_files_detected",
            "passed": bool(changed),
            "evidence": f"{len(changed)} new or modified files",
        },
        {
            "id": "changed_files_nonempty",
            "passed": bool(nonempty) and not empty,
            "evidence": (
                f"{len(nonempty)} non-empty; {len(empty)} empty"
            ),
        },
    ]

    checks.extend(format_checks)
    checks.append({
        "id": "format_check_coverage",
        "passed": len(nonempty) <= 90,
        "evidence": (
            f"Checked {min(len(nonempty), 90)} of {len(nonempty)} files"
        ),
    })

    return {
        "ok": all(item["passed"] for item in checks),
        "checks": checks,
        "evidence": {
            "changed_files": changed[:200],
            "removed_files": removed[:200],
            "file_count": after["file_count"],
            "total_bytes": after["total_bytes"],
        },
        "limitations": [
            "File integrity checks do not prove semantic correctness.",
            "Expected deliverables must be checked against skill requirements separately.",
        ],
    }


def verify_execution_result(execution_result):
    """Return a fail-closed check for the stage executor's result."""
    if not isinstance(execution_result, dict):
        return {
            "id": "execution_commands_succeeded",
            "passed": False,
            "evidence": "Execution result is missing or invalid",
        }

    total = execution_result.get("commands_total")
    ran = execution_result.get("commands_run")
    executed = execution_result.get("commands_executed") is True
    ok = execution_result.get("ok") is True
    valid_counts = (
        isinstance(total, int) and not isinstance(total, bool) and total > 0
        and isinstance(ran, int) and not isinstance(ran, bool)
        and 0 <= ran <= total
    )
    passed = bool(valid_counts and executed and ok and ran == total)
    if not valid_counts:
        evidence = "Execution command counts are missing or invalid"
    else:
        evidence = f"{ran} of {total} commands ran; executor_ok={ok}; executed={executed}"
    return {
        "id": "execution_commands_succeeded",
        "passed": passed,
        "evidence": evidence,
    }


def verify_declared_outputs(workspace, outputs, changed_files):
    """Verify explicit path/extension output declarations against new files.

    This intentionally fails closed for natural-language requirements that
    cannot be proven from a path or file extension alone.
    """
    from pathlib import PurePosixPath
    import re

    if not isinstance(outputs, list) or not outputs:
        return {
            "id": "skill_requirements_match",
            "passed": False,
            "evidence": "The skill declares no machine-verifiable outputs.",
        }
    if not isinstance(changed_files, list):
        changed_files = []

    candidates = [
        item for item in changed_files
        if isinstance(item, str) and item and not item.startswith("inputs/")
    ]
    if not candidates:
        return {
            "id": "skill_requirements_match",
            "passed": False,
            "evidence": "No new or modified deliverable files were detected.",
        }

    results = []
    matched_files = []
    for output in outputs[:100]:
        value = output.get("value") if isinstance(output, dict) else output
        if not isinstance(value, str) or not value.strip():
            results.append((False, "Invalid output declaration"))
            continue

        expected = value.strip().lower().replace("\\", "/")
        known_extensions = {
            ".mp4", ".mov", ".webm", ".mkv", ".avi",
            ".wav", ".mp3", ".m4a", ".aac", ".flac",
            ".png", ".jpg", ".jpeg", ".webp", ".svg",
            ".pdf", ".json", ".html", ".htm", ".txt",
            ".docx", ".xlsx", ".pptx", ".csv", ".zip",
        }
        expected_suffix = PurePosixPath(expected).suffix
        path_like = "/" in expected or expected_suffix in known_extensions and " " not in expected
        matched = []
        if path_like:
            normalized = expected.lstrip("./")
            matched = [
                name for name in candidates
                if name.lower() == normalized or name.lower().endswith("/" + normalized)
            ]
        else:
            extensions = set(re.findall(r"\.[a-z0-9]{2,8}\b", expected))
            extensions.update(
                "." + item for item in re.findall(
                    r"\b(mp4|mov|webm|mkv|avi|wav|mp3|m4a|aac|flac|png|jpg|jpeg|webp|svg|pdf|json|html|htm|txt|docx|xlsx|pptx|csv|zip)\b",
                    expected,
                )
            )
            if extensions:
                matched = [
                    name for name in candidates
                    if PurePosixPath(name.lower()).suffix in extensions
                ]

        if matched:
            for name in matched:
                if name not in matched_files:
                    matched_files.append(name)
            results.append((True, f"{value}: matched {', '.join(matched[:5])}"))
        else:
            results.append((False, f"{value}: no matching changed file; semantic-only requirements are not assumed"))

    video_outputs = [
        name for name in matched_files
        if PurePosixPath(name.lower()).suffix in VIDEO_EXTENSIONS
    ]
    if video_outputs:
        sync_result = _verify_video_audio_sync(workspace, video_outputs)
        if sync_result is not None:
            results.append(sync_result)

    passed = bool(results) and all(item[0] for item in results)
    return {
        "id": "skill_requirements_match",
        "passed": passed,
        "evidence": "; ".join(item[1] for item in results)[:4000],
        "matched_files": matched_files[:200],
    }
