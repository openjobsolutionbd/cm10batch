"""Phase 17: status snapshot and text dashboard (pure; no Windows code, no page contents).

The Toolkit writes `status.json` (atomically, every few seconds). `Chrome_Opener_Dashboard.py`
only READS it and prints a table, so watching the dashboard can never disturb the monitor.
The snapshot holds profile folder names, statuses and times only - never page text.
"""
import json
import os
from datetime import datetime

from profile_manager import derive_status

STALE_AFTER_SECONDS = 30

# Statuses that count as an operation still pending or failed.
PENDING_STATUSES = {"pending", "inspecting", "unverified", "closing", "backoff", "reopened"}


def _iso(moment):
    return moment.isoformat(timespec="seconds") if moment else None


def build_snapshot(plist, state, now, version, started_at, app_status, current=None,
                   resources="", pid=None, next_event_in=None):
    profiles = []
    counts = {}
    operations = []
    for name in plist:
        info = state[name]
        status = derive_status(info, now)
        counts[status] = counts.get(status, 0) + 1
        record = {
            "name": name,
            "status": status,
            "open": info.get("hwnd") is not None,
            "inspected": bool(info.get("batch_complete", False)),
            "reopen_at": _iso(info.get("reopen_at")),
            "pending_reset_at": _iso(info.get("pending_reset_at")),
            "backoff_until": _iso(info.get("backoff_until")),
            "fail_count": int(info.get("fail_count", 0) or 0),
            "health_issue": info.get("health_issue"),
            "chat_scan_done": bool(info.get("chat_scan_completed", False)),
        }
        profiles.append(record)
        if status in PENDING_STATUSES or record["fail_count"] or record["health_issue"]:
            if status == "backoff" or record["fail_count"]:
                kind = "failed (will retry)" if record["backoff_until"] else "failed"
            elif status == "closing":
                kind = "closing limited window"
            elif status == "unverified":
                kind = "page not verified yet"
            elif status in ("reopened", "inspecting"):
                kind = "being inspected"
            elif record["health_issue"]:
                kind = f"needs attention: {record['health_issue']}"
            else:
                kind = "waiting for its turn"
            operations.append({"profile": name, "kind": kind, "status": status,
                               "until": record["backoff_until"] or record["pending_reset_at"],
                               "fail_count": record["fail_count"]})
    inspected = sum(1 for p in profiles if p["inspected"])
    return {
        "updated_at": _iso(now), "started_at": _iso(started_at), "version": version, "pid": pid,
        "app_status": app_status, "current_profile": current, "resources": resources,
        "next_event_in_seconds": None if next_event_in is None else round(next_event_in),
        "summary": {"detected": len(profiles), "open": sum(1 for p in profiles if p["open"]),
                    "inspected": inspected, "pending": len(profiles) - inspected,
                    "limited": counts.get("limited", 0), "attention": counts.get("attention", 0),
                    "by_status": counts},
        "profiles": profiles,
        "operations": operations,
    }


def write_snapshot(path, snapshot):
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(snapshot, handle, indent=1)
    os.replace(tmp, path)


def read_snapshot(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) and "profiles" in data else None
    except (OSError, ValueError):
        return None


def _parse(value):
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def _relative(moment, now):
    seconds = int((moment - now).total_seconds())
    sign = "in " if seconds > 0 else ""
    seconds = abs(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes = rest // 60
    text = f"{hours}h {minutes:02d}m" if hours else f"{minutes}m {rest % 60:02d}s" if minutes else f"{rest}s"
    return f"{sign}{text}" if sign else f"{text} ago"


def _when(value, now):
    moment = _parse(value)
    if moment is None:
        return ""
    return f"{moment:%m-%d %H:%M} ({_relative(moment, now)})"


def render(snapshot, now, stale_after=STALE_AFTER_SECONDS, toolkit_alive=None):
    """Plain-text dashboard (ASCII only, fits a normal console)."""
    updated = _parse(snapshot.get("updated_at"))
    age = (now - updated).total_seconds() if updated else None
    stale = age is None or age > stale_after
    s = snapshot["summary"]
    lines = []
    status = str(snapshot.get("app_status", "unknown")).upper()
    if toolkit_alive is False or (stale and snapshot.get("app_status") not in ("stopped",)):
        status = "NOT RESPONDING / NOT RUNNING"
    lines.append(f"CHROME OPENER TOOLKIT {snapshot.get('version', '?')}   status: {status}")
    lines.append(f"Snapshot: {_when(snapshot.get('updated_at'), now) or 'unknown'}"
                 + ("   ** STALE - the Toolkit has not updated this recently **" if stale else ""))
    lines.append(f"Started:  {_when(snapshot.get('started_at'), now) or 'unknown'}   pid: {snapshot.get('pid') or '-'}")
    lines.append(f"Current profile: {snapshot.get('current_profile') or '-'}"
                 + (f"   next scheduled event in {snapshot['next_event_in_seconds']}s"
                    if snapshot.get("next_event_in_seconds") is not None else ""))
    if snapshot.get("resources"):
        lines.append(f"Resources: {snapshot['resources']}")
    lines.append("")
    lines.append(f"Detected {s['detected']} | open {s['open']} | inspected {s['inspected']} | "
                 f"pending {s['pending']} | limited (waiting for reset) {s['limited']} | "
                 f"needs attention {s['attention']}")
    lines.append("")
    header = f"{'Profile':<14}{'Status':<11}{'Open':<6}{'Reset / retry time':<36}Notes"
    lines.append(header)
    lines.append("-" * len(header))
    for p in snapshot["profiles"]:
        when = p["reopen_at"] or p["pending_reset_at"] or p["backoff_until"]
        label = "reset" if p["reopen_at"] else "reset*" if p["pending_reset_at"] else "retry" if p["backoff_until"] else ""
        notes = []
        if p["fail_count"]:
            notes.append(f"{p['fail_count']} failure(s)")
        if p["health_issue"]:
            notes.append(p["health_issue"])
        if p["pending_reset_at"] and not p["reopen_at"]:
            notes.append("close pending")
        if p["inspected"] and p["open"] and not p["chat_scan_done"]:
            notes.append("chat scan pending")
        lines.append(f"{p['name'][:13]:<14}{p['status']:<11}{'yes' if p['open'] else 'no':<6}"
                     f"{(label + ' ' + _when(when, now)).strip():<36}{'; '.join(notes)}".rstrip())
    lines.append("")
    ops = snapshot.get("operations", [])
    if ops:
        lines.append("Pending / failed operations:")
        for op in ops:
            until = f" until {_when(op['until'], now)}" if op.get("until") else ""
            lines.append(f"  - {op['profile']}: {op['kind']}{until}")
    else:
        lines.append("Pending / failed operations: none")
    lines.append("")
    lines.append("reset* = reset time saved, window not closed yet. Read-only view: nothing here changes the Toolkit.")
    return "\n".join(lines)
