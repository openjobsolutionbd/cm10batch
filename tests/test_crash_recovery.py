import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import crash_recovery as cr

NOW = datetime(2026, 12, 18, 12, 0, 0)


class MarkerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "session.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_no_marker_means_first_run_or_clean_stop(self):
        self.assertEqual(cr.inspect_previous_session(self.path, lambda pid: False).status, "none")

    def test_marker_of_a_dead_process_is_a_crash(self):
        cr.write_marker(self.path, NOW, pid=999999)
        check = cr.inspect_previous_session(self.path, lambda pid: False)
        self.assertEqual(check.status, "crashed")
        self.assertEqual(check.pid, 999999)
        self.assertEqual(check.last_seen, "2026-12-18T12:00:00")

    def test_marker_of_a_live_toolkit_process_blocks_a_second_instance(self):
        cr.write_marker(self.path, NOW, pid=999999)
        self.assertEqual(cr.inspect_previous_session(self.path, lambda pid: pid == 999999).status, "running")

    def test_reused_pid_that_is_not_the_toolkit_is_a_crash(self):
        cr.write_marker(self.path, NOW, pid=4242)
        self.assertEqual(cr.inspect_previous_session(self.path, lambda pid: False).status, "crashed")

    def test_own_marker_is_never_treated_as_another_instance(self):
        cr.write_marker(self.path, NOW)             # our own pid
        self.assertNotEqual(cr.inspect_previous_session(self.path, lambda pid: True).status, "running")

    def test_error_marker_is_reported_as_errored(self):
        cr.write_marker(self.path, NOW, pid=999999)
        cr.mark_error(self.path, NOW + timedelta(minutes=1), "KeyError: 'x'")
        check = cr.inspect_previous_session(self.path, lambda pid: False)
        self.assertEqual(check.status, "errored")
        self.assertIn("KeyError", check.error)

    def test_touch_updates_last_seen_but_keeps_start_time(self):
        cr.write_marker(self.path, NOW)
        cr.touch_marker(self.path, NOW + timedelta(minutes=5))
        data = cr.read_marker(self.path)
        self.assertEqual(data["started_at"], "2026-12-18T12:00:00")
        self.assertEqual(data["last_seen"], "2026-12-18T12:05:00")

    def test_touch_does_not_take_over_another_processes_marker(self):
        cr.write_marker(self.path, NOW, pid=999999)
        cr.touch_marker(self.path, NOW + timedelta(minutes=5))
        self.assertEqual(cr.read_marker(self.path)["last_seen"], "2026-12-18T12:00:00")

    def test_clear_removes_marker_and_is_idempotent(self):
        cr.write_marker(self.path, NOW)
        cr.clear_marker(self.path)
        cr.clear_marker(self.path)
        self.assertFalse(self.path.exists())

    def test_corrupt_marker_is_ignored_not_fatal(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertIsNone(cr.read_marker(self.path))
        self.assertEqual(cr.inspect_previous_session(self.path, lambda pid: False).status, "none")

    def test_marker_write_is_atomic_no_temp_files_left(self):
        cr.write_marker(self.path, NOW)
        self.assertEqual([p.name for p in Path(self.dir.name).iterdir()], ["session.json"])


def info(**kw):
    base = {"hwnd": None, "reopen_at": None, "backoff_until": None, "batch_complete": False,
            "pending_reset_at": None}
    base.update(kw)
    return base


class RecoverOperationsTests(unittest.TestCase):
    def test_limited_profile_whose_window_is_gone_is_finished_not_relaunched(self):
        reset = NOW + timedelta(hours=3)
        state = {"A": info(pending_reset_at=reset)}
        summary = cr.recover_interrupted_operations(state, ["A"])
        self.assertEqual(state["A"]["reopen_at"], reset)
        self.assertIsNone(state["A"]["pending_reset_at"])
        self.assertTrue(state["A"]["batch_complete"])
        self.assertEqual(summary.actions[0].kind, "limited_close_completed")
        self.assertEqual(summary.waiting_for_reset, 1)

    def test_limited_profile_whose_window_is_still_open_is_left_for_normal_inspection(self):
        reset = NOW + timedelta(hours=3)
        state = {"A": info(pending_reset_at=reset, hwnd=77)}
        summary = cr.recover_interrupted_operations(state, ["A"])
        self.assertFalse(state["A"]["batch_complete"])
        self.assertEqual(state["A"]["pending_reset_at"], reset)
        self.assertEqual(summary.actions[0].kind, "limited_window_still_open")

    def test_finished_profiles_stay_finished_and_the_pass_resumes_where_it_stopped(self):
        state = {"A": info(batch_complete=True, hwnd=1), "B": info(batch_complete=True, reopen_at=NOW),
                 "C": info(), "D": info()}
        summary = cr.recover_interrupted_operations(state, ["A", "B", "C", "D"])
        self.assertEqual((summary.inspected, summary.pending, summary.waiting_for_reset), (2, 2, 1))
        self.assertEqual(summary.next_pending, "C")
        self.assertEqual(summary.actions, [])
        self.assertTrue(state["A"]["batch_complete"] and state["B"]["batch_complete"])

    def test_recovery_is_idempotent(self):
        state = {"A": info(pending_reset_at=NOW + timedelta(hours=1))}
        cr.recover_interrupted_operations(state, ["A"])
        again = cr.recover_interrupted_operations(state, ["A"])
        self.assertEqual(again.actions, [])
        self.assertEqual(again.waiting_for_reset, 1)

    def test_clear_profile_with_stale_pending_value_is_left_alone(self):
        state = {"A": info(batch_complete=True, pending_reset_at=NOW)}
        self.assertEqual(cr.recover_interrupted_operations(state, ["A"]).actions, [])

    def test_no_profile_is_ever_marked_complete_without_evidence(self):
        state = {p: info() for p in "ABC"}
        cr.recover_interrupted_operations(state, list("ABC"))
        self.assertFalse(any(v["batch_complete"] for v in state.values()))


if __name__ == "__main__":
    unittest.main()
