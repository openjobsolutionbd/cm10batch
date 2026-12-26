import unittest
from datetime import datetime, timedelta

from resource_monitor import (FindingReporter, ResourceMonitor, ResourceSample, Thresholds, adaptive_sleep)
from scheduler_core import due_reset_profiles, seconds_until_next_event


def sample(cpu=10.0, ram=40.0, own=80.0, own_cpu=1.0, chrome=2000.0):
    return ResourceSample(cpu=cpu, ram=ram, own_rss_mb=own, own_cpu=own_cpu, chrome_rss_mb=chrome)


def feed(monitor, items):
    for item in items:
        monitor.add(item)
    return monitor.findings()


class FindingsTests(unittest.TestCase):
    def test_normal_load_has_no_findings(self):
        self.assertEqual(feed(ResourceMonitor(), [sample()] * 30), {})

    def test_short_cpu_spike_is_ignored_but_sustained_cpu_is_reported(self):
        m = ResourceMonitor()
        self.assertEqual(feed(m, [sample()] * 5 + [sample(cpu=99)] * 3 + [sample()] * 5), {})
        self.assertIn("system_cpu", feed(ResourceMonitor(), [sample(cpu=95)] * 10))

    def test_sustained_ram_pressure(self):
        self.assertIn("system_ram", feed(ResourceMonitor(), [sample(ram=95)] * 4))
        self.assertNotIn("system_ram", feed(ResourceMonitor(), [sample(ram=95)] * 3))

    def test_toolkit_memory_absolute_and_growth(self):
        self.assertIn("toolkit_memory", feed(ResourceMonitor(), [sample(own=650)]))
        growing = [sample(own=100 + i * 15) for i in range(20)]      # +285 MB over the window
        self.assertIn("toolkit_memory_growth", feed(ResourceMonitor(), growing))
        stable = [sample(own=100 + (i % 3)) for i in range(40)]
        self.assertEqual(feed(ResourceMonitor(), stable), {})

    def test_busy_toolkit_cpu(self):
        self.assertIn("toolkit_cpu", feed(ResourceMonitor(), [sample(own_cpu=45)] * 10))

    def test_chrome_memory_growth_needs_a_full_window(self):
        grew = [sample(chrome=2000 + i * 200) for i in range(20)]     # +3800 MB
        self.assertIn("chrome_memory_growth", feed(ResourceMonitor(), grew))
        self.assertNotIn("chrome_memory_growth", feed(ResourceMonitor(), grew[:10]))

    def test_thresholds_are_configurable(self):
        m = ResourceMonitor(Thresholds(ram_percent=50, ram_samples=2))
        self.assertIn("system_ram", feed(m, [sample(ram=60)] * 2))

    def test_history_is_bounded(self):
        m = ResourceMonitor(history=5)
        feed(m, [sample()] * 500)
        self.assertLessEqual(len(m.samples), 40)


class ReporterTests(unittest.TestCase):
    def test_reports_once_then_every_30_minutes_then_recovers(self):
        r = FindingReporter(repeat_seconds=1800)
        findings = {"system_cpu": "busy"}
        self.assertEqual(r.update(findings, 0)[0], [("system_cpu", "busy")])
        self.assertEqual(r.update(findings, 60)[0], [])
        self.assertEqual(r.update(findings, 1801)[0], [("system_cpu", "busy")])
        report, recovered = r.update({}, 1900)
        self.assertEqual((report, recovered), ([], ["system_cpu"]))
        self.assertEqual(r.update(findings, 1950)[0], [("system_cpu", "busy")])   # a new episode is reported again


class AdaptiveSleepTests(unittest.TestCase):
    def test_busy_cycle_uses_the_base_interval(self):
        self.assertEqual(adaptive_sleep(True, 100, base=0.35), 0.35)

    def test_idle_cycle_sleeps_longer_but_not_past_the_next_event(self):
        self.assertEqual(adaptive_sleep(False, None), 5.0)
        self.assertEqual(adaptive_sleep(False, 100), 5.0)
        self.assertEqual(adaptive_sleep(False, 2.5), 2.5)
        self.assertEqual(adaptive_sleep(False, 0.0), 1.0)       # overdue but blocked: do not spin
        self.assertEqual(adaptive_sleep(False, 0.2), 1.0)


def info(**kw):
    base = {"hwnd": None, "reopen_at": None, "backoff_until": None}
    base.update(kw)
    return base


class SchedulerHelpersTests(unittest.TestCase):
    NOW = datetime(2026, 12, 18, 12, 0, 0)

    def test_process_scan_is_skipped_when_nothing_is_due(self):
        calls = []
        state = {"A": info(reopen_at=self.NOW + timedelta(hours=1)), "B": info()}
        self.assertEqual(due_reset_profiles(state, ["A", "B"], lambda: calls.append(1) or set(), self.NOW), [])
        self.assertEqual(calls, [])

    def test_process_scan_runs_once_when_something_is_due(self):
        calls = []
        past = self.NOW - timedelta(minutes=1)
        state = {"A": info(reopen_at=past), "B": info(reopen_at=past)}
        due = due_reset_profiles(state, ["A", "B"], lambda: calls.append(1) or {"A"}, self.NOW)
        self.assertEqual(due, [("B", 1)])
        self.assertEqual(len(calls), 1)

    def test_plain_set_is_still_accepted(self):
        past = self.NOW - timedelta(minutes=1)
        self.assertEqual(due_reset_profiles({"A": info(reopen_at=past)}, ["A"], set(), self.NOW), [("A", 0)])

    def test_seconds_until_next_event(self):
        state = {"A": info(reopen_at=self.NOW + timedelta(seconds=90)),
                 "B": info(backoff_until=self.NOW + timedelta(seconds=30)),
                 "C": info(hwnd=5, close_retry_at=self.NOW + timedelta(seconds=10)),
                 "D": info(hwnd=6, chat_scan_completed=True, next_chat_scan_at=self.NOW + timedelta(seconds=1))}
        self.assertEqual(seconds_until_next_event(state, list(state), self.NOW), 10.0)
        self.assertIsNone(seconds_until_next_event({"A": info()}, ["A"], self.NOW))
        overdue = {"A": info(reopen_at=self.NOW - timedelta(seconds=50))}
        self.assertEqual(seconds_until_next_event(overdue, ["A"], self.NOW), 0.0)


if __name__ == "__main__":
    unittest.main()
