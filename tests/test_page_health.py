import unittest

import page_health as ph
from page_health import (ATTENTION, BLOCKING, HEALTHY, UNCONFIRMED, HealthConfirmer, classify_page)

NORMAL = ("Claude", "New chat", "How can I help you today?", "Write a message")


class ClassifyPageTests(unittest.TestCase):
    def test_normal_page_is_healthy(self):
        self.assertTrue(classify_page(NORMAL, page_nodes=40).healthy)

    def test_each_problem_family_is_recognised(self):
        cases = [
            (("This site can\u2019t be reached", "claude.ai took too long to respond"), 5, ph.NETWORK_ERROR),
            (("ERR_INTERNET_DISCONNECTED",), 5, ph.NETWORK_ERROR),
            (("Aw, Snap!", "Something went wrong while displaying this webpage."), 5, ph.BROWSER_ERROR),
            (("Just a moment...", "Verify you are human"), 8, ph.CHALLENGE),
            (("Welcome back", "Continue with Google", "Continue with email"), 12, ph.LOGIN_REQUIRED),
        ]
        for texts, nodes, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(classify_page(texts, nodes).status, expected)

    def test_hung_window_wins_over_everything(self):
        self.assertEqual(classify_page(NORMAL, 40, window_hung=True).status, ph.UNRESPONSIVE)

    def test_empty_page_is_unhealthy_not_clear(self):
        health = classify_page(("Claude",), page_nodes=1)
        self.assertEqual(health.status, ph.EMPTY)
        self.assertTrue(health.blocking)

    def test_blocking_and_attention_sets_do_not_overlap_and_exclude_healthy(self):
        self.assertFalse(BLOCKING & ATTENTION)
        self.assertNotIn(HEALTHY, BLOCKING | ATTENTION)

    def test_login_wording_on_a_large_chat_page_is_not_a_login_page(self):
        big = ("Continue with Google",) + tuple(f"message {i}" for i in range(200))
        self.assertTrue(classify_page(big, page_nodes=200).healthy)

    def test_in_chat_error_wording_is_not_a_page_health_problem(self):
        texts = NORMAL + ("Something went wrong", "Try again")
        self.assertTrue(classify_page(texts, page_nodes=40).healthy)

    def test_none_and_non_string_texts_are_tolerated(self):
        self.assertEqual(classify_page(None, 0).status, ph.EMPTY)
        self.assertTrue(classify_page(("ok", None, 5, "fine", "text", "more"), 6).healthy)

    def test_properties(self):
        self.assertTrue(classify_page(("Aw, Snap!",), 5).blocking)
        self.assertTrue(classify_page(("Continue with Google",), 10).attention)


class HealthConfirmerTests(unittest.TestCase):
    def test_problem_needs_two_consecutive_sightings(self):
        c = HealthConfirmer()
        self.assertIs(c.confirm("P", ph.EMPTY), UNCONFIRMED)
        self.assertEqual(c.confirm("P", ph.EMPTY), ph.EMPTY)

    def test_recovery_reports_immediately_and_resets(self):
        c = HealthConfirmer()
        c.confirm("P", ph.EMPTY)
        self.assertIsNone(c.confirm("P", None))
        self.assertIs(c.confirm("P", ph.EMPTY), UNCONFIRMED)

    def test_a_different_problem_restarts_confirmation(self):
        c = HealthConfirmer()
        c.confirm("P", ph.EMPTY)
        self.assertIs(c.confirm("P", ph.NETWORK_ERROR), UNCONFIRMED)

    def test_profiles_are_tracked_independently(self):
        c = HealthConfirmer()
        c.confirm("A", ph.EMPTY)
        self.assertIs(c.confirm("B", ph.EMPTY), UNCONFIRMED)


if __name__ == "__main__":
    unittest.main()
