"""Stub-based tests of the page-health code in Chrome_Opener.py (not a Windows test)."""
import ast
import unittest
from pathlib import Path

import error_classes
import limit_detection
import page_health

SOURCE = (Path(__file__).resolve().parent.parent / "Chrome_Opener.py").read_text(encoding="utf-8")
NORMAL = tuple(["Claude", "New chat", "Write a message", "How can I help?"] + [f"n{i}" for i in range(10)])


def load(ns):
    tree = ast.parse(SOURCE)
    wanted = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in ("monitor_open_window_health", "record_attention"):
            wanted.append(n)
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in
                                               ("HEALTH_CHECK_INTERVAL_SECONDS", "_health_cursor",
                                                "_last_health_check") for t in n.targets):
            wanted.append(n)
    exec(compile(ast.Module(body=wanted, type_ignores=[]), "Chrome_Opener.py", "exec"), ns)


class FakeUser32:
    def IsWindow(self, hwnd):
        return True


class Harness:
    def __init__(self):
        self.now = 1000.0
        self.logs, self.events, self.saves, self.calls = [], [], [], []
        self.page = {"hit": None, "names": NORMAL, "nodes": 20, "hung": False}
        self.state = {
            "A": {"hwnd": 11, "batch_complete": True, "reopen_at": None, "health_issue": None},
            "B": {"hwnd": 22, "batch_complete": True, "reopen_at": None, "health_issue": None},
            "C": {"hwnd": None, "batch_complete": True, "reopen_at": None, "health_issue": None},
        }
        self.plist = ["A", "B", "C"]
        h = self
        def scan_window(hwnd):
            h.calls.append(("scan", hwnd))
            return h.page["hit"], h.page["names"], True
        self.ns = {
            "time": type("T", (), {"time": staticmethod(lambda: h.now)}),
            "user32": FakeUser32(), "page_health": page_health, "limit_detection": limit_detection,
            "error_classes": error_classes,
            "window_is_hung": lambda hwnd: h.page["hung"], "scan_window": scan_window,
            "log": self.logs.append,
            "diagnostic_event": lambda e, **k: self.events.append((e, k)),
            "save_state": lambda st: self.saves.append(1),
            "_health_confirmer": page_health.HealthConfirmer(),
            "LIMIT_MAX_PAGE_NODES": 100, "_last_hit_node": "", "_last_scan_names": (),
            "_last_scan_info": (0, True, 20),
        }
        load(self.ns)

    def tick(self, seconds=61):
        self.now += seconds
        self.ns["_last_scan_names"] = self.page["names"]
        self.ns["_last_scan_info"] = (len(self.page["names"]), True, self.page["nodes"])
        self.ns["_last_hit_node"] = self.page["hit"] or ""
        self.ns["monitor_open_window_health"](self.state, self.plist)


class MonitorTests(unittest.TestCase):
    def test_windows_are_checked_one_per_interval_in_turn_and_closed_ones_skipped(self):
        h = Harness()
        h.tick(); h.tick(); h.tick()
        self.assertEqual([c[1] for c in h.calls], [11, 22, 11])

    def test_interval_is_respected(self):
        h = Harness()
        h.tick(61)
        h.tick(5)
        self.assertEqual(len(h.calls), 1)

    def test_problem_is_reported_only_after_two_consecutive_checks_of_the_same_window(self):
        h = Harness()
        h.page["names"] = ("Aw, Snap!", "x", "y", "z", "w")
        h.page["nodes"] = 5
        h.tick()                       # A, first sighting
        self.assertIsNone(h.state["A"]["health_issue"])
        h.tick()                       # B, first sighting for B
        h.tick()                       # A again -> confirmed
        self.assertEqual(h.state["A"]["health_issue"], page_health.BROWSER_ERROR)
        self.assertTrue(any("page health problem" in m for m in h.logs))
        self.assertTrue(h.saves)

    def test_recovery_clears_the_issue_and_is_logged(self):
        h = Harness()
        h.state["A"]["health_issue"] = page_health.NETWORK_ERROR
        h.state["B"]["hwnd"] = None
        h.tick()
        self.assertIsNone(h.state["A"]["health_issue"])
        self.assertTrue(any("recovered" in m for m in h.logs))

    def test_hung_window_is_flagged(self):
        h = Harness()
        h.state["B"]["hwnd"] = None
        h.page["hung"] = True
        h.tick(); h.tick()
        self.assertEqual(h.state["A"]["health_issue"], page_health.UNRESPONSIVE)

    def test_limit_text_on_an_open_window_is_reported_but_nothing_is_closed(self):
        h = Harness()
        h.state["B"]["hwnd"] = None
        h.page["hit"] = "Your usage limit resets at 5:50 PM."
        h.tick(); h.tick()
        state = h.state["A"]
        self.assertEqual(state["health_issue"], page_health.LIMIT_VISIBLE)
        self.assertIsNone(state["reopen_at"])          # no reset time scheduled
        self.assertEqual(state["hwnd"], 11)            # window still tracked and open
        self.assertTrue(any("Not closing it automatically" in m for m in h.logs))
        self.assertEqual({c[0] for c in h.calls}, {"scan"})   # only reads


class RecordAttentionTests(unittest.TestCase):
    def test_login_required_marks_inspected_but_not_clear(self):
        h = Harness()
        info = {"hwnd": None, "batch_complete": False, "reopen_at": None, "pending_reset_at": "x",
                "unverified_since": 1, "unreadable_first": 1, "unread_start": 1, "health_issue": None}
        health = page_health.Health(page_health.LOGIN_REQUIRED, "continue with google")
        h.ns["record_attention"]("P", info, 99, health, {"P": info})
        self.assertTrue(info["batch_complete"])
        self.assertEqual(info["health_issue"], "login_required")
        self.assertEqual(info["hwnd"], 99)
        self.assertIsNone(info["unverified_since"])
        self.assertTrue(any("NEEDS ATTENTION" in m for m in h.logs))
        self.assertEqual(h.events[-1][0], "page_health_attention")


if __name__ == "__main__":
    unittest.main()
