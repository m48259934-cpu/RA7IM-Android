"""Deterministic request-complexity classification for response sizing.

This controls the maximum response length only. It does not claim to control
or expose a model's private reasoning budget.
"""
import re


MIN_RESPONSE_TOKENS = 512
STANDARD_RESPONSE_TOKENS = 1024
COMPLEX_RESPONSE_TOKENS = 2048
MAX_RESPONSE_TOKENS = 3072


_COMPLEXITY_PATTERNS = (
    r"\\b(analy[sz]e|compare|evaluate|debug|implement|architect|refactor|audit|research)\\b",
    r"(حلل|حلّل|قارن|قيّم|صمم|صمّم|نفذ|نفّذ|برمج|راجع|دقق|ابحث بعمق|اشرح بالتفصيل)",
    r"\\b(step[- ]by[- ]step|comprehensive|in depth|multiple files|end[- ]to[- ]end)\\b",
    r"(خطوة بخطوة|بالتفصيل|عدة ملفات|من البداية إلى النهاية|بشكل شامل)",
)
_CODE_PATTERN = re.compile(r"(^\\s{0,3}(```|~~~)|\\b(def |class |import |SELECT |CREATE TABLE|function )", re.I | re.M)


def latest_user_text(messages):
    """Return text from the most recent user message, including text parts."""
    for message in reversed(messages if isinstance(messages, list) else []):
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "\\n".join(
                part.get("text", "") for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
        return ""
    return ""


def classify_request_complexity(messages):
    """Classify the latest request as simple, standard, or complex."""
    text = latest_user_text(messages)
    normalized = re.sub(r"\\s+", " ", text).strip()
    if not normalized:
        return "standard"

    score = 0
    words = re.findall(r"\\w+", normalized, flags=re.UNICODE)
    if len(words) >= 80:
        score += 2
    elif len(words) >= 30:
        score += 1

    if any(re.search(pattern, normalized, re.I) for pattern in _COMPLEXITY_PATTERNS):
        score += 2
    elif re.search(r"^(اشرح|ما هو|ما هي|كيف يعمل|كيف تعمل|explain|what is|how does)\\b", normalized, re.I):
        score += 1
    if _CODE_PATTERN.search(text):
        score += 2
    if len(re.findall(r"\\n\\s*(?:[-*•]|\\d+[.)])\\s+", text)) >= 3:
        score += 1
    if len(re.findall(r"\\b(and|also|then|while|مع|وكذلك|ثم|بينما)\\b", normalized, re.I)) >= 5:
        score += 1

    if score >= 3:
        return "complex"
    if score >= 1:
        return "standard"
    return "simple"


def response_token_budget(messages):
    """Choose a bounded output-token ceiling; never a hidden reasoning setting."""
    complexity = classify_request_complexity(messages)
    if complexity == "complex":
        return COMPLEX_RESPONSE_TOKENS
    if complexity == "standard":
        return STANDARD_RESPONSE_TOKENS
    return MIN_RESPONSE_TOKENS
