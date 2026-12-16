"""Safe, deterministic workspace verification for RA7IM tasks."""

import hashlib
import json
import os
import math
import shutil
import subprocess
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


def _validate_media_file(path):
    """Probe media containers and streams without executing file contents."""
    suffix = path.suffix.lower()
    if suffix not in VIDEO_EXTENSIONS and suffix not in AUDIO_EXTENSIONS:
        return None

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return False, "ffprobe is required to verify media outputs"

    try:
        result = subprocess.run(
            [
                ffprobe, "-v", "error",
                "-show_entries",
                "format=duration:stream=codec_type,codec_name,width,height,sample_rate",
                "-of", "json", str(path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=20,
            shell=False,
            check=False,
        )
        if result.returncode != 0:
            detail = (result.stderr or "ffprobe rejected the media file").strip()
            return False, detail[:500]

        payload = json.loads(result.stdout or "{}")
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
    except subprocess.TimeoutExpired:
        return False, "ffprobe timed out while verifying the media output"
    except (OSError, ValueError, TypeError) as exc:
        return False, f"Media verification failed: {type(exc).__name__}: {str(exc)[:300]}"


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

    passed = bool(results) and all(item[0] for item in results)
    return {
        "id": "skill_requirements_match",
        "passed": passed,
        "evidence": "; ".join(item[1] for item in results)[:4000],
        "matched_files": matched_files[:200],
    }
