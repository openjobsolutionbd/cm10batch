import unittest

import limit_detection as ld
from limit_detection import LIMIT, NOT_LIMIT, UNCERTAIN, classify_hit


class PhraseMatchingTests(unittest.TestCase):
    def test_matches_ignoring_case_and_spacing(self):
        self.assertEqual(ld.find_limit_phrase("UPGRADE TO KEEP CHATTING"), "Upgrade to keep chatting")
        self.assertEqual(ld.find_limit_phrase("You\u00a0hit  your\nlimit"), "hit your limit")

    def test_typographic_apostrophes_do_not_break_matching(self):
        self.assertTrue(ld.normalize_text("You\u2019ve") == "you've")

    def test_ordinary_text_has_no_phrase(self):
        for text in ("Hello, how can I help you today?", "", None, "Start a new chat"):
            with self.subTest(text=text):
                self.assertIsNone(ld.find_limit_phrase(text))

    def test_text_has_limit_phrase_helper(self):
        self.assertTrue(ld.has_limit_phrase("Your free messages return at 5:00 PM"))
        self.assertFalse(ld.has_limit_phrase("nothing here"))


class ClassifyHitTests(unittest.TestCase):
    def test_trusted_banner_is_always_a_limit_even_on_a_large_page(self):
        text = "Your usage limit resets at 5:50 AM. Upgrade"
        result = classify_hit(text, matched_node="Your usage limit resets at 5:50 AM.", page_nodes=500)
        self.assertEqual((result.status, result.reason), (LIMIT, "trusted_banner"))

    def test_strong_phrase_on_small_page_is_a_limit(self):
        result = classify_hit("Upgrade to keep chatting It resets at 1:00 AM",
                              matched_node="Upgrade to keep chatting", page_nodes=40)
        self.assertEqual((result.status, result.reason), (LIMIT, "strong_phrase"))

    def test_strong_phrase_on_a_large_chat_page_is_not_a_limit(self):
        result = classify_hit("... hit your limit ...", matched_node="you hit your limit", page_nodes=250)
        self.assertEqual((result.status, result.reason), (NOT_LIMIT, "large_page"))

    def test_phrase_inside_a_long_paragraph_is_not_a_banner(self):
        paragraph = "Here is an essay about what happens when you hit your limit. " * 8
        result = classify_hit(paragraph, matched_node=paragraph, page_nodes=30)
        self.assertEqual((result.status, result.reason), (NOT_LIMIT, "long_text_not_banner"))

    def test_weak_phrase_with_supporting_text_is_a_limit(self):
        result = classify_hit("You have reached the limit Try again at 4:30 PM",
                              matched_node="You have reached the limit", page_nodes=30)
        self.assertEqual((result.status, result.reason), (LIMIT, "weak_phrase_with_support"))

    def test_weak_phrase_without_support_is_uncertain_not_clear_not_limited(self):
        result = classify_hit("Message limit settings Language Theme",
                              matched_node="Message limit settings", page_nodes=30)
        self.assertEqual(result.status, UNCERTAIN)
        self.assertEqual(result.reason, "weak_phrase_without_support")

    def test_no_phrase_is_not_a_limit(self):
        self.assertEqual(classify_hit("Hello", matched_node="Hello", page_nodes=5).status, NOT_LIMIT)

    def test_page_size_threshold_is_configurable(self):
        result = classify_hit("hit your limit reset", matched_node="hit your limit", page_nodes=60,
                              max_page_nodes=50)
        self.assertEqual(result.status, NOT_LIMIT)

    def test_every_known_phrase_is_recognised(self):
        for phrase in ld.TARGET_PHRASES:
            with self.subTest(phrase=phrase):
                self.assertEqual(ld.find_limit_phrase(f"xx {phrase.upper()} yy"), phrase)

    def test_weak_and_strong_lists_do_not_overlap(self):
        self.assertFalse(set(ld.STRONG_PHRASES) & set(ld.WEAK_PHRASES))
        self.assertTrue(set(ld.TRUSTED_LIMIT_PHRASES) <= set(ld.STRONG_PHRASES))


if __name__ == "__main__":
    unittest.main()
