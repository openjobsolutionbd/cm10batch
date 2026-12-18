"""Platform-independent scheduling decisions for the sequential profile workflow.

These helpers contain no Windows, Chrome or UI-automation code, so they can be
unit-tested anywhere. They never launch anything: they only decide which profile
is next. The caller is responsible for acting on the decision one profile at a time.
"""


def next_pending_profile(plist, state):
    """Return the earliest profile whose one-time initial inspection is not complete.

    `batch_complete` is the legacy field name; it now means "initial inspection done".
    Returns None when the initial pass is finished.
    """
    for profile in plist:
        if not state[profile].get("batch_complete", False):
            return profile
    return None


def first_unverified_profile(plist, state):
    """Return the first open profile whose page could not be verified yet, or None."""
    for profile in plist:
        info = state[profile]
        if info.get("hwnd") is not None and info.get("unverified_since") is not None:
            return profile
    return None


def due_reset_profiles(state, plist, running_profiles, now):
    """Only profiles with a persisted reset time may reopen after the first pass.

    Returns a list of (profile, index) in stable profile order. Profiles that are
    already open, not yet due, in backoff, or already running are skipped. Clear
    profiles (no `reopen_at`) are never returned.
    """
    due = []
    for idx, profile in enumerate(plist):
        info = state[profile]
        if info["hwnd"] is not None or info["reopen_at"] is None:
            continue
        if now < info["reopen_at"]:
            continue
        if info["backoff_until"] is not None and now < info["backoff_until"]:
            continue
        if profile in running_profiles:
            continue
        due.append((profile, idx))
    return due
