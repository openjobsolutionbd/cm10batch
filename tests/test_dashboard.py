import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import dashboard

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 18, 14, 0, 0)


def info(**kw):
    base = {"hwnd": None, "reopen_at": None, "fail_count": 0, "backoff_until": None,
            "batch_complete": False, "unverified_since": None, "pending_reset_at": None,
            "health_issue": None, "chat_scan_completed": False}
    base.update(kw)
    return base


def sample_state():
    plist = ["Default", "Profile 1", "Profile 2", "Profile 3", "Profile 4", "Profile 5"]
    state = {
        "Default": info(batch_complete=True, hwnd=1, chat_scan_completed=True),                  # clear + open
        "Profile 1": info(batch_complete=True, reopen_at=NOW + timedelta(hours=2, minutes=5)),   # limited
        "Profile 2": info(hwnd=2, pending_reset_at=NOW + timedelta(hours=3)),                    # closing
        "Profile 3": info(fail_count=2, backoff_until=NOW + timedelta(minutes=20)),              # failed/backoff
        "Profile 4": info(batch_complete=True, hwnd=4, health_issue="login_required"),           # attention
        "Profile 5": info(),                                                                      # pending
    }
    return plist, state


def snapshot():
    plist, state = sample_state()
    return dashboard.build_snapshot(plist, state, NOW, "1.13.0", NOW - timedelta(hours=1), "running",
                                    current="Profile 2", resources="CPU=10%, RAM=40%", pid=1234,
                                    next_event_in=42)


class SnapshotTests(unittest.TestCase):
    def test_summary_counts(self):
        s = snapshot()["summary"]
        self.assertEqual((s["detected"], s["open"], s["inspected"], s["pending"]), (6, 3, 3, 3))
        self.assertEqual((s["limited"], s["attention"]), (1, 1))

    def test_every_profile_has_status_and_times(self):
        by_name = {p["name"]: p for p in snapshot()["profiles"]}
        self.assertEqual(by_name["Default"]["status"], "clear")
        self.assertEqual(by_name["Profile 1"]["status"], "limited")
        self.assertEqual(by_name["Profile 1"]["reopen_at"], "2026-12-18T16:05:00")
        self.assertEqual(by_name["Profile 2"]["status"], "closing")
        self.assertEqual(by_name["Profile 3"]["status"], "backoff")
        self.assertEqual(by_name["Profile 4"]["status"], "attention")
        self.assertEqual(by_name["Profile 5"]["status"], "pending")

    def test_pending_and_failed_operations_are_listed_clear_profiles_are_not(self):
        ops = {o["profile"]: o["kind"] for o in snapshot()["operations"]}
        self.assertEqual(set(ops), {"Profile 2", "Profile 3", "Profile 4", "Profile 5"})
        self.assertIn("closing", ops["Profile 2"])
        self.assertIn("failed", ops["Profile 3"])
        self.assertIn("login_required", ops["Profile 4"])

    def test_snapshot_is_plain_json_and_holds_no_page_text(self):
        text = json.dumps(snapshot())
        self.assertNotIn("usage limit", text.lower())
        json.loads(text)

    def test_next_event_and_current_profile_are_reported(self):
        snap = snapshot()
        self.assertEqual(snap["next_event_in_seconds"], 42)
        self.assertEqual(snap["current_profile"], "Profile 2")


class RenderTests(unittest.TestCase):
    def test_render_shows_the_required_information(self):
        text = dashboard.render(snapshot(), NOW)
        for expected in ("status: RUNNING", "Detected 6", "open 3", "inspected 3", "limited (waiting for reset) 1",
                         "Default", "Profile 1", "reset 12-18 16:05 (in 2h 05m)", "Profile 3", "retry",
                         "2 failure(s)", "login_required", "Pending / failed operations:",
                         "Current profile: Profile 2", "CPU=10%", "close pending"):
            self.assertIn(expected, text)

    def test_columns_never_run_into_each_other(self):
        text = dashboard.render(snapshot(), NOW)
        line = next(l for l in text.splitlines() if l.startswith("Profile 2"))
        self.assertIn("(in 3h 00m)  ", line)
        self.assertNotIn("(in 3h 00m)close", line)

    def test_snapshot_age_zero_is_not_shown_as_in_the_future(self):
        self.assertIn("(0s ago)", dashboard.render(snapshot(), NOW))

    def test_render_is_ascii_and_fits_a_normal_console(self):
        text = dashboard.render(snapshot(), NOW)
        text.encode("ascii")
        self.assertLessEqual(max(len(line) for line in text.splitlines()), 130)

    def test_stale_snapshot_is_flagged(self):
        text = dashboard.render(snapshot(), NOW + timedelta(minutes=5))
        self.assertIn("STALE", text)
        self.assertIn("NOT RESPONDING / NOT RUNNING", text)

    def test_a_cleanly_stopped_toolkit_is_not_called_not_responding(self):
        snap = snapshot()
        snap["app_status"] = "stopped"
        text = dashboard.render(snap, NOW + timedelta(minutes=5), toolkit_alive=None)
        self.assertIn("status: STOPPED", text)

    def test_dead_process_overrides_a_fresh_looking_snapshot(self):
        self.assertIn("NOT RESPONDING", dashboard.render(snapshot(), NOW, toolkit_alive=False))

    def test_no_operations_message(self):
        plist = ["A"]
        snap = dashboard.build_snapshot(plist, {"A": info(batch_complete=True, hwnd=1, chat_scan_completed=True)},
                                        NOW, "x", NOW, "idle")
        self.assertIn("Pending / failed operations: none", dashboard.render(snap, NOW))

    def test_many_profiles_are_all_listed(self):
        plist = [f"Profile {i}" for i in range(120)]
        state = {p: info(batch_complete=True) for p in plist}
        text = dashboard.render(dashboard.build_snapshot(plist, state, NOW, "x", NOW, "idle"), NOW)
        self.assertEqual(sum(1 for line in text.splitlines() if line.startswith("Profile ") and " clear " in line), 120)


class FileTests(unittest.TestCase):
    def test_atomic_write_and_read_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "status.json"
            dashboard.write_snapshot(path, snapshot())
            self.assertEqual(dashboard.read_snapshot(path)["summary"]["detected"], 6)
            self.assertEqual([p.name for p in Path(d).iterdir()], ["status.json"])

    def test_missing_or_corrupt_status_is_handled(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "status.json"
            self.assertIsNone(dashboard.read_snapshot(path))
            path.write_text("{broken", encoding="utf-8")
            self.assertIsNone(dashboard.read_snapshot(path))


class ViewerScriptTests(unittest.TestCase):
    """Runs the real Chrome_Opener_Dashboard.py as a separate process."""

    def run_viewer(self, folder):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        return subprocess.run([sys.executable, "Chrome_Opener_Dashboard.py"], cwd=folder, env=env,
                              capture_output=True, text=True, timeout=60)

    def make_folder(self, d):
        for name in ("Chrome_Opener_Dashboard.py", "dashboard.py", "profile_manager.py", "scheduler_core.py",
                     "crash_recovery.py", "shutdown_coordination.py"):
            shutil.copy(ROOT / name, d)

    def test_prints_a_message_when_there_is_no_status_yet(self):
        with tempfile.TemporaryDirectory() as d:
            self.make_folder(d)
            result = self.run_viewer(d)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("No status yet", result.stdout)

    def test_prints_the_table_from_a_status_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.make_folder(d)
            snap = snapshot()
            snap["updated_at"] = datetime.now().isoformat(timespec="seconds")
            (Path(d) / "status.json").write_text(json.dumps(snap), encoding="utf-8")
            result = self.run_viewer(d)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Profile 3", result.stdout)
            self.assertIn("Pending / failed operations:", result.stdout)

    def test_viewer_is_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            self.make_folder(d)
            (Path(d) / "status.json").write_text(json.dumps(snapshot()), encoding="utf-8")
            before = sorted((p.name, p.stat().st_mtime_ns) for p in Path(d).iterdir() if p.name == "status.json")
            self.run_viewer(d)
            after = sorted((p.name, p.stat().st_mtime_ns) for p in Path(d).iterdir() if p.name == "status.json")
            self.assertEqual(before, after)


class WriteStatusWiringTests(unittest.TestCase):
    def test_write_status_is_throttled_and_swallows_errors(self):
        source = (ROOT / "Chrome_Opener.py").read_text(encoding="utf-8")
        node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "write_status")
        written = []
        clock = {"t": 1000.0}

        class FakeDashboard:
            @staticmethod
            def build_snapshot(*a, **k):
                return {"x": 1}

            @staticmethod
            def write_snapshot(path, snap):
                written.append(snap)

        class Manager:
            current = None

        ns = {"time": type("T", (), {"time": staticmethod(lambda: clock["t"])}), "datetime": datetime,
              "dashboard": FakeDashboard, "plist": [], "state": {}, "_read_version": lambda: "1",
              "SESSION_STARTED": NOW, "manager": Manager, "_last_resource_summary": "", "os": os,
              "seconds_until_next_event": lambda *a: None, "STATUS_FILE": "s", "_last_status_write": 0.0,
              "STATUS_WRITE_INTERVAL_SECONDS": 5}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "Chrome_Opener.py", "exec"), ns)
        ns["write_status"]("idle")
        ns["write_status"]("idle")                    # within 5 s: skipped
        clock["t"] += 6
        ns["write_status"]("idle")
        ns["write_status"]("stopped", force=True)     # forced
        self.assertEqual(len(written), 3)
        FakeDashboard.write_snapshot = staticmethod(lambda p, s: 1 / 0)
        ns["write_status"]("idle", force=True)        # must not raise


if __name__ == "__main__":
    unittest.main()
