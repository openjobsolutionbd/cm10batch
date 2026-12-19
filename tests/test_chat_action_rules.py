import unittest

from chat_action_rules import (
    classify_action_candidate,
    normalize_action_label,
    select_action_candidate,
)


class ChatActionRuleTests(unittest.TestCase):
    def test_normalizes_case_and_trailing_punctuation_only(self):
        self.assertEqual(normalize_action_label("  TRY AGAIN… "), "try again")
        self.assertEqual(normalize_action_label("Continue now"), "continue now")

    def test_continue_requires_paused_usage_context(self):
        self.assertIsNone(classify_action_candidate(
            "Continue", "ButtonControl", (500, 300, 600, 340),
            200, 150, 4, []
        ))

    def test_continue_accepts_nearby_paused_usage_context(self):
        result = classify_action_candidate(
            "Continue", "ButtonControl", (500, 300, 600, 340),
            200, 150, 4, [("continue", 3, (450, 250, 650, 290))]
        )
        self.assertIsNotNone(result)
        self.assertEqual(result[1], "Continue")

    def test_continue_rejects_page_header_control(self):
        self.assertIsNone(classify_action_candidate(
            "Continue", "ButtonControl", (500, 70, 600, 110),
            200, 150, 4, [("continue", 3, (450, 250, 650, 290))]
        ))

    def test_continue_rejects_distant_context(self):
        self.assertIsNone(classify_action_candidate(
            "Continue", "ButtonControl", (500, 500, 600, 540),
            200, 150, 4, [("continue", 3, (450, 200, 650, 240))]
        ))

    def test_try_again_requires_exact_label_and_supported_control(self):
        self.assertIsNone(classify_action_candidate(
            "Try again later", "ButtonControl", (500, 300, 600, 340),
            200, 150, 4, []
        ))
        self.assertIsNone(classify_action_candidate(
            "Try again", "PaneControl", (500, 300, 600, 340),
            200, 150, 4, []
        ))

    def test_try_again_can_match_exact_in_body_control_without_context(self):
        result = classify_action_candidate(
            "Try again", "ButtonControl", (500, 300, 600, 340),
            200, 150, 4, []
        )
        self.assertIsNotNone(result)
        self.assertEqual(result[1], "Try again")

    def test_try_again_rejects_distant_error_context(self):
        self.assertIsNone(classify_action_candidate(
            "Try again", "ButtonControl", (500, 500, 600, 540),
            200, 150, 4, [("error", 3, (450, 200, 650, 240))]
        ))

    def test_selector_prefers_continue_when_both_are_present(self):
        continue_control = object()
        retry_control = object()
        result = select_action_candidate(
            [
                ("Try again", 8, (500, 400, 600, 440), "ButtonControl", retry_control),
                ("Continue", 4, (500, 300, 600, 340), "ButtonControl", continue_control),
            ],
            [("continue", 3, (450, 250, 650, 290))],
            200, 150,
        )
        self.assertEqual(result, ("Continue", continue_control))


if __name__ == "__main__":
    unittest.main()
