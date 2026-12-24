"""Safe, minimal connectivity probe for the configured RA7IM model endpoint."""
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def probe_model_endpoint(config, timeout=20):
    """Send one minimal completion and return metadata only; never return model text or secrets."""
    parts = urlsplit(config.endpoint)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return {"ok": False, "error": "invalid_endpoint"}

    # llama.cpp is a local process: check its health endpoint before sending
    # a completion so a stopped runtime gets a precise diagnostic.
    if getattr(config, "provider", "") == "llama_cpp":
        if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost", "::1"):
            return {"ok": False, "error": "local_runtime_endpoint_required"}
        base_path = parts.path
        suffix = "/v1/chat/completions"
        if base_path.endswith(suffix):
            base_path = base_path[:-len(suffix)]
        health_url = parts._replace(path=base_path.rstrip("/") + "/health", query="", fragment="").geturl()
        try:
            with urlopen(Request(health_url, method="GET"), timeout=min(timeout, 5)) as health:
                if health.status != 200:
                    return {"ok": False, "http_status": health.status, "error": "local_model_not_ready"}
                health.read(4096)
        except HTTPError as exc:
            return {"ok": False, "http_status": exc.code, "error": "local_model_not_ready"}
        except (URLError, TimeoutError, OSError):
            return {"ok": False, "error": "local_model_not_running"}

    payload = {
        "model": config.model,
        "messages": [{"role": "user", "content": "Reply with exactly: RA7IM_MODEL_OK"}],
        "stream": False,
    }
    headers = {"Content-Type": "application/json"}
    if config.api_key:
        headers["Authorization"] = "Bearer " + config.api_key
    request = Request(
        config.endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    started = time.monotonic()
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            result = json.loads(response.read().decode("utf-8"))
        choices = result.get("choices") if isinstance(result, dict) else None
        first_choice = choices[0] if isinstance(choices, list) and choices else None
        message = first_choice.get("message") if isinstance(first_choice, dict) else None
        valid = isinstance(message, dict) and (
            isinstance(message.get("content"), str) or isinstance(message.get("tool_calls"), list)
        )
        return {
            "ok": bool(valid),
            "http_status": status,
            "latency_seconds": round(time.monotonic() - started, 3),
            "response_shape_valid": bool(valid),
            "error": None if valid else "invalid_chat_completion",
        }
    except HTTPError as exc:
        return {"ok": False, "http_status": exc.code, "error": "http_error"}
    except (URLError, TimeoutError, OSError):
        return {"ok": False, "error": "connection_error"}
    except (ValueError, json.JSONDecodeError):
        return {"ok": False, "error": "invalid_json"}
