"""Phase 5: processing manager for the complete detected profile list.

Pure Python (no Windows code). It does not launch or close anything. It
 - derives a human-readable status for every profile from the persisted state,
 - enforces the one-profile-at-a-time rule (a second profile cannot begin while
   another one is in progress or still unverified),
 - refuses to inspect a profile twice during the initial pass, and
 - reports processed / pending counts.

The `state` dict (the same one persisted in profile_state.json) stays the single
source of truth; the manager only reads it and tracks which profile is current.
"""
from scheduler_core import initial_pass_complete, next_pending_profile

# Statuses (derived, never persisted)
PENDING = "pending"            # initial inspection not done, not open
BACKOFF = "backoff"            # launch failed recently; skipped until its backoff ends
INSPECTING = "inspecting"      # window open, initial inspection not yet complete
UNVERIFIED = "unverified"      # window open but its page has not been verified readable
CLOSING = "closing"            # limit found, reset time saved, window not closed yet
CLEAR = "clear"                # inspected, no limit; window stays open
LIMITED = "limited"            # inspected, limit found; waiting for its saved reset time
REOPENED = "reopened"          # reopened after a reset time; being re-verified
ATTENTION = "attention"        # readable but unusable until a person acts (health_issue set)

TERMINAL_OUTCOMES = {"clear", "limited", "failed", "waiting", "blocked", "attention"}
CONTINUING_OUTCOMES = {"unverified"}


class ProcessingError(RuntimeError):
    """Raised when starting a profile would break the sequential workflow."""


def derive_status(info, now):
    complete = bool(info.get("batch_complete", False))
    has_window = info.get("hwnd") is not None
    if complete:
        if has_window and info.get("reopen_at") is not None:
            return REOPENED
        if info.get("reopen_at") is not None:
            return LIMITED
        if info.get("health_issue"):
            return ATTENTION
        return CLEAR
    if info.get("pending_reset_at") is not None and has_window:
        return CLOSING
    if has_window:
        return UNVERIFIED if info.get("unverified_since") is not None else INSPECTING
    backoff = info.get("backoff_until")
    if backoff is not None and now < backoff:
        return BACKOFF
    return PENDING


class ProcessingManager:
    def __init__(self, plist, state):
        self.plist = list(plist)
        self.state = state
        self.current = None          # profile currently being processed (or unverified)

    # ---- queries ----
    def status(self, profile, now):
        return derive_status(self.state[profile], now)

    def statuses(self, now):
        return {p: self.status(p, now) for p in self.plist}

    def summary(self, now):
        counts = {}
        for status in self.statuses(now).values():
            counts[status] = counts.get(status, 0) + 1
        inspected = sum(1 for p in self.plist if self.state[p].get("batch_complete", False))
        return {"detected": len(self.plist), "inspected": inspected,
                "pending": len(self.plist) - inspected, "by_status": counts,
                "current": self.current}

    def processed_profiles(self):
        return [p for p in self.plist if self.state[p].get("batch_complete", False)]

    def pending_profiles(self):
        return [p for p in self.plist if not self.state[p].get("batch_complete", False)]

    def initial_pass_done(self):
        return initial_pass_complete(self.plist, self.state)

    def next_initial(self, now):
        """The profile the initial pass should handle next, or None.

        Profiles in launch backoff are skipped for now (they stay pending and are
        retried when their backoff ends); an unverified open profile is always first."""
        return next_pending_profile(self.plist, self.state, now)

    # ---- guarded transitions ----
    def begin(self, profile, initial_pass=True):
        if profile not in self.state:
            raise ProcessingError(f"unknown profile {profile!r}")
        if self.current is not None and self.current != profile:
            raise ProcessingError(
                f"{self.current!r} is still being processed; {profile!r} must wait")
        info = self.state[profile]
        if initial_pass and info.get("batch_complete", False):
            raise ProcessingError(f"{profile!r} was already inspected in the initial pass")
        self.current = profile

    def finish(self, profile, outcome):
        if self.current != profile:
            raise ProcessingError(f"{profile!r} is not the profile being processed")
        if outcome in CONTINUING_OUTCOMES:
            return                      # stays current: the same profile is retried
        if outcome not in TERMINAL_OUTCOMES:
            outcome = "failed"
        self.current = None
