import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import crash_recovery as cr
import shutdown_coordination as sc


class FakePsutil:
    def __init__(self, cmdlines):
        self.cmdlines = cmdlines

    def Process(self, pid):
        if pid not in self.cmdlines:
            raise RuntimeError("no such process")
        outer = self
        return type("P", (), {"cmdline": lambda self_: outer.cmdlines[pid]})()


class RequestFileTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "shutdown.request"

    def tearDown(self):
        self.dir.cleanup()

    def test_no_file_means_no_request(self):
        self.assertFalse(sc.stop_requested(self.path))

    def test_request_roundtrip_and_clear(self):
        sc.request_stop(self.path, datetime(2026, 12, 18, 12, 0), "test")
        self.assertTrue(sc.stop_requested(self.path))
        self.assertEqual(sc.read_request(self.path)["requester"], "test")
        sc.clear_request(self.path)
        sc.clear_request(self.path)
        self.assertFalse(sc.stop_requested(self.path))

    def test_unreadable_request_file_still_counts_as_a_request(self):
        self.path.write_text("{broken", encoding="utf-8")
        self.assertTrue(sc.stop_requested(self.path))

    def test_write_is_atomic_no_temp_left(self):
        sc.request_stop(self.path)
        self.assertEqual([p.name for p in Path(self.dir.name).iterdir()], ["shutdown.request"])


class ProcessDetectionTests(unittest.TestCase):
    def test_only_chrome_opener_script_counts(self):
        ps = FakePsutil({1: ["py", "C:/tool/Chrome_Opener.py"], 2: ["py", "Chrome_Opener_Close_All.py"],
                         3: ["notepad.exe"]})
        self.assertTrue(sc.is_toolkit_process(1, ps))
        self.assertFalse(sc.is_toolkit_process(2, ps))      # a sibling script is not the monitor
        self.assertFalse(sc.is_toolkit_process(3, ps))
        self.assertFalse(sc.is_toolkit_process(99, ps))     # missing process

    def test_running_toolkit_pid_uses_marker_and_process_check(self):
        with tempfile.TemporaryDirectory() as d:
            session = Path(d) / "session.json"
            self.assertIsNone(sc.running_toolkit_pid(session, lambda pid: True))
            cr.write_marker(session, datetime(2026, 12, 18, 12, 0), pid=424242)
            self.assertEqual(sc.running_toolkit_pid(session, lambda pid: True), 424242)
            self.assertIsNone(sc.running_toolkit_pid(session, lambda pid: False))


class WaitForExitTests(unittest.TestCase):
    def make_clock(self):
        t = {"now": 0.0}
        return (lambda: t["now"]), (lambda s: t.__setitem__("now", t["now"] + s)), t

    def test_returns_true_as_soon_as_process_is_gone(self):
        clock, sleep, t = self.make_clock()
        alive_until = 5.0
        self.assertTrue(sc.wait_for_exit(1, lambda pid: t["now"] < alive_until, timeout=30,
                                         poll=1.0, sleep=sleep, clock=clock))
        self.assertLess(t["now"], 7)

    def test_returns_false_on_timeout_without_forcing_anything(self):
        clock, sleep, t = self.make_clock()
        self.assertFalse(sc.wait_for_exit(1, lambda pid: True, timeout=10, poll=1.0, sleep=sleep, clock=clock))
        self.assertGreaterEqual(t["now"], 10)


if __name__ == "__main__":
    unittest.main()
