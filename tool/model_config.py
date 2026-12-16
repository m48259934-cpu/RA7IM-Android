"""Configuration for pluggable RA7IM model runtimes."""
from dataclasses import dataclass
import os
from urllib.parse import urlsplit, urlunsplit


CHAT_COMPLETIONS_PATH = "/v1/chat/completions"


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
    """Accept either a server base URL or a full OpenAI-compatible endpoint."""
    raw = (value or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return raw
    path = parts.path.rstrip("/")
    if path.endswith("/chat/completions"):
        return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))
    if path.endswith("/v1"):
        path += "/chat/completions"
    elif path:
        path += CHAT_COMPLETIONS_PATH
    else:
        path = CHAT_COMPLETIONS_PATH
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def load_model_config(environ=None):
    """Load model settings while preserving the legacy RA7IM_AI_* contract."""
    env = os.environ if environ is None else environ
    return ModelConfig(
        provider=(env.get("RA7IM_AI_PROVIDER") or "openai_compatible").strip().lower(),
        endpoint=normalize_chat_endpoint(env.get("RA7IM_AI_ENDPOINT")),
        model=(env.get("RA7IM_AI_MODEL") or "").strip(),
        api_key=(env.get("RA7IM_AI_API_KEY") or "").strip(),
    )
