"""Platform-independent scheduling decisions for the sequential profile workflow.

These helpers contain no Windows, Chrome or UI-automation code, so they can be
unit-tested anywhere. They never launch anything: they only decide which profile
is next. The caller is responsible for acting on the decision one profile at a time.
"""


def next_pending_profile(plist, state, now=None):
    """Return the earliest profile whose one-time initial inspection is not complete.

    `batch_complete` is the legacy field name; it now means "initial inspection done".
    When `now` is given, a profile with no window whose launch recently failed
    (`backoff_until` in the future) is skipped for now, so one failing profile cannot
    block every other profile; it is picked up again when its backoff ends.
    Returns None when nothing can be started right now.
    """
    for profile in plist:
        info = state[profile]
        if info.get("batch_complete", False):
            continue
        if now is not None and info.get("hwnd") is None:
            backoff = info.get("backoff_until")
            if backoff is not None and now < backoff:
                continue
        return profile
    return None


def initial_pass_complete(plist, state):
    """True when every detected profile has completed its one-time initial inspection."""
    return all(state[p].get("batch_complete", False) for p in plist)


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

    `running_profiles` may be a set or a zero-argument function returning a set. A
    function is called only if at least one profile is otherwise due, so the (costly)
    process scan is skipped on the many cycles where nothing is due.
    """
    due = []
    running = None
    for idx, profile in enumerate(plist):
        info = state[profile]
        if info["hwnd"] is not None or info["reopen_at"] is None:
            continue
        if now < info["reopen_at"]:
            continue
        if info["backoff_until"] is not None and now < info["backoff_until"]:
            continue
        if running is None:
            running = running_profiles() if callable(running_profiles) else running_profiles
        if profile in running:
            continue
        due.append((profile, idx))
    return due


def seconds_until_next_event(state, plist, now):
    """Seconds until the nearest scheduled time (reopen, backoff end, close retry, chat-scan
    retry), or None when nothing is scheduled. Used only to decide how long an idle loop may sleep."""
    best = None
    for profile in plist:
        info = state[profile]
        candidates = []
        if info.get("hwnd") is None:
            candidates += [info.get("reopen_at"), info.get("backoff_until")]
        else:
            candidates += [info.get("close_retry_at")]
            if not info.get("chat_scan_completed", False):
                candidates.append(info.get("next_chat_scan_at"))
        for moment in candidates:
            if moment is None:
                continue
            delta = (moment - now).total_seconds()
            delta = max(delta, 0.0)
            best = delta if best is None else min(best, delta)
    return best
