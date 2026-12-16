"""Configuration for pluggable RA7IM model runtimes."""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class ModelConfig:
    provider: str
    endpoint: str
    model: str
    api_key: str = ""

    @property
    def configured(self):
        return bool(self.endpoint and self.model)


def load_model_config(environ=None):
    """Load model settings while preserving the legacy RA7IM_AI_* contract."""
    env = os.environ if environ is None else environ
    return ModelConfig(
        provider=(env.get("RA7IM_AI_PROVIDER") or "openai_compatible").strip().lower(),
        endpoint=(env.get("RA7IM_AI_ENDPOINT") or "").strip(),
        model=(env.get("RA7IM_AI_MODEL") or "").strip(),
        api_key=(env.get("RA7IM_AI_API_KEY") or "").strip(),
    )
