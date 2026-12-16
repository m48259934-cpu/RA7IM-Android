"""Diagnose whether a local OpenAI-compatible model endpoint can serve RA7IM.

This script never prints API keys. It does not contact any endpoint unless --probe
is explicitly supplied, and probing remote hosts requires --allow-remote.
"""
import argparse
import json
import os
import platform
import shutil
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def _memory_kib():
    values = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            key, _, raw = line.partition(":")
            if key in ("MemTotal", "MemAvailable"):
                values[key] = int(raw.strip().split()[0])
    except (OSError, ValueError, IndexError):
        return {}
    return {
        "total_mb": round(values["MemTotal"] / 1024) if "MemTotal" in values else None,
        "available_mb": round(values["MemAvailable"] / 1024) if "MemAvailable" in values else None,
    }


def _android_release():
    try:
        result = subprocess.run(
            ["getprop", "ro.build.version.release"],
            capture_output=True, text=True, timeout=2, check=False,
        )
        value = result.stdout.strip()
        return value or None
    except (OSError, subprocess.SubprocessError):
        return None


def evaluate_model_storage(free_gb, model_size_gb=2.58, headroom_gb=0.5):
    required_gb = model_size_gb + headroom_gb
    return {
        "model_file_gb": model_size_gb,
        "recommended_free_gb": round(required_gb, 2),
        "sufficient": free_gb is not None and free_gb >= required_gb,
    }


def collect_diagnostics(model_dir=None):
    root = Path(model_dir or Path.home()).expanduser()
    try:
        disk = shutil.disk_usage(root)
        disk_info = {
            "path": str(root),
            "free_gb": round(disk.free / (1024 ** 3), 2),
            "total_gb": round(disk.total / (1024 ** 3), 2),
        }
    except OSError:
        disk_info = {"path": str(root), "free_gb": None, "total_gb": None}
    return {
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "android_release": _android_release(),
        "memory": _memory_kib(),
        "storage": disk_info,
        "local_model_storage_check": evaluate_model_storage(disk_info["free_gb"]),
    }


def probe_chat_endpoint(endpoint, model, api_key="", timeout=30):
    parts = urlsplit(endpoint)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Endpoint must be an absolute HTTP(S) URL")
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with exactly: RA7IM_LOCAL_OK"}],
        "stream": False,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    started = time.monotonic()
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
        choices = result.get("choices")
        valid = (
            isinstance(choices, list) and bool(choices)
            and isinstance(choices[0].get("message"), dict)
        )
        return {
            "ok": bool(valid),
            "latency_seconds": round(time.monotonic() - started, 3),
            "http_status": 200,
            "message_valid": bool(valid),
        }
    except HTTPError as exc:
        return {
            "ok": False, "http_status": exc.code,
            "error": "Endpoint returned HTTP %s" % exc.code,
        }
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": type(exc).__name__}


def _is_loopback(host):
    return host in ("127.0.0.1", "localhost", "::1")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", default=str(Path.home()))
    parser.add_argument("--probe", action="store_true",
                        help="send one minimal chat completion to the configured endpoint")
    parser.add_argument("--allow-remote", action="store_true",
                        help="allow --probe to contact a non-loopback endpoint")
    args = parser.parse_args(argv)

    endpoint = os.environ.get("RA7IM_AI_ENDPOINT", "").strip()
    model = os.environ.get("RA7IM_AI_MODEL", "").strip()
    api_key = os.environ.get("RA7IM_AI_API_KEY", "").strip()
    report = {
        "device": collect_diagnostics(args.model_dir),
        "model_configured": bool(endpoint and model),
        "model": model or None,
        "endpoint_configured": bool(endpoint),
        "api_key_configured": bool(api_key),
        "probe": None,
    }
    if args.probe:
        if not endpoint or not model:
            parser.error("--probe requires RA7IM_AI_ENDPOINT and RA7IM_AI_MODEL")
        host = urlsplit(endpoint).hostname
        if not _is_loopback(host) and not args.allow_remote:
            parser.error("Refusing remote probe; add --allow-remote only if intended")
        report["probe"] = probe_chat_endpoint(endpoint, model, api_key)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["probe"] is None or report["probe"]["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
