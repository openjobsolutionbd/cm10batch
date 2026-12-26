"""End-to-end simulation of the sequential workflow using the REAL pure modules.

It mirrors the decision structure of the main loop (processing manager, scheduler_core,
retry_policy, resource_monitor.adaptive_sleep) against scripted profile outcomes on a fake
clock, and asserts the invariants the project requires. It does not run Chrome or the
Windows glue code in Chrome_Opener.py.
"""
import unittest
from datetime import datetime, timedelta

import retry_policy
from profile_manager import ProcessingManager
from resource_monitor import adaptive_sleep
from scheduler_core import due_reset_profiles, first_unverified_profile, seconds_until_next_event

START = datetime(2026, 12, 18, 8, 0, 0)
INSPECT_SECONDS = 20


def blank():
    return {"hwnd": None, "reopen_at": None, "fail_count": 0, "backoff_until": None,
            "batch_complete": False, "unverified_since": None, "pending_reset_at": None,
            "health_issue": None, "retry_attempts": {}}


class Simulation:
    def __init__(self, script):
        self.plist = list(script)
        self.script = {p: list(o) for p, o in script.items()}
        self.state = {p: blank() for p in self.plist}
        self.manager = ProcessingManager(self.plist, self.state)
        self.now = START
        self.events = []
        self.next_hwnd = 100

    # one iteration of the main loop
    def cycle(self):
        manager, state = self.manager, self.state
        target, initial = None, True
        if manager.current is not None:
            target = manager.current
            initial = not state[target]["batch_complete"]
        else:
            target = manager.next_initial(self.now)
            if target is None:
                unverified = first_unverified_profile(self.plist, state)
                if unverified is not None:
                    target, initial = unverified, False
                else:
                    due = due_reset_profiles(state, self.plist, set(), self.now)
                    if due:
                        target, initial = due[0][0], False
        if target is None:
            wait = adaptive_sleep(False, seconds_until_next_event(state, self.plist, self.now))
            self.now += timedelta(seconds=wait)
            return
        due_at = state[target]["reopen_at"]
        manager.begin(target, initial_pass=initial)
        outcome = self.inspect(target)
        manager.finish(target, outcome)
        self.events.append({"time": self.now, "profile": target, "initial": initial,
                            "outcome": outcome, "due_at": due_at})
        self.now += timedelta(seconds=INSPECT_SECONDS)

    def inspect(self, profile):
        info = self.state[profile]
        step = self.script[profile].pop(0) if self.script[profile] else "clear"
        kind = step[0] if isinstance(step, tuple) else step
        if kind == "clear":
            self.next_hwnd += 1
            info.update(hwnd=self.next_hwnd, batch_complete=True, reopen_at=None, unverified_since=None,
                        fail_count=0, backoff_until=None, retry_attempts={})
            return "clear"
        if kind == "limited":
            info.update(hwnd=None, batch_complete=True, reopen_at=self.now + timedelta(minutes=step[1]),
                        unverified_since=None, fail_count=0, backoff_until=None, retry_attempts={})
            return "limited"
        if kind == "unreadable":
            self.next_hwnd += 1
            info.update(hwnd=info["hwnd"] or self.next_hwnd, unverified_since=info["unverified_since"] or self.now)
            return "unverified"
        if kind == "launch_fail":
            attempts = info["retry_attempts"].get("launch_failed", 0) + 1
            info["retry_attempts"]["launch_failed"] = attempts
            decision = retry_policy.decide_retry("launch_failed", attempts)
            info.update(hwnd=None, backoff_until=self.now + timedelta(minutes=decision.minutes),
                        fail_count=info["fail_count"] + 1)
            if decision.parked:
                info["retry_attempts"]["launch_failed"] = 0
            return "failed"
        raise AssertionError(step)

    def run_until(self, end, max_cycles=100000):
        for _ in range(max_cycles):
            if self.now >= end:
                return
            self.cycle()
        raise AssertionError("simulation did not finish within the cycle budget")


def build_script(count=120):
    script = {}
    for i in range(count):
        name = f"Profile {i:03d}"
        if i == 4:
            script[name] = ["launch_fail"] * 200                      # permanently failing profile
        elif i == 3:
            script[name] = ["launch_fail", "launch_fail", "launch_fail", "clear"]
        elif i % 5 == 0:
            script[name] = [("limited", 120), "clear"]                # limited, clear after its reset
        elif i % 7 == 0:
            script[name] = ["unreadable", "unreadable", "clear"]
        else:
            script[name] = ["clear"]
    return script


class SequentialWorkflowSimulation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim = Simulation(build_script())
        cls.sim.run_until(START + timedelta(hours=30))
        cls.events = cls.sim.events

    def by_profile(self, name):
        return [e for e in self.events if e["profile"] == name]

    def test_no_switch_away_from_an_unverified_profile(self):
        for first, second in zip(self.events, self.events[1:]):
            if first["outcome"] == "unverified":
                self.assertEqual(second["profile"], first["profile"],
                                 f"left {first['profile']} while it was still unverified")

    def test_initial_pass_completes_each_profile_at_most_once(self):
        for name in self.sim.plist:
            completed = [e for e in self.by_profile(name)
                         if e["initial"] and e["outcome"] in ("clear", "limited")]
            self.assertLessEqual(len(completed), 1, name)

    def test_every_healthy_profile_finished_its_initial_pass_without_a_profile_count_limit(self):
        finished = {e["profile"] for e in self.events if e["initial"] and e["outcome"] in ("clear", "limited")}
        self.assertEqual(finished, set(self.sim.plist) - {"Profile 004"})
        self.assertEqual(len(self.sim.plist), 120)

    def test_clear_profiles_are_never_inspected_again(self):
        for name in self.sim.plist:
            events = self.by_profile(name)
            if name in ("Profile 004",) or not events:
                continue
            first_clear = next((i for i, e in enumerate(events) if e["outcome"] == "clear"), None)
            if first_clear is not None:
                self.assertEqual(events[first_clear + 1:], [], f"{name} was inspected after being clear")

    def test_limited_profiles_reopen_only_after_their_reset_time_and_only_once(self):
        limited = [f"Profile {i:03d}" for i in range(120) if i % 5 == 0 and i not in (3, 4)]
        for name in limited:
            events = self.by_profile(name)
            self.assertEqual([e["outcome"] for e in events], ["limited", "clear"], name)
            reopen = events[1]
            self.assertFalse(reopen["initial"])
            self.assertGreaterEqual(reopen["time"], reopen["due_at"], name)

    def test_reopens_are_individual_never_parallel(self):
        times = [e["time"] for e in self.events]
        self.assertEqual(times, sorted(times))
        self.assertEqual(len(times), len(set(times)))                  # one inspection per moment

    def test_unreadable_profiles_were_retried_until_verified(self):
        for i in range(120):
            if i % 7 == 0 and i % 5 != 0:
                outcomes = [e["outcome"] for e in self.by_profile(f"Profile {i:03d}")]
                self.assertEqual(outcomes, ["unverified", "unverified", "clear"])

    def test_a_failing_profile_does_not_block_the_profiles_after_it(self):
        events = self.events
        first_failure = next(i for i, e in enumerate(events) if e["profile"] == "Profile 003" and e["outcome"] == "failed")
        later_profiles = {e["profile"] for e in events[first_failure + 1:first_failure + 6]}
        self.assertIn("Profile 005", later_profiles)
        last_initial = max(e["time"] for e in events if e["initial"] and e["profile"] not in ("Profile 003", "Profile 004"))
        self.assertLess(last_initial, START + timedelta(hours=1))      # the whole queue took < 1 hour

    def test_failing_profile_backs_off_then_is_parked_not_retried_forever(self):
        attempts = [e["time"] for e in self.by_profile("Profile 004")]
        gaps = [(b - a).total_seconds() / 60 for a, b in zip(attempts, attempts[1:])]
        self.assertGreaterEqual(len(gaps), 12)                           # several full rounds happened
        for index, gap in enumerate(gaps):
            position = index % 6                                         # 6 attempts per round
            minimum = (5, 10, 20, 40, 60, 359)[position]                 # then a 6-hour pause
            self.assertGreaterEqual(gap, minimum, f"gap {index}: {gap} min")
        # 30 simulated hours: bounded by backoff + parking (4 rounds of 6), not one attempt per minute.
        self.assertLessEqual(len(attempts), 25)

    def test_profile_that_fails_then_recovers_is_inspected_once_successfully(self):
        outcomes = [e["outcome"] for e in self.by_profile("Profile 003")]
        self.assertEqual(outcomes, ["failed", "failed", "failed", "clear"])

    def test_idle_time_is_spent_sleeping_not_polling(self):
        # 30 simulated hours with ~190 inspections: far fewer cycles than polling every 0.35 s would need.
        self.assertLess(len(self.events), 400)


class SmallScenarios(unittest.TestCase):
    def test_everything_clear_ends_with_no_further_launches(self):
        sim = Simulation({f"P{i}": ["clear"] for i in range(10)})
        sim.run_until(START + timedelta(hours=5))
        self.assertEqual(len(sim.events), 10)
        self.assertTrue(sim.manager.initial_pass_done())

    def test_resume_after_restart_does_not_restart_the_initial_pass(self):
        sim = Simulation({f"P{i}": ["clear"] for i in range(6)})
        for _ in range(3):
            sim.cycle()
        # "Restart": new manager over the same persisted state.
        sim.manager = ProcessingManager(sim.plist, sim.state)
        sim.run_until(START + timedelta(hours=1))
        inspected = [e["profile"] for e in sim.events]
        self.assertEqual(inspected, [f"P{i}" for i in range(6)])         # each once, in order, no repeats


if __name__ == "__main__":
    unittest.main()
