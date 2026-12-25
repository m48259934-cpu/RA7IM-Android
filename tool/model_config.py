"""Secure, persistent configuration for OpenAI-compatible model endpoints."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit, urlunsplit


CHAT_COMPLETIONS_PATH = "/v1/chat/completions"
CONFIG_PATH = Path(__file__).resolve().parent.parent / "storage" / "model_config.json"


@dataclass(frozen=True)
class ModelConfig:
    provider: str
    endpoint: str
    model: str
    api_key: str = ""

    @property
    def configured(self):
        return bool(self.endpoint and self.model)


def normalize_chat_endpoint(value):
    raw = (value or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise ValueError("يجب أن يكون عنوان النموذج HTTP أو HTTPS صالحًا، دون بيانات دخول مضمّنة")
    path = parts.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path = (path + "/chat/completions") if path.endswith("/v1") else (path + CHAT_COMPLETIONS_PATH if path else CHAT_COMPLETIONS_PATH)
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def _validate(data):
    if not isinstance(data, dict):
        raise ValueError("إعدادات النموذج يجب أن تكون كائنًا")
    provider = str(data.get("provider") or "openai_compatible").strip().lower()
    model = str(data.get("model") or "").strip()
    endpoint = normalize_chat_endpoint(data.get("endpoint"))
    if len(provider) > 64 or not provider.replace("_", "").replace("-", "").isalnum():
        raise ValueError("اسم مزود النموذج غير صالح")
    if len(model) > 200:
        raise ValueError("اسم النموذج طويل جدًا")
    if not endpoint or not model:
        raise ValueError("عنوان النموذج واسم النموذج مطلوبان")
    key = data.get("api_key")
    if key is not None and not isinstance(key, str):
        raise ValueError("مفتاح API غير صالح")
    key = (key or "").strip()
    if provider == "llama_cpp":
        parts = urlsplit(endpoint)
        if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("محرك llama.cpp يجب أن يستخدم عنوان loopback محليًا")
        if key:
            raise ValueError("محرك llama.cpp المحلي لا يقبل مفاتيح API")
    return provider, endpoint, model, key


def _read_saved(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def save_model_config(data, path=None, clear_api_key=False):
    path = Path(path or CONFIG_PATH)
    provider, endpoint, model, supplied_key = _validate(data)
    previous = _read_saved(path) or {}
    key = "" if clear_api_key else (supplied_key or str(previous.get("api_key") or ""))
    payload = {"provider": provider, "endpoint": endpoint, "model": model, "api_key": key}
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".model-config-", dir=str(path.parent))
    try:
        if os.name == "posix":
            os.chmod(temporary, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        if os.name == "posix":
            os.chmod(path, 0o600)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return ModelConfig(provider, endpoint, model, key)


def load_model_config(environ=None, path=None):
    env = os.environ if environ is None else environ
    saved = _read_saved(Path(path or CONFIG_PATH))
    if saved is not None:
        try:
            provider, endpoint, model, key = _validate(saved)
            return ModelConfig(provider, endpoint, model, key)
        except ValueError:
            pass
    return ModelConfig(
        provider=(env.get("RA7IM_AI_PROVIDER") or "openai_compatible").strip().lower(),
        endpoint=normalize_chat_endpoint(env.get("RA7IM_AI_ENDPOINT")),
        model=(env.get("RA7IM_AI_MODEL") or "").strip(),
        api_key=(env.get("RA7IM_AI_API_KEY") or "").strip(),
    )


def public_model_config(config):
    """Return safe UI fields only; never return API keys or endpoint query secrets."""
    parts = urlsplit(config.endpoint)
    safe_endpoint = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    return {
        "ok": True,
        "provider": config.provider,
        "endpoint": safe_endpoint,
        "model": config.model,
        "configured": config.configured,
        "api_key_configured": bool(config.api_key),
    }
