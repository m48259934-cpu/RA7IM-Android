import unittest
from tool.text_similarity import normalize_text, similarity


class TextSimilarityTests(unittest.TestCase):
    def test_normalizes_common_arabic_spelling_variants(self):
        self.assertEqual(normalize_text("اللُّغَة العَرَبِيَّة"), normalize_text("اللغه العربيه"))

    def test_character_ngrams_match_arabic_spelling_variants(self):
        self.assertGreater(similarity("باللغه العربيه", "أفضل الردود باللغة العربية"), 0.08)

    def test_unrelated_text_has_no_similarity(self):
        self.assertEqual(similarity("اللغة العربية", "قارب في المحيط"), 0.0)


if __name__ == "__main__":
    unittest.main()
