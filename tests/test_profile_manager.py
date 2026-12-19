import unittest
from datetime import datetime, timedelta

import profile_manager as pm
from profile_manager import ProcessingError, ProcessingManager, derive_status


def info(**kw):
    base = {"hwnd": None, "reopen_at": None, "fail_count": 0, "backoff_until": None,
            "batch_complete": False, "unverified_since": None, "pending_reset_at": None}
    base.update(kw)
    return base


NOW = datetime(2026, 12, 18, 12, 0, 0)


class DeriveStatusTests(unittest.TestCase):
    def test_all_statuses(self):
        cases = {
            pm.PENDING: info(),
            pm.BACKOFF: info(backoff_until=NOW + timedelta(minutes=5)),
            pm.INSPECTING: info(hwnd=1),
            pm.UNVERIFIED: info(hwnd=1, unverified_since=NOW),
            pm.CLOSING: info(hwnd=1, pending_reset_at=NOW + timedelta(hours=2)),
            pm.CLEAR: info(batch_complete=True, hwnd=1),
            pm.LIMITED: info(batch_complete=True, reopen_at=NOW + timedelta(hours=2)),
            pm.REOPENED: info(batch_complete=True, hwnd=1, reopen_at=NOW),
            pm.ATTENTION: info(batch_complete=True, hwnd=1, health_issue="login_required"),
        }
        for expected, record in cases.items():
            with self.subTest(expected=expected):
                self.assertEqual(derive_status(record, NOW), expected)

    def test_attention_profile_is_inspected_but_not_reported_as_clear(self):
        status = derive_status(info(batch_complete=True, hwnd=1, health_issue="login_required"), NOW)
        self.assertNotEqual(status, pm.CLEAR)

    def test_expired_backoff_is_pending_again(self):
        self.assertEqual(derive_status(info(backoff_until=NOW - timedelta(seconds=1)), NOW), pm.PENDING)


class ProcessingManagerTests(unittest.TestCase):
    def setUp(self):
        self.plist = ["Default", "Profile 1", "Profile 2"]
        self.state = {p: info() for p in self.plist}
        self.m = ProcessingManager(self.plist, self.state)

    def test_next_initial_is_stable_order_and_skips_nothing_unless_backoff(self):
        self.assertEqual(self.m.next_initial(NOW), "Default")
        self.state["Default"]["batch_complete"] = True
        self.assertEqual(self.m.next_initial(NOW), "Profile 1")

    def test_failing_profile_in_backoff_does_not_block_the_next_one(self):
        self.state["Default"]["backoff_until"] = NOW + timedelta(minutes=30)
        self.assertEqual(self.m.next_initial(NOW), "Profile 1")
        self.assertEqual(self.m.next_initial(NOW + timedelta(minutes=31)), "Default")

    def test_second_profile_cannot_begin_while_first_is_in_progress(self):
        self.m.begin("Default")
        with self.assertRaises(ProcessingError):
            self.m.begin("Profile 1")

    def test_unverified_profile_stays_current_until_terminal_outcome(self):
        self.m.begin("Default")
        self.m.finish("Default", "unverified")
        self.assertEqual(self.m.current, "Default")
        with self.assertRaises(ProcessingError):
            self.m.begin("Profile 1")
        self.m.begin("Default")                       # same profile retried
        self.state["Default"]["batch_complete"] = True
        self.m.finish("Default", "clear")
        self.assertIsNone(self.m.current)
        self.m.begin("Profile 1")

    def test_profile_cannot_be_inspected_twice_in_initial_pass(self):
        self.state["Default"]["batch_complete"] = True
        with self.assertRaises(ProcessingError):
            self.m.begin("Default", initial_pass=True)
        self.m.begin("Default", initial_pass=False)   # a reset reopen is allowed

    def test_unknown_outcome_is_treated_as_failed_and_releases_current(self):
        self.m.begin("Default")
        self.m.finish("Default", "something-odd")
        self.assertIsNone(self.m.current)

    def test_finish_requires_the_current_profile(self):
        with self.assertRaises(ProcessingError):
            self.m.finish("Default", "clear")

    def test_summary_counts_and_lists(self):
        self.state["Default"].update(batch_complete=True, hwnd=1)
        self.state["Profile 1"].update(batch_complete=True,
                                       reopen_at=NOW + timedelta(hours=1))
        summary = self.m.summary(NOW)
        self.assertEqual(summary["detected"], 3)
        self.assertEqual(summary["inspected"], 2)
        self.assertEqual(summary["pending"], 1)
        self.assertEqual(summary["by_status"], {pm.CLEAR: 1, pm.LIMITED: 1, pm.PENDING: 1})
        self.assertEqual(self.m.processed_profiles(), ["Default", "Profile 1"])
        self.assertEqual(self.m.pending_profiles(), ["Profile 2"])
        self.assertFalse(self.m.initial_pass_done())

    def test_many_profiles_no_fixed_limit(self):
        plist = [f"Profile {i}" for i in range(250)]
        state = {p: info(batch_complete=True) for p in plist}
        manager = ProcessingManager(plist, state)
        self.assertTrue(manager.initial_pass_done())
        self.assertIsNone(manager.next_initial(NOW))


if __name__ == "__main__":
    unittest.main()
