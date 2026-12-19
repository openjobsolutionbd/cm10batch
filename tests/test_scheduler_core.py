import unittest
from datetime import datetime, timedelta

from scheduler_core import (due_reset_profiles, first_unverified_profile, initial_pass_complete,
                            next_pending_profile)


def make_info(**overrides):
    info = {"hwnd": None, "reopen_at": None, "fail_count": 0, "backoff_until": None,
            "batch_complete": False, "unverified_since": None}
    info.update(overrides)
    return info


class NextPendingProfileTests(unittest.TestCase):
    def test_returns_earliest_uninspected_profile_in_order(self):
        plist = ["Default", "Profile 1", "Profile 2"]
        state = {"Default": make_info(batch_complete=True),
                 "Profile 1": make_info(), "Profile 2": make_info()}
        self.assertEqual(next_pending_profile(plist, state), "Profile 1")

    def test_returns_none_when_initial_pass_complete(self):
        plist = ["Default", "Profile 1"]
        state = {p: make_info(batch_complete=True) for p in plist}
        self.assertIsNone(next_pending_profile(plist, state))

    def test_no_fixed_profile_count_limit(self):
        plist = ["Default"] + [f"Profile {i}" for i in range(1, 101)]
        state = {p: make_info(batch_complete=True) for p in plist}
        state["Profile 100"]["batch_complete"] = False
        self.assertEqual(next_pending_profile(plist, state), "Profile 100")

    def test_unreadable_profile_stays_current_until_completed(self):
        plist = ["Default", "Profile 1"]
        state = {"Default": make_info(hwnd=1, unverified_since=datetime.now()),
                 "Profile 1": make_info()}
        self.assertEqual(next_pending_profile(plist, state), "Default")


class FirstUnverifiedProfileTests(unittest.TestCase):
    def test_only_open_unverified_profiles_count(self):
        now = datetime.now()
        plist = ["A", "B", "C"]
        state = {"A": make_info(unverified_since=now),          # no window
                 "B": make_info(hwnd=5, unverified_since=now),  # open + unverified
                 "C": make_info(hwnd=6)}
        self.assertEqual(first_unverified_profile(plist, state), "B")

    def test_none_when_everything_verified(self):
        state = {"A": make_info(hwnd=5)}
        self.assertIsNone(first_unverified_profile(["A"], state))


class DueResetProfilesTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 18, 12, 0, 0)
        self.plist = ["Default", "Profile 1", "Profile 2", "Profile 3"]

    def test_clear_profiles_are_never_reopened(self):
        state = {p: make_info(batch_complete=True) for p in self.plist}
        self.assertEqual(due_reset_profiles(state, self.plist, set(), self.now), [])

    def test_only_due_profiles_are_returned_in_stable_order(self):
        past = self.now - timedelta(minutes=1)
        future = self.now + timedelta(hours=1)
        state = {"Default": make_info(batch_complete=True, reopen_at=future),
                 "Profile 1": make_info(batch_complete=True, reopen_at=past),
                 "Profile 2": make_info(batch_complete=True),
                 "Profile 3": make_info(batch_complete=True, reopen_at=past)}
        due = due_reset_profiles(state, self.plist, set(), self.now)
        self.assertEqual(due, [("Profile 1", 1), ("Profile 3", 3)])

    def test_open_backoff_and_running_profiles_are_skipped(self):
        past = self.now - timedelta(minutes=1)
        state = {"Default": make_info(reopen_at=past, hwnd=9),
                 "Profile 1": make_info(reopen_at=past, backoff_until=self.now + timedelta(minutes=5)),
                 "Profile 2": make_info(reopen_at=past),
                 "Profile 3": make_info(reopen_at=past, backoff_until=self.now - timedelta(minutes=5))}
        due = due_reset_profiles(state, self.plist, {"Profile 2"}, self.now)
        self.assertEqual(due, [("Profile 3", 3)])

    def test_exactly_due_time_is_due(self):
        state = {p: make_info() for p in self.plist}
        state["Default"]["reopen_at"] = self.now
        self.assertEqual(due_reset_profiles(state, self.plist, set(), self.now), [("Default", 0)])


class BackoffSkipTests(unittest.TestCase):
    def test_backoff_profile_is_skipped_only_when_now_is_given(self):
        now = datetime(2026, 12, 18, 12, 0, 0)
        plist = ["A", "B"]
        state = {"A": make_info(backoff_until=now + timedelta(minutes=10)), "B": make_info()}
        self.assertEqual(next_pending_profile(plist, state), "A")       # legacy behaviour
        self.assertEqual(next_pending_profile(plist, state, now), "B")
        self.assertEqual(next_pending_profile(plist, state, now + timedelta(minutes=11)), "A")

    def test_open_profile_with_stale_backoff_is_never_skipped(self):
        now = datetime(2026, 12, 18, 12, 0, 0)
        state = {"A": make_info(hwnd=3, backoff_until=now + timedelta(minutes=10))}
        self.assertEqual(next_pending_profile(["A"], state, now), "A")

    def test_initial_pass_complete(self):
        state = {"A": make_info(batch_complete=True), "B": make_info()}
        self.assertFalse(initial_pass_complete(["A", "B"], state))
        state["B"]["batch_complete"] = True
        self.assertTrue(initial_pass_complete(["A", "B"], state))


if __name__ == "__main__":
    unittest.main()
