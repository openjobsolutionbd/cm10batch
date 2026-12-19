"""Phase 13: resource monitoring decisions (pure; sampling itself happens in Chrome_Opener.py).

The Toolkit only OBSERVES and REPORTS. It never terminates, suspends or restarts any
process. Findings are produced from sustained patterns (not single spikes) so a short
burst of activity does not cause noise, and each finding is reported once, repeated at
most every 30 minutes while it persists, and reported again when it clears.

`adaptive_sleep` removes needless background work: when a cycle did nothing and nothing
is due soon, the main loop sleeps longer (up to a few seconds) instead of polling every
0.35 seconds.
"""
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class ResourceSample:
    cpu: float              # system CPU %
    ram: float              # system RAM %
    own_rss_mb: float       # this Toolkit process
    own_cpu: float          # this Toolkit process CPU % (of one core)
    chrome_rss_mb: float    # all target Chrome processes together


@dataclass(frozen=True)
class Thresholds:
    cpu_percent: float = 90.0
    cpu_samples: int = 10           # consecutive samples (10 x 30 s = 5 minutes)
    ram_percent: float = 92.0
    ram_samples: int = 4
    own_rss_mb: float = 500.0
    own_growth_mb: float = 200.0    # growth across the window
    own_cpu_percent: float = 30.0   # the Toolkit should be mostly idle
    own_cpu_samples: int = 10
    chrome_growth_mb: float = 3000.0
    window_samples: int = 20        # needed before growth is judged


class ResourceMonitor:
    def __init__(self, thresholds=None, history=40):
        self.t = thresholds or Thresholds()
        self.samples = deque(maxlen=max(history, self.t.window_samples, self.t.cpu_samples,
                                        self.t.own_cpu_samples, self.t.ram_samples))

    def add(self, sample):
        self.samples.append(sample)

    def _last(self, n):
        items = list(self.samples)
        return items[-n:] if len(items) >= n else None

    def findings(self):
        """Return {key: message} for conditions that are abnormal right now."""
        t, out = self.t, {}
        window = self._last(t.cpu_samples)
        if window and all(s.cpu > t.cpu_percent for s in window):
            out["system_cpu"] = f"system CPU above {t.cpu_percent:.0f}% for {t.cpu_samples} consecutive samples"
        window = self._last(t.ram_samples)
        if window and all(s.ram > t.ram_percent for s in window):
            out["system_ram"] = f"system RAM above {t.ram_percent:.0f}% for {t.ram_samples} consecutive samples"
        latest = self.samples[-1] if self.samples else None
        if latest and latest.own_rss_mb > t.own_rss_mb:
            out["toolkit_memory"] = f"Toolkit memory is {latest.own_rss_mb:.0f} MB (limit {t.own_rss_mb:.0f} MB)"
        window = self._last(t.window_samples)
        if window:
            grew = window[-1].own_rss_mb - window[0].own_rss_mb
            if grew > t.own_growth_mb:
                out["toolkit_memory_growth"] = f"Toolkit memory grew {grew:.0f} MB over {t.window_samples} samples (possible leak)"
            chrome_grew = window[-1].chrome_rss_mb - window[0].chrome_rss_mb
            if chrome_grew > t.chrome_growth_mb:
                out["chrome_memory_growth"] = f"Chrome memory grew {chrome_grew:.0f} MB over {t.window_samples} samples"
        window = self._last(t.own_cpu_samples)
        if window and all(s.own_cpu > t.own_cpu_percent for s in window):
            out["toolkit_cpu"] = (f"Toolkit CPU above {t.own_cpu_percent:.0f}% for {t.own_cpu_samples} consecutive "
                                  "samples (it should be mostly idle)")
        return out


class FindingReporter:
    """Turns the current findings into 'report now' and 'recovered' messages."""

    def __init__(self, repeat_seconds=1800):
        self.repeat_seconds = repeat_seconds
        self._reported = {}      # key -> time of last report

    def update(self, findings, now):
        report = []
        for key, message in findings.items():
            last = self._reported.get(key)
            if last is None or now - last >= self.repeat_seconds:
                self._reported[key] = now
                report.append((key, message))
        recovered = [key for key in list(self._reported) if key not in findings]
        for key in recovered:
            del self._reported[key]
        return report, recovered


def adaptive_sleep(did_work, seconds_until_next_event, base=0.35, idle_max=5.0, idle_min=1.0):
    """Seconds to sleep before the next cycle.

    After a cycle that did work: the base interval. After an idle cycle: sleep between
    `idle_min` and `idle_max` seconds, aiming for the next scheduled event."""
    if did_work:
        return base
    if seconds_until_next_event is None:
        return idle_max
    return max(idle_min, min(idle_max, seconds_until_next_event))
