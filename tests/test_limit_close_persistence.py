"""Tests record_launch_success from Chrome_Opener.py WITHOUT importing the Windows script.

The function source is extracted with `ast` and executed against small stand-ins
for the Windows-only helpers. This checks the reset-time persistence logic only;
it is not a real Chrome / Windows test.
"""
import ast
import unittest
import error_classes
import retry_policy
from datetime import datetime, timedelta
from pathlib import Path

SOURCE = (Path(__file__).resolve().parent.parent / "Chrome_Opener.py").read_text(encoding="utf-8")


def load_functions(names, namespace):
    tree = ast.parse(SOURCE)
    wanted = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            wanted.append(node)
        elif isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in ("CLOSE_LOG_INTERVAL_MINUTES", "RETRY_TEXT")
                for t in node.targets):
            wanted.append(node)
    exec(compile(ast.Module(body=wanted, type_ignores=[]), "Chrome_Opener.py", "exec"), namespace)


class FakeUser32:
    def IsWindow(self, hwnd):
        return True


class LimitClosePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.reset_at = datetime.now() + timedelta(hours=3)
        self.logs = []
        self.saved = []
        self.close_results = []
        self.ns = {
            "datetime": datetime, "timedelta": timedelta, "user32": FakeUser32(),
            "log": self.logs.append,
            "save_state": lambda state: self.saved.append(
                {k: v.get("pending_reset_at") for k, v in state.items()}),
            "compute_reopen_time": lambda hit: (self.reset_at, "test"),
            "close_window": lambda hwnd: self.close_results.pop(0),
            "scan_diag": lambda: "",
            "retry_policy": retry_policy,
            "error_classes": error_classes,
            "diagnostic_event": lambda *a, **k: None,
        }
        load_functions({"_log_allowed", "schedule_retry", "record_launch_success"}, self.ns)
        self.info = {"hwnd": None, "reopen_at": None, "fail_count": 0, "backoff_until": None,
                     "batch_complete": False, "unverified_since": None, "pending_reset_at": None}
        self.state = {"P": self.info}

    def call(self, hit="limit", readable=True):
        self.ns["record_launch_success"]("P", self.info, 42, hit, self.state, readable=readable)

    def test_reset_time_is_saved_before_close_is_attempted(self):
        self.close_results = [True]
        self.call()
        self.assertEqual(self.saved[0]["P"], self.reset_at)  # first save happened with pending set

    def test_successful_close_promotes_pending_to_reopen_at(self):
        self.close_results = [True]
        self.call()
        self.assertEqual(self.info["reopen_at"], self.reset_at)
        self.assertIsNone(self.info["pending_reset_at"])
        self.assertTrue(self.info["batch_complete"])
        self.assertIsNone(self.info["hwnd"])

    def test_failed_close_keeps_reset_time_and_profile_pending(self):
        self.close_results = [False]
        self.call()
        self.assertEqual(self.info["pending_reset_at"], self.reset_at)
        self.assertFalse(self.info["batch_complete"])
        self.assertEqual(self.info["hwnd"], 42)
        self.assertIsNone(self.info["reopen_at"])
        self.assertEqual(self.saved[0]["P"], self.reset_at)

    def test_repeated_failed_close_does_not_repeat_log_lines(self):
        self.close_results = [False] * 5
        for _ in range(5):
            self.call()
        failed = [m for m in self.logs if "could not be closed" in m]
        limited = [m for m in self.logs if "limit found" in m]
        self.assertEqual(len(failed), 1)
        self.assertEqual(len(limited), 1)

    def test_pending_time_saved_only_when_it_changes(self):
        self.close_results = [False] * 3
        for _ in range(3):
            self.call()
        # Each call ends with its normal save (3). The extra pre-close save for the
        # pending reset time happens once (1), not once per retry.
        self.assertEqual(len(self.saved), 3 + 1)

    def test_failed_close_schedules_a_slowing_retry_and_flags_attention_after_five(self):
        self.close_results = [False] * 6
        for attempt in range(1, 6):
            self.call()
            self.assertIsNotNone(self.info["close_retry_at"])
            self.assertEqual(self.info["retry_attempts"]["close_failed"], attempt)
            self.info["close_fail_log_at"] = None          # let each message through for the check
        self.assertTrue(any("NEEDS ATTENTION" in m for m in self.logs))
        self.assertFalse(self.info["batch_complete"])

    def test_successful_close_after_failures_clears_retry_counters(self):
        self.close_results = [False, True]
        self.call()
        self.call()
        self.assertEqual(self.info["retry_attempts"], {})
        self.assertTrue(self.info["batch_complete"])

    def test_clear_readable_page_clears_stale_pending_time(self):
        self.info["pending_reset_at"] = self.reset_at
        self.call(hit=None, readable=True)
        self.assertIsNone(self.info["pending_reset_at"])
        self.assertTrue(self.info["batch_complete"])

    def test_unreadable_page_does_not_clear_pending_time(self):
        self.info["pending_reset_at"] = self.reset_at
        self.call(hit=None, readable=False)
        self.assertEqual(self.info["pending_reset_at"], self.reset_at)
        self.assertFalse(self.info["batch_complete"])


if __name__ == "__main__":
    unittest.main()
