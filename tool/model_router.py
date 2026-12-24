"""Provider-neutral role routing for the RAHIM dual-brain architecture.

This is bounded intent routing, not model-level delegation: explicit skill
attachments and actionable media-production requests go to MORYATYX5.6.
Informational discussion remains with RAHIM.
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


def _latest_user_message(messages):
    for message in reversed(messages if isinstance(messages, list) else []):
        if isinstance(message, dict) and message.get("role") == "user":
            return message
    return {}


def _message_text(message):
    content = message.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            item.get("text", "") for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        )
    return str(content or "")


def _has_actionable_media_intent(text):
    """Recognize production/editing requests, not incidental media mentions."""
    value = re.sub(r"\s+", " ", text.casefold()).strip()
    # Explanations, teaching requests, and explicit negations are not production orders.
    non_action = (
        r"^(?:اشرح|علمني|علّمنا|كيف|ما|ماذا|لماذا|هل)\b.{0,100}(?:أنشئ|اصنع|حرر|عدّل|مونتج|فيديو|مقطع)",
        r"^(?:explain|teach|how|what|why|can you explain)\b.{0,100}(?:create|make|edit|render|video|clip|animation)",
        r"(?:لا|ليس|لن|لا أريد|لا تقم ب).{0,80}(?:أنشئ|اصنع|حرر|عدّل|مونتج|فيديو|مقطع)",
        r"\b(?:do not|don't|dont|never|not)\b.{0,80}(?:create|make|edit|render|video|clip|animation)",
    )
    if any(re.search(pattern, value) for pattern in non_action):
        return False

    patterns = (
        r"\b(create|make|generate|produce|edit|render|animate|montage)\b.{0,100}\b(video|videos|clip|animation)\b",
        r"\b(video|clip|animation)\b.{0,100}\b(create|make|generate|produce|edit|render|animate)\b",
        r"(أنشئ|اصنع|ولّد|انتج|حرر|عدّل|مونتج|ارندر|قم بعمل).{0,100}(فيديو|مقطع|مشهد|انيميشن|تحريك)",
        r"(فيديو|مقطع|مشهد).{0,100}(أنشئ|اصنع|ولّد|انتج|حرر|عدّل|مونتج|ارندر)",
    )
    return any(re.search(pattern, value) for pattern in patterns)


def _has_actionable_skill_intent(text):
    value = text.casefold()
    skill_ref = r"(skill(?:\.md)?|مهارة|مهارات|ملف المهارة)"
    action = r"(نفّذ|نفذ|شغّل|شغل|طبّق|طبق|حلّل|حلل|اقرأ|اتبع|execute|run|apply|analy[sz]e|read)"
    return bool(re.search(action + r".{0,80}" + skill_ref, value) or
                re.search(skill_ref + r".{0,80}" + action, value))


def select_brain_role(messages):
    """Select specialist only for current explicit skill/media execution intent."""
    latest = _latest_user_message(messages)
    if latest.get("attachment_type") == "skill":
        return SPECIALIST_ROLE
    text = _message_text(latest)
    if _has_actionable_skill_intent(text) or _has_actionable_media_intent(text):
        return SPECIALIST_ROLE
    return GENERAL_ROLE


def resolve_brain_route(role, default_config, environ=None):
    """Resolve one role; specialist never silently falls back to the legacy model."""
    if role not in (GENERAL_ROLE, SPECIALIST_ROLE):
        raise ValueError("Unknown RA7IM brain role")
    env = os.environ if environ is None else environ
    if role == GENERAL_ROLE:
        endpoint = env.get("RAHIM_ENDPOINT", "").strip()
        model = env.get("RAHIM_MODEL", "").strip()
        key = env.get("RAHIM_API_KEY", "").strip()
        provider = env.get("RAHIM_PROVIDER", "openai_compatible").strip().lower()
        dedicated = bool(endpoint and model)
        if not dedicated:
            endpoint = default_config.endpoint
            model = default_config.model
            key = default_config.api_key
            provider = getattr(default_config, "provider", "openai_compatible")
    else:
        endpoint = env.get("MORYATYX5_6_ENDPOINT", "").strip()
        model = env.get("MORYATYX5_6_MODEL", "").strip()
        key = env.get("MORYATYX5_6_API_KEY", "").strip()
        provider = env.get("MORYATYX5_6_PROVIDER", "openai_compatible").strip().lower()
        dedicated = bool(endpoint and model)
        if not dedicated:
            # Reuse the sole configured offline brain for skill/media execution.
            # This avoids both a dead-end specialist route and hosted fallback.
            if getattr(default_config, "provider", "") == "llama_cpp":
                endpoint = default_config.endpoint
                model = default_config.model
                key = ""
                provider = "llama_cpp"
            else:
                endpoint = model = key = ""
                provider = provider or "openai_compatible"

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
