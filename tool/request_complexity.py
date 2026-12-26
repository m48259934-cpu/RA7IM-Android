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


# A compact deterministic guard for requests whose answers can become stale.
# Explicit requests to avoid the web take precedence over freshness keywords.
_FRESH_INFO_PATTERNS = (
    r"\b(current|currently|latest|recent|today|tonight|now|right now|this week|this month|this year|up[- ]to[- ]date|breaking|live)\b",
    r"\b(price|prices|cost|exchange rate|weather|forecast|schedule|opening hours|availability|stock|version|release|election|poll|news|law|regulation|policy|president|minister|CEO|leader|prime minister|head of state|mayor|governor|ranking|standings|score|result|results|winner|champion|top scorer|population|market cap|interest rate|tax rate)\b",
    r"(حالي(?:اً|ا)?|الآن|اليوم|هذه الليلة|هذا الأسبوع|هذا الشهر|هذا العام|آخر تحديث|أحدث|الجديد|مؤخرًا|مؤخرا|مباشر|عاجل|سعر|الأسعار|تكلفة|سعر الصرف|الطقس|حالة الطقس|توقعات|جدول|مواعيد|متاح|التوفر|إصدار|نسخة|تحديث|إطلاق|انتخابات|استطلاع|أخبار|قانون|تشريع|لائحة|رئيس|وزير|المدير التنفيذي)",
)
_NO_WEB_PATTERNS = (
    r"\b(without (?:the )?internet|no web|don't (?:search|use the web|use internet)|do not (?:search|use the web|use internet)|offline only)\b",
    r"(?:^|[.!؟؛،]\s*|\s)(?:(?:أجب|أجيبي|رد|جاوب|أجبني)\s*)?(?:بدون (?:إنترنت|انترنت|الإنترنت|الانترنت)|لا تبحث في الويب|لا تستخدم الإنترنت)(?:[.!؟؛،]|$|\s)",
)


_HISTORICAL_CONTEXT_PATTERNS = (
    r"\b(?:in|during|by|before|after)\s+(?:the year\s+)?(?:1[0-9]{3}|20[0-2][0-9])\b",
    r"(?:عام|سنة|في عام|في سنة|خلال عام|خلال سنة)\s*(?:1[0-9]{3}|20[0-2][0-9])",
    r"\b(?:historically|history of|former|past)\b",
    r"(?:تاريخيًا|تاريخيا|سابقًا|سابقا|في الماضي|التاريخية)",
)


def requires_fresh_web_search(messages):
    """Whether the latest user request clearly depends on time-sensitive facts."""
    text = re.sub(r"\s+", " ", latest_user_text(messages)).strip()
    if not text:
        return False
    if any(re.search(pattern, text, re.I) for pattern in _NO_WEB_PATTERNS):
        return False
    if any(re.search(pattern, text, re.I) for pattern in _HISTORICAL_CONTEXT_PATTERNS):
        return False
    return any(re.search(pattern, text, re.I) for pattern in _FRESH_INFO_PATTERNS)


def requires_multiple_web_searches(messages):
    """Require separate search queries for explicit, current multi-subject comparisons."""
    text = re.sub(r"\s+", " ", latest_user_text(messages)).strip()
    if not text or not requires_fresh_web_search(messages):
        return False
    patterns = (
        r"\bcompare\b.{0,180}\b(?:and|versus|vs\.?|with)\b",
        r"(?:قارن|مقارنة)\s+(?:بين|ما بين).{1,180}(?:و|مقابل)",
        r"(?:أيهما|ايهما)\s+.{1,160}(?:أفضل|افضل|أحسن|احسن)",
        r"(?:الفرق|مقارنة)\s+بين.{1,180}(?:و|مقابل)",
        # Common Arabic wording also omits "بين": "قارن أحدث هاتف A وأحدث هاتف B".
        r"(?:قارن|مقارنة)\s+.{1,180}(?:\s+و\s+|\s+مقابل\s+)",
    )
    return any(re.search(pattern, text, re.I) for pattern in patterns)


def response_token_budget(messages):
    """Choose a bounded output-token ceiling; never a hidden reasoning setting."""
    complexity = classify_request_complexity(messages)
    if complexity == "complex":
        return COMPLEX_RESPONSE_TOKENS
    if complexity == "standard":
        return STANDARD_RESPONSE_TOKENS
    return MIN_RESPONSE_TOKENS
