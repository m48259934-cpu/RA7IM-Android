"""Deterministic request-complexity classification for response sizing.

This controls the maximum response length only. It does not claim to control
or expose a model's private reasoning budget.
"""
import re

MIN_RESPONSE_TOKENS = 512
STANDARD_RESPONSE_TOKENS = 1024
COMPLEX_RESPONSE_TOKENS = 2048


_COMPLEXITY_PATTERNS = (
    r"\b(analy[sz]e|compare|evaluate|debug|implement|architect|refactor|audit|research)\b",
    r"(حلل|حلّل|قارن|قيّم|قيم|صمم|صمّم|نفذ|نفّذ|برمج|راجع|دقق|ابحث بعمق|اشرح بالتفصيل)",
    r"\b(step[- ]by[- ]step|comprehensive|in depth|multiple files|end[- ]to[- ]end)\b",
    r"(خطوة بخطوة|بالتفصيل|عدة ملفات|من البداية إلى النهاية|بشكل شامل)",
)
_CODE_PATTERN = re.compile(r"(^\s{0,3}(```|~~~)|\b(def |class |import |SELECT |CREATE TABLE|function ))", re.I | re.M)

# Remove explicitly negated Arabic action chains. Coordinated verbs inherit
# the negation ("لا أريدك أن تحلل أو تقارن") until a contrast such as "لكن".
_ARABIC_ACTION = (
    r"(?:حلل|حلّل|تحلل|تحلّل|قارن|تقارن|قيّم|تقيّم|قيم|تصمم|صمّم|"
    r"تنفذ|نفذ|تنفّذ|نفّذ|تبرمج|برمج|تراجع|راجع|تدقق|دقق|"
    r"تبحث|ابحث|تشرح|اشرح|تكتب|اكتب|تخطط|خطط)"
)
_ARABIC_NEGATED_ACTION = re.compile(
    r"(?:^|(?<=[\s؛،]))(?:و)?(?:لا|ليس|لن|ما)\s*"
    r"(?:(?:أريدك|اريدك|أريد|اريد|تريد|ترغب)\s*(?:أن\s*)?)?"
    r"(?:أن\s*)?(?:" + _ARABIC_ACTION + r")"
    r"(?:\s*(?:أو|و)\s*(?:(?:لا|لن|ما)\s*)?(?:" + _ARABIC_ACTION + r"))*"
    r"(?:\s+(?:بالتفصيل|بعمق|خطوة بخطوة))?"
)


def latest_user_text(messages):
    """Return text from the most recent user message, including text parts."""
    for message in reversed(messages if isinstance(messages, list) else []):
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "\n".join(
                part.get("text", "") for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
        return ""
    return ""


def classify_request_complexity(messages):
    """Classify the latest request as simple, standard, or complex."""
    text = latest_user_text(messages)
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return "standard"

    score = 0
    # Message length alone is not evidence of task complexity.
    # Negated actions describe excluded work, not requested complexity.
    intent_text = re.sub(
        r"\b(?:do not|don't|never|avoid)\s+(?:(?:perform|write|make)\s+)?(?:analy[sz]e|compare|evaluate|debug|implement|architect|refactor|audit|research|write code|make a plan)\b",
        "", normalized, flags=re.I,
    )
    intent_text = _ARABIC_NEGATED_ACTION.sub("", intent_text)

    if any(re.search(pattern, intent_text, re.I) for pattern in _COMPLEXITY_PATTERNS):
        score += 3
    elif re.search(r"^(اشرح|ما هو|ما هي|كيف يعمل|كيف تعمل|explain|what is|how does)\b", normalized, re.I):
        score += 1
    if _CODE_PATTERN.search(text):
        score += 2
    if len(re.findall(r"\n\s*(?:[-*•]|\d+[.)])\s+", text)) >= 3:
        score += 1
    if len(re.findall(r"\b(and|also|then|while|مع|وكذلك|ثم|بينما)\b", normalized, re.I)) >= 5:
        score += 1

    if score >= 3:
        return "complex"
    if score >= 1:
        return "standard"
    return "simple"



def adaptive_execution_policy(messages):
    """Return a bounded execution strategy for the latest user request.

    This is orchestration guidance, not a hidden-reasoning disclosure or a
    replacement for the agent's global safety and document-completeness guards.
    """
    complexity = classify_request_complexity(messages)
    if complexity == "complex":
        return {
            "complexity": complexity,
            "mode": "multi_step",
            "instruction": (
                "تعامل مع الطلب كمهمة متعددة المراحل: جزّئه إلى خطوات لازمة، "
                "واستخدم الأدوات المناسبة لكل خطوة، ثم راجع الأدلة والنتيجة قبل "
                "الإجابة. لا تنفذ بحثًا أو أداة لا تخدم الطلب."
            ),
        }
    if complexity == "standard":
        return {
            "complexity": complexity,
            "mode": "focused",
            "instruction": (
                "تعامل مع الطلب بطريقة مركزة: نفّذ الخطوات الضرورية فقط، "
                "واستخدم أداة عند الحاجة الفعلية، ثم أجب بوضوح."
            ),
        }
    return {
        "complexity": complexity,
        "mode": "direct",
        "instruction": (
            "الطلب بسيط: أجب مباشرة وباختصار دون تخطيط أو بحث أو استدعاء أدوات "
            "غير لازمة. إذا تطلب الطلب أداة أو قراءة مرفق إلزامي، فنفّذ ذلك "
            "ولا تتجاوز متطلبات الاكتمال أو الأمان."
        ),
    }

def response_token_budget(messages):
    """Choose a bounded output-token ceiling; never a hidden reasoning setting."""
    complexity = classify_request_complexity(messages)
    if complexity == "complex":
        return COMPLEX_RESPONSE_TOKENS
    if complexity == "standard":
        return STANDARD_RESPONSE_TOKENS
    return MIN_RESPONSE_TOKENS
