"""Phase 6: page-load verification as a pure state machine (no Windows code).

The caller feeds one observation per poll and gets a decision back. A page may
only be called "clear" after it was readable AND its content stayed identical for
`stable_reads_required` consecutive reads. Anything else is "waiting" or, after
the wait budget, "timeout" (= unverified). A timeout is never a clear result.

Slow connections: after `base_wait` seconds the wait is extended while the page
is still visibly progressing (its content changed within `progress_window`
seconds), up to `hard_cap` seconds. A frozen or blank page is not extended.
"""
from dataclasses import dataclass

WAITING = "waiting"
CLEAR = "clear"
LIMIT = "limit"
TIMEOUT = "timeout"
WINDOW_GONE = "window_gone"


@dataclass(frozen=True)
class LoadDecision:
    status: str
    reason: str = ""
    elapsed: float = 0.0
    slow: bool = False


class PageLoadVerifier:
    def __init__(self, stable_reads_required=2, base_wait=30.0,
                 progress_window=10.0, hard_cap=120.0):
        if stable_reads_required < 1:
            raise ValueError("stable_reads_required must be at least 1")
        self.stable_reads_required = stable_reads_required
        self.base_wait = base_wait
        self.progress_window = progress_window
        self.hard_cap = max(hard_cap, base_wait)
        self._started = None
        self._last_signature = None
        self._last_readable = False
        self._last_change_at = None
        self._streak = 0

    def observe(self, now, window_alive, hit, readable, signature, window_hung=False):
        if self._started is None:
            self._started = now
            self._last_change_at = now
        elapsed = now - self._started

        if not window_alive:
            return LoadDecision(WINDOW_GONE, "window_closed_or_missing", elapsed)
        if hit:
            return LoadDecision(LIMIT, "limit_text_found", elapsed)

        if window_hung:
            # A browser window that is not responding is never verified.
            self._streak = 0
            if elapsed >= self.hard_cap:
                return LoadDecision(TIMEOUT, "window_not_responding", elapsed)
            return LoadDecision(WAITING, "window_not_responding", elapsed)

        changed = signature != self._last_signature
        if readable and signature is not None and not changed:
            self._streak += 1
        else:
            self._streak = 0
        if changed or readable != self._last_readable:
            self._last_change_at = now
        self._last_signature = signature
        self._last_readable = readable

        if self._streak >= self.stable_reads_required:
            return LoadDecision(CLEAR, "readable_and_stable", elapsed, slow=elapsed > self.base_wait)

        if elapsed < self.base_wait:
            return LoadDecision(WAITING, "loading", elapsed)

        progressing = signature is not None and (now - self._last_change_at) < self.progress_window
        if progressing and elapsed < self.hard_cap:
            return LoadDecision(WAITING, "slow_loading_still_changing", elapsed, slow=True)

        if elapsed >= self.hard_cap and progressing:
            reason = "page_still_changing_at_wait_limit"
        elif not readable:
            reason = "page_not_readable"
        else:
            reason = "page_not_stable"
        return LoadDecision(TIMEOUT, reason, elapsed, slow=elapsed > self.base_wait)
