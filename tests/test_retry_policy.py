import ast
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import error_classes
import retry_policy as rp
from retry_policy import PERMANENT, TEMPORARY, classify_failure, decide_retry, unverified_level

SOURCE = (Path(__file__).resolve().parent.parent / "Chrome_Opener.py").read_text(encoding="utf-8")


class ClassificationTests(unittest.TestCase):
    def test_known_kinds(self):
        for kind in ("launch_failed", "window_disappeared", "locked", "already_running", "close_failed"):
            with self.subTest(kind=kind):
                self.assertEqual(classify_failure(kind), TEMPORARY)
        self.assertEqual(classify_failure("chrome_not_found"), PERMANENT)

    def test_unknown_kind_is_temporary_but_still_bounded(self):
        self.assertEqual(classify_failure("something_new"), TEMPORARY)
        self.assertTrue(decide_retry("something_new", 6).parked)


class BackoffTests(unittest.TestCase):
    def test_launch_failure_backs_off_then_parks_instead_of_retrying_forever(self):
        minutes = [decide_retry("launch_failed", n).minutes for n in range(1, 7)]
        self.assertEqual(minutes, [5, 10, 20, 40, 60, 360])
        self.assertFalse(decide_retry("launch_failed", 5).parked)
        parked = decide_retry("launch_failed", 6)
        self.assertTrue(parked.parked)
        self.assertTrue(parked.needs_attention)

    def test_backoff_never_exceeds_cap_before_parking(self):
        for kind in ("launch_failed", "window_disappeared", "locked", "already_running"):
            schedule = rp.SCHEDULES[kind]
            for attempt in range(1, schedule.park_after):
                with self.subTest(kind=kind, attempt=attempt):
                    self.assertLessEqual(decide_retry(kind, attempt).minutes, schedule.cap_minutes)

    def test_every_temporary_kind_with_a_park_limit_eventually_parks(self):
        for kind, schedule in rp.SCHEDULES.items():
            if schedule.classification == TEMPORARY and schedule.park_after:
                self.assertTrue(decide_retry(kind, schedule.park_after).parked, kind)

    def test_close_failures_slow_down_but_are_never_parked(self):
        for attempt in (1, 5, 50, 500):
            self.assertFalse(decide_retry("close_failed", attempt).parked)
        self.assertLessEqual(decide_retry("close_failed", 500).minutes, 5)
        self.assertFalse(decide_retry("close_failed", 4).needs_attention)
        self.assertTrue(decide_retry("close_failed", 5).needs_attention)

    def test_permanent_failure_is_parked_at_once_for_a_day(self):
        d = decide_retry("chrome_not_found", 1)
        self.assertTrue(d.parked)
        self.assertEqual(d.minutes, 1440)
        self.assertEqual(d.classification, PERMANENT)

    def test_attempt_must_be_positive(self):
        with self.assertRaises(ValueError):
            decide_retry("launch_failed", 0)


class UnverifiedLevelTests(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(unverified_level(0), 0)
        self.assertEqual(unverified_level(4.9), 0)
        self.assertEqual(unverified_level(5), 1)
        self.assertEqual(unverified_level(29.9), 1)
        self.assertEqual(unverified_level(30), 2)


def load_schedule_retry(ns):
    tree = ast.parse(SOURCE)
    wanted = [n for n in tree.body
              if (isinstance(n, ast.FunctionDef) and n.name in ("schedule_retry", "record_launch_failure"))
              or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "RETRY_TEXT"
                                                    for t in n.targets))]
    exec(compile(ast.Module(body=wanted, type_ignores=[]), "Chrome_Opener.py", "exec"), ns)


class ScheduleRetryTests(unittest.TestCase):
    def setUp(self):
        self.logs, self.events, self.saves = [], [], []
        self.state = {"P": {"fail_count": 0, "backoff_until": None}}
        self.ns = {"datetime": datetime, "timedelta": timedelta, "retry_policy": rp,
                   "error_classes": error_classes,
                   "log": self.logs.append,
                   "diagnostic_event": lambda event, **k: self.events.append((event, k)),
                   "save_state": lambda st: self.saves.append(1), "state": self.state}
        load_schedule_retry(self.ns)
        self.info = self.state["P"]

    def test_failures_back_off_and_park_other_profiles_are_not_affected(self):
        for _ in range(5):
            self.ns["record_launch_failure"]("P", self.info)
        self.assertEqual(self.info["fail_count"], 5)
        self.assertFalse(any("NEEDS ATTENTION" in m for m in self.logs))
        before = datetime.now()
        decision = self.ns["record_launch_failure"]("P", self.info)
        self.assertTrue(decision.parked)
        self.assertTrue(any("NEEDS ATTENTION" in m for m in self.logs))
        self.assertGreaterEqual(self.info["backoff_until"], before + timedelta(hours=5, minutes=59))
        self.assertEqual(self.info["retry_attempts"]["launch_failed"], 0)   # fresh round after the pause

    def test_state_is_saved_for_backoff_but_not_for_close_retries(self):
        self.ns["schedule_retry"]("P", self.info, "launch_failed")
        self.assertEqual(len(self.saves), 1)
        self.ns["schedule_retry"]("P", self.info, "close_failed", field="close_retry_at")
        self.assertEqual(len(self.saves), 1)
        self.assertIsNotNone(self.info["close_retry_at"])
        self.assertEqual(self.info["fail_count"], 1)       # close failures do not count as launch failures

    def test_every_retry_is_recorded_as_a_diagnostic_event(self):
        self.ns["schedule_retry"]("P", self.info, "locked")
        name, details = self.events[-1]
        self.assertEqual(name, "retry_scheduled")
        self.assertEqual(details["kind"], "locked")
        self.assertEqual(details["classification"], TEMPORARY)

    def test_permanent_failure_parks_immediately(self):
        decision = self.ns["record_launch_failure"]("P", self.info, "chrome_not_found")
        self.assertTrue(decision.parked)
        self.assertGreater(self.info["backoff_until"], datetime.now() + timedelta(hours=23))


if __name__ == "__main__":
    unittest.main()
