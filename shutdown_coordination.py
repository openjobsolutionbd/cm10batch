"""Phase 15: safe-shutdown coordination between the shutdown script and a running Toolkit.

Correct order for a computer shutdown:
  1. ask the running Toolkit to stop  (it saves state and exits; it does NOT touch Chrome)
  2. close Chrome windows normally    (so nothing can relaunch them or race a state write)
  3. clean old temporary files
  4. ask Windows for a normal shutdown (never forced)

The request is a small file the Toolkit polls; nothing is signalled or killed. If the Toolkit
does not stop in time, the shutdown is cancelled and the request is withdrawn.
"""
import json
import os
import time
from datetime import datetime

import crash_recovery


def request_stop(path, now=None, requester="shutdown script"):
    now = now or datetime.now()
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump({"requested_at": now.isoformat(timespec="seconds"), "requester": requester}, handle)
    os.replace(tmp, path)


def read_request(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}            # exists but unreadable: still a request


def stop_requested(path):
    return read_request(path) is not None


def clear_request(path):
    try:
        path.unlink()
    except OSError:
        pass


def is_toolkit_process(pid, psutil_module):
    """True when `pid` is a live process running Chrome_Opener.py (not a reused pid)."""
    try:
        cmdline = psutil_module.Process(pid).cmdline()
    except Exception:
        return False
    return any(os.path.basename(part).lower() == "chrome_opener.py" for part in cmdline)


def running_toolkit_pid(session_path, is_toolkit):
    """The pid of a running Toolkit according to its session marker, or None."""
    data = crash_recovery.read_marker(session_path)
    if data and data["pid"] != os.getpid() and is_toolkit(data["pid"]):
        return data["pid"]
    return None


def wait_for_exit(pid, is_alive, timeout, poll=1.0, sleep=time.sleep, clock=time.time):
    """Wait until `pid` is gone. Returns True if it exited within `timeout` seconds."""
    deadline = clock() + timeout
    while clock() < deadline:
        if not is_alive(pid):
            return True
        sleep(poll)
    return not is_alive(pid)
