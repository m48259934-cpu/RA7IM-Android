"""Dependency-free Arabic/English lexical similarity helpers.

This is hybrid lexical retrieval (normalization + token and character n-grams),
not a neural embedding model and not synonym-level semantic understanding.
"""
import re
import unicodedata

_TOKEN = re.compile(r"[\w\u0600-\u06ff]{2,}", re.UNICODE)
_DIACRITICS = re.compile(r"[\u064b-\u065f\u0670\u0640]")
_STOP = {
    "من", "في", "على", "الى", "إلى", "عن", "هذا", "هذه", "ذلك", "مع",
    "the", "and", "for", "that", "this", "with", "from", "have", "what",
}


def normalize_text(value):
    value = unicodedata.normalize("NFKC", value or "").casefold()
    value = _DIACRITICS.sub("", value)
    return (value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
            .replace("ٱ", "ا").replace("ى", "ي").replace("ة", "ه")
            .replace("ـ", ""))


def tokens(value):
    return {
        token for token in _TOKEN.findall(normalize_text(value))
        if token not in _STOP and not token.isdigit()
    }


def character_ngrams(value, n=3):
    compact = " ".join(normalize_text(value).split())
    if not compact:
        return set()
    if len(compact) < n:
        return {compact}
    return {compact[index:index + n] for index in range(len(compact) - n + 1)}


def similarity(query, candidate):
    """Return a 0..1 hybrid lexical score tolerant of Arabic spelling variants."""
    q_terms = tokens(query)
    c_terms = tokens(candidate)
    if not q_terms or not c_terms:
        return 0.0
    overlap = len(q_terms & c_terms)
    token_score = (2.0 * overlap) / (len(q_terms) + len(c_terms))
    q_grams = character_ngrams(query)
    c_grams = character_ngrams(candidate)
    gram_score = (
        (2.0 * len(q_grams & c_grams)) / (len(q_grams) + len(c_grams))
        if q_grams and c_grams else 0.0
    )
    return round(0.55 * token_score + 0.45 * gram_score, 6)
