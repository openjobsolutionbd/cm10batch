"""Phase 14: crash detection and safe resume (no Windows code; the process checks are passed in).

A small `session.json` marker is written while the Toolkit runs and removed on a normal
stop (Ctrl+C or a requested shutdown). On the next start it tells us:

  running  - another Toolkit instance is alive: this one must NOT start (two instances would
             overwrite each other's state and could process the same profile twice)
  crashed  - the marker exists but its process is gone (crash, power loss, killed window)
  errored  - the previous run stopped itself after an unrecoverable error (marker says so)
  none     - first run, or the previous run stopped normally

`recover_interrupted_operations` repairs what a crash can leave half-done. It never restarts
the initial inspection: profiles that already finished stay finished.
"""
import json
import os
from dataclasses import dataclass, field


@dataclass
class SessionCheck:
    status: str
    pid: int = 0
    last_seen: str = ""
    started_at: str = ""
    error: str = ""


@dataclass
class RecoveryAction:
    profile: str
    kind: str
    detail: str = ""


@dataclass
class RecoverySummary:
    actions: list = field(default_factory=list)
    inspected: int = 0
    total: int = 0
    waiting_for_reset: int = 0
    pending: int = 0
    next_pending: str = ""


# ---------------- session marker ----------------

def _atomic_write(path, data):
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    os.replace(tmp, path)


def read_marker(path):
    """Return the marker dict, or None when missing or unreadable."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict) and isinstance(data.get("pid"), int):
            return data
    except (OSError, ValueError):
        pass
    return None


def write_marker(path, now, pid=None, started_at=None, error=None):
    pid = os.getpid() if pid is None else pid
    stamp = now.isoformat(timespec="seconds")
    _atomic_write(path, {"pid": pid, "started_at": started_at or stamp, "last_seen": stamp,
                         "error": error or ""})


def touch_marker(path, now):
    """Refresh `last_seen` (keeps the original start time). Never raises."""
    try:
        data = read_marker(path)
        if data and data.get("pid") == os.getpid():
            write_marker(path, now, pid=data["pid"], started_at=data.get("started_at"),
                         error=data.get("error"))
    except OSError:
        pass


def mark_error(path, now, message):
    """Record that this run stopped itself after an error (the marker stays on disk)."""
    try:
        data = read_marker(path) or {}
        write_marker(path, now, pid=os.getpid(), started_at=data.get("started_at"), error=message[:300])
    except OSError:
        pass


def clear_marker(path):
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass


def inspect_previous_session(path, is_toolkit_process):
    """Classify the previous session. `is_toolkit_process(pid)` must say whether that pid is a
    live process running this Toolkit (so a reused pid is not mistaken for it)."""
    data = read_marker(path)
    if data is None:
        return SessionCheck("none")
    base = dict(pid=data["pid"], last_seen=data.get("last_seen", ""),
                started_at=data.get("started_at", ""), error=data.get("error", ""))
    if data["pid"] != os.getpid() and is_toolkit_process(data["pid"]):
        return SessionCheck("running", **base)
    if base["error"]:
        return SessionCheck("errored", **base)
    return SessionCheck("crashed", **base)


# ---------------- state repair ----------------

def recover_interrupted_operations(state, plist):
    """Repair operations a crash can leave half-done. Mutates `state`; returns a summary.

    Call after the saved state was loaded and still-open windows were re-attached
    (`hwnd` set for windows that exist).

    * A limit was detected and its reset time saved (`pending_reset_at`) but the profile was
      never recorded as closed:
        - its window is gone  -> the close did happen; record `reopen_at` and finish it (the
          profile is NOT relaunched before its reset time);
        - its window is open  -> leave it; the normal inspection finds the limit again and closes it.
    * Everything else is left exactly as saved: finished profiles stay finished, so the
      initial inspection is never restarted and no profile is inspected twice.
    """
    summary = RecoverySummary(total=len(plist))
    for profile in plist:
        info = state[profile]
        pending_at = info.get("pending_reset_at")
        if pending_at is not None and not info.get("batch_complete", False):
            if info.get("hwnd") is None:
                info["reopen_at"] = pending_at
                info["pending_reset_at"] = None
                info["batch_complete"] = True
                info["backoff_until"] = None
                summary.actions.append(RecoveryAction(
                    profile, "limited_close_completed",
                    f"window already closed; reset time {pending_at:%Y-%m-%d %H:%M} kept"))
            else:
                summary.actions.append(RecoveryAction(
                    profile, "limited_window_still_open", "will be re-checked and closed normally"))
    for profile in plist:
        info = state[profile]
        if info.get("batch_complete", False):
            summary.inspected += 1
            if info.get("reopen_at") is not None and info.get("hwnd") is None:
                summary.waiting_for_reset += 1
        else:
            summary.pending += 1
            if not summary.next_pending:
                summary.next_pending = profile
    return summary
