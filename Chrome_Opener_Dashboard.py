"""Read-only status view for the Chrome Opener Toolkit.

Run:  py Chrome_Opener_Dashboard.py            (print once)
      py Chrome_Opener_Dashboard.py --watch    (refresh every 3 seconds, Ctrl+C to leave)

It only reads status.json (written by the Toolkit) and never changes anything.
"""
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import dashboard

SCRIPT_DIR = Path(__file__).resolve().parent
STATUS_FILE = SCRIPT_DIR / "status.json"
SESSION_FILE = SCRIPT_DIR / "session.json"


def toolkit_alive():
    """True/False when the session marker says the Toolkit is/is not running; None if unknown."""
    try:
        import psutil
        import crash_recovery
        import shutdown_coordination
        marker = crash_recovery.read_marker(SESSION_FILE)
        if marker is None:
            return None
        return shutdown_coordination.is_toolkit_process(marker["pid"], psutil)
    except Exception:
        return None


def show():
    snapshot = dashboard.read_snapshot(STATUS_FILE)
    if snapshot is None:
        return "No status yet. Start Chrome_Opener.py first (status.json is written while it runs)."
    return dashboard.render(snapshot, datetime.now(), toolkit_alive=toolkit_alive())


def main():
    if "--watch" not in sys.argv:
        print(show())
        return
    try:
        while True:
            os.system("cls" if os.name == "nt" else "clear")
            print(show())
            print("\n(refreshing every 3 seconds - Ctrl+C to leave)")
            time.sleep(3)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
