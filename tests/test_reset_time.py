import unittest
from datetime import datetime, timedelta

import reset_time as rt
from reset_time import clamp_persisted_time, decide_reopen, parse_reset_time

NOW = datetime(2026, 12, 18, 14, 35, 0)


class ParseTests(unittest.TestCase):
    def test_clock_with_meridiem(self):
        p = parse_reset_time("Your usage limit resets at 5:50 PM.", NOW)
        self.assertEqual(p.candidate, datetime(2026, 12, 18, 17, 50))
        self.assertEqual(p.kind, rt.KIND_CLOCK)

    def test_dotted_meridiem_and_hour_only(self):
        self.assertEqual(parse_reset_time("resets at 5 a.m.", NOW).candidate, datetime(2026, 12, 18, 5, 0))
        self.assertEqual(parse_reset_time("resets at 12:30 A.M.", NOW).candidate, datetime(2026, 12, 18, 0, 30))
        self.assertEqual(parse_reset_time("resets at 12:00 PM", NOW).candidate, datetime(2026, 12, 18, 12, 0))

    def test_24_hour_clock(self):
        self.assertEqual(parse_reset_time("available until 17:30", NOW).candidate, datetime(2026, 12, 18, 17, 30))

    def test_ambiguous_bare_12_hour_clock_is_rejected(self):
        p = parse_reset_time("resets at 5:30", NOW)
        self.assertIsNone(p.candidate)
        self.assertEqual(p.problem, "ambiguous_12_hour_clock_without_am_pm")

    def test_impossible_clock_values_are_rejected(self):
        for text, problem in (("resets at 13:00 PM", "invalid_12_hour_clock"),
                              ("resets at 5:75 PM", "invalid_minute"),
                              ("resets at 25:00", "invalid_24_hour_clock")):
            with self.subTest(text=text):
                p = parse_reset_time(text, NOW)
                self.assertIsNone(p.candidate)
                self.assertEqual(p.problem, problem)

    def test_duration(self):
        p = parse_reset_time("Try again in 2 hours and 15 minutes", NOW)
        self.assertEqual(p.candidate, NOW + timedelta(hours=2, minutes=15))
        self.assertEqual(p.kind, rt.KIND_DURATION)
        self.assertEqual(parse_reset_time("resets in 0 minutes", NOW).problem, "zero_duration")

    def test_explicit_date(self):
        p = parse_reset_time("Your usage limit resets Dec 19 at 3:40 AM.", NOW)
        self.assertEqual(p.candidate, datetime(2026, 12, 19, 3, 40))
        self.assertEqual(p.kind, rt.KIND_DATE)

    def test_explicit_date_with_year_and_full_month_name(self):
        p = parse_reset_time("resets January 3, 2027 at 1:00 AM", NOW)
        self.assertEqual(p.candidate, datetime(2027, 1, 3, 1, 0))

    def test_year_boundary_date_without_year_rolls_to_next_year(self):
        now = datetime(2026, 12, 31, 22, 0)
        p = parse_reset_time("Your usage limit resets Jan 2 at 3:00 AM", now)
        self.assertEqual(p.candidate, datetime(2027, 1, 2, 3, 0))

    def test_invalid_calendar_date_is_rejected(self):
        p = parse_reset_time("resets Feb 30 at 3:00 AM", NOW)
        self.assertIsNone(p.candidate)
        self.assertEqual(p.problem, "invalid_calendar_date")

    def test_no_time_in_text(self):
        self.assertIsNone(parse_reset_time("You are out of messages", NOW).candidate)
        self.assertIsNone(parse_reset_time("", NOW).candidate)
        self.assertIsNone(parse_reset_time(None, NOW).candidate)


class DecideTests(unittest.TestCase):
    def test_future_clock_time_gets_buffer_and_is_never_early(self):
        d = decide_reopen("Your usage limit resets at 5:50 PM", NOW)
        self.assertEqual(d.reopen_at, datetime(2026, 12, 18, 18, 0))
        self.assertTrue(d.valid)
        self.assertGreater(d.reopen_at, NOW)

    def test_just_passed_clock_time_retries_soon(self):
        d = decide_reopen("resets at 2:20 PM", NOW)
        self.assertEqual(d.strategy, "just_passed_retry")
        self.assertEqual(d.reopen_at, NOW + timedelta(minutes=5))

    def test_clock_time_long_past_means_tomorrow_across_midnight(self):
        now = datetime(2026, 12, 18, 23, 50)
        d = decide_reopen("resets at 2:10 AM", now)
        self.assertEqual(d.strategy, "tomorrow")
        self.assertEqual(d.reopen_at, datetime(2026, 12, 19, 2, 20))

    def test_clock_time_across_month_and_year_end(self):
        now = datetime(2026, 12, 31, 23, 50)
        d = decide_reopen("resets at 1:00 AM", now)
        self.assertEqual(d.reopen_at, datetime(2027, 1, 1, 1, 10))

    def test_explicit_past_date_is_not_pushed_a_day_ahead(self):
        # The case seen in the logs: "Dec 18 at 2:10 AM" read at 14:35 on Dec 18.
        d = decide_reopen("Your usage limit resets Dec 18 at 2:10 AM.", NOW)
        self.assertEqual(d.strategy, "stated_date_passed_retry")
        self.assertEqual(d.reopen_at, NOW + timedelta(minutes=30))
        self.assertTrue(d.valid)

    def test_explicit_future_date(self):
        d = decide_reopen("Your usage limit resets Dec 22 at 9:00 AM", NOW)
        self.assertEqual(d.reopen_at, datetime(2026, 12, 22, 9, 10))

    def test_value_beyond_horizon_is_rejected_with_flagged_fallback(self):
        d = decide_reopen("Your usage limit resets Jan 30 at 9:00 AM", NOW)
        self.assertEqual(d.strategy, "fallback_beyond_horizon")
        self.assertFalse(d.valid)
        self.assertEqual(d.reopen_at, NOW + timedelta(hours=5))

    def test_ambiguous_time_uses_flagged_fallback(self):
        d = decide_reopen("resets at 5:30", NOW)
        self.assertFalse(d.valid)
        self.assertEqual(d.reopen_at, NOW + timedelta(hours=5))
        self.assertEqual(d.details["problem"], "ambiguous_12_hour_clock_without_am_pm")

    def test_no_time_uses_flagged_fallback(self):
        d = decide_reopen("Upgrade to keep chatting", NOW)
        self.assertEqual(d.strategy, "fallback_no_valid_time")
        self.assertFalse(d.valid)

    def test_every_decision_is_in_the_future_and_within_horizon(self):
        samples = ["resets at 5:50 PM", "resets at 2:20 PM", "resets at 2:10 AM", "resets in 3 hours",
                   "resets Dec 18 at 2:10 AM", "resets Dec 19 at 3:40 AM", "resets at 5:30", "nothing",
                   "resets Feb 30 at 3:00 AM", "resets Jan 30 at 9:00 AM"]
        for text in samples:
            with self.subTest(text=text):
                d = decide_reopen(text, NOW)
                self.assertGreater(d.reopen_at, NOW)
                self.assertLessEqual(d.reopen_at - NOW, rt.MAX_RESET_HORIZON)


class ClampTests(unittest.TestCase):
    def test_plausible_value_is_untouched(self):
        value = NOW + timedelta(days=3)
        self.assertEqual(clamp_persisted_time(value, NOW), (value, False))
        self.assertEqual(clamp_persisted_time(None, NOW), (None, False))

    def test_past_value_is_kept_so_a_due_profile_reopens(self):
        value = NOW - timedelta(days=2)
        self.assertEqual(clamp_persisted_time(value, NOW), (value, False))

    def test_implausibly_far_value_is_pulled_in(self):
        value, changed = clamp_persisted_time(NOW + timedelta(days=60), NOW)
        self.assertTrue(changed)
        self.assertEqual(value, NOW + timedelta(hours=5))

    def test_custom_limit_for_backoff(self):
        value, changed = clamp_persisted_time(NOW + timedelta(hours=20), NOW, max_ahead=timedelta(hours=12))
        self.assertTrue(changed)


if __name__ == "__main__":
    unittest.main()
