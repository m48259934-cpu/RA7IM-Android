"""Provider-neutral role routing for the RAHIM dual-brain architecture.

This module selects a model role without pretending that a role is a trained
checkpoint. Each role resolves to an explicitly configured OpenAI-compatible
endpoint. Missing specialist configuration safely falls back to the existing
default provider until a specialist endpoint is configured.
"""
from dataclasses import dataclass
import os
import re


GENERAL_ROLE = "rahim"
SPECIALIST_ROLE = "moryatyx5_6"


@dataclass(frozen=True)
class BrainRoute:
    role: str
    display_name: str
    provider: str
    endpoint: str
    model: str
    api_key: str
    configured: bool
    dedicated: bool


def _latest_user_content(messages):
    for message in reversed(messages if isinstance(messages, list) else []):
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return " ".join(
                item.get("text", "") for item in content
                if isinstance(item, dict) and isinstance(item.get("text"), str)
            )
        return str(content or "")
    return ""


def select_brain_role(messages):
    """Route explicit skill/video workflows to the specialist; all else to RAHIM."""
    if any(isinstance(message, dict) and message.get("role") == "user" and message.get("attachment_type") == "skill" for message in (messages if isinstance(messages, list) else [])):
        return SPECIALIST_ROLE
    text = _latest_user_content(messages).casefold()
    specialist_terms = (
        "skill", "skills", "skill.md", "مهارة", "مهارات", "ملف المهارة",
        "فيديو", "فيديوهات", "video", "videos", "مونتاج", "رندر",
        "render", "animation", "تحريك",
    )
    if any(term in text for term in specialist_terms):
        return SPECIALIST_ROLE
    return GENERAL_ROLE


def resolve_brain_route(role, default_config, environ=None):
    """Resolve role-specific env configuration; never expose secrets in metadata."""
    if role not in (GENERAL_ROLE, SPECIALIST_ROLE):
        raise ValueError("Unknown RA7IM brain role")
    env = os.environ if environ is None else environ
    if role == GENERAL_ROLE:
        endpoint = env.get("RAHIM_ENDPOINT", "").strip()
        model = env.get("RAHIM_MODEL", "").strip()
        key = env.get("RAHIM_API_KEY", "").strip()
        provider = env.get("RAHIM_PROVIDER", "openai_compatible").strip().lower()
    else:
        endpoint = env.get("MORYATYX5_6_ENDPOINT", "").strip()
        model = env.get("MORYATYX5_6_MODEL", "").strip()
        key = env.get("MORYATYX5_6_API_KEY", "").strip()
        provider = env.get("MORYATYX5_6_PROVIDER", "openai_compatible").strip().lower()

    dedicated = bool(endpoint and model)
    if not dedicated:
        endpoint = default_config.endpoint
        model = default_config.model
        key = default_config.api_key
        provider = default_config.provider

    return BrainRoute(
        role=role,
        display_name="RAHIM" if role == GENERAL_ROLE else "MORYATYX5.6",
        provider=provider or "openai_compatible",
        endpoint=endpoint,
        model=model,
        api_key=key,
        configured=bool(endpoint and model),
        dedicated=dedicated,
    )


def route_chat(messages, default_config, environ=None):
    role = select_brain_role(messages)
    return resolve_brain_route(role, default_config, environ=environ)
