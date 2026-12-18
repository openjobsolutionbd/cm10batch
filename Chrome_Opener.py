import ctypes
import json
import os
import re
import subprocess
import time
import shutil
import traceback
import platform
from datetime import datetime, timedelta
from pathlib import Path

from profile_identity import (
    LEGACY_PROFILE_TAG_PROP,
    identity_property_name,
    profile_directory_from_command_line,
    resolve_profile_identity,
)
from duplicate_profile_guard import ProfileLaunchLock, running_profile_folders
from state_recovery import read_state_with_backup, is_valid_state_file
from chat_action_rules import select_action_candidate

try:
    import psutil
except ImportError:
    print("psutil is not installed.")
    print("Run: py -m pip install psutil")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

try:
    import uiautomation as auto
except ImportError:
    print("uiautomation is not installed.")
    print("Run: py -m pip install uiautomation")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

MAX_WAIT_FOR_WINDOW = 20  # only wait for the OS window; page verification runs in the watcher
CHECK_INTERVAL_SECONDS = 0.35
TARGET_URL = "https://claude.ai/new"
# "out of free" catches "You are out of free messages until <time>" too, and
# "free messages return" catches "Your free messages return at <time>" --
# the time changes every time, so we only match the fixed part of the text.
# Matching is case-sensitive (see text_has_limit_phrase).
TARGET_PHRASES = [
    "Upgrade to keep chatting",
    "out of free",
    "free messages return",
    "your usage limit resets",
    "hit your limit",
    "reached your limit",
    "reached your usage limit",
    "reached the limit",
    "out of messages",
    "message limit",
]

# This exact Claude usage-limit banner is a high-confidence UI status message.
# It is allowed to bypass the large-chat-page safeguard below.
TRUSTED_LIMIT_PHRASES = [
    "your usage limit resets",
]

# Chrome switches added to every launch. They only take effect when this script
# starts Chrome itself (Chrome ignores switches when it is already running), so
# run Chrome_Opener_Close_All first for a fresh start.
#  - force-renderer-accessibility: page text is always readable by UI Automation
#  - the other three: stop Chrome from freezing windows that are hidden behind others
OPEN_FULL_WINDOW = True        # new profile windows fill the whole screen work area (no focus change).
                               # Set False to keep Chrome's own remembered window size.

CHROME_EXTRA_FLAGS = [
    "--start-maximized",
    "--force-renderer-accessibility",
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-features=CalculateNativeWinOcclusion",
]

# Unreadable pages are rechecked without changing window focus or z-order.
HEARTBEAT_SECONDS = 300         # status line in the log this often

# Continue / Try again chat scan: one resumable scan per profile.
CHAT_SCAN_RETRY_INTERVAL_SECONDS = 900
CHAT_LIST_URL = "https://claude.ai/chats"
CHAT_SCAN_MAX_ITEMS = 1000
CHAT_LIST_IDLE_PAGES = 3
CHAT_LIST_SCROLL_WAIT_SECONDS = 1.0
CHAT_LIST_LOAD_TIMEOUT_SECONDS = 180
CHAT_PAGE_LOAD_SECONDS = 180
CHAT_LOAD_POLL_SECONDS = 0.8
CHAT_STABLE_READS_REQUIRED = 4
CHAT_ACTION_SETTLE_SECONDS = 1.5
CHAT_CONTINUE_CONTEXTS = (
    "paused when your free usage ran out",
    "continue to pick up where claude stopped",
)
CHAT_ERROR_CONTEXTS = (
    "something went wrong", "there was an error", "an error occurred",
    "error generating", "network error", "request failed", "unable to",
    "could not", "couldn't", "failed to",
)

# A scan only counts as "page was read" if enough text was found INSIDE the web
# page (the UI Automation Document node). If Chrome's page is frozen/empty or
# UI Automation fails, we must not treat that as "no limit message".
READABILITY_CHECK = True       # set False to treat every successful scan as readable
LIMIT_MAX_PAGE_NODES = 100     # a real limit page is small (seen: 21-63 nodes). A phrase found
                               # only after this many page nodes is probably normal chat text:
                               # the window is NOT closed, a warning is logged instead.
MIN_PAGE_NODES = 3             # named nodes needed under the page Document to call it readable
UNREADABLE_FLAG_SECONDS = 10   # a window that was fine must stay unreadable this long before it is flagged
UNREADABLE_WARN_MINUTES = 5    # re-log a warning this often while a window stays unreadable
MAX_TREE_DEPTH = 30
WM_CLOSE = 0x0010
HWND_BOTTOM = 1
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
LWA_ALPHA = 0x2
HWND_TOP = 0
SWP_NOACTIVATE = 0x0010
DEFAULT_REOPEN_WAIT_HOURS = 5  # fallback if a reset time can't be read from the message
RESET_BUFFER_MINUTES = 10      # actual reset sometimes lags a few minutes behind the stated time
RETRY_BACKOFF_MINUTES = 5      # if still limited shortly after the stated reset time, retry again this soon
STALE_THRESHOLD_MINUTES = 30   # how far in the past counts as "just lagging" vs "must mean tomorrow"
BACKOFF_BASE_MINUTES = 5       # a profile that fails to open waits this long before the next attempt...
BACKOFF_CAP_MINUTES = 60       # ...doubling each consecutive failure, up to this ceiling
IDENTIFY_MANUAL_EVERY_N_CYCLES = 10  # how often to look for manually-opened windows we haven't tagged

# Smart launch protection: defer new launches when the PC is under load.
SAFE_CPU_PERCENT = 65.0
SAFE_RAM_PERCENT = 80.0
RESOURCE_SAMPLE_SECONDS = 0.25
RESOURCE_LOG_INTERVAL_SECONDS = 30
END_PASS_RETRY_DELAY_SECONDS = 5  # one final retry after the normal profile scan
_resource_wait_active = False
_last_resource_wait_log = 0.0

# Matches "resets at 4:30 PM", "until 2:50 AM" or "return at 12:40 AM" and captures
# the time. \s also covers non-breaking / narrow no-break spaces before AM/PM.
# Claude sometimes inserts a calendar date between "resets" and "at".
# Example: "Your usage limit resets Dec 18 at 3:40 AM."
RESET_DATE_TIME_PATTERN = re.compile(
    r'\b(?:resets?|returns?|available)\b.*?'
    r'(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|'
    r'Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)'
    r'\s+(?P<day>\d{1,2})'
    r'(?:,?\s+(?P<year>20\d{2}))?'
    r'\s+at\s+(?P<clock>\d{1,2}:\d{2}\s*[AP]\.?\s*M\.?)',
    re.IGNORECASE,
)

RESET_TIME_PATTERNS = [
    re.compile(
        r'\b(?:resets?|resetting|will\s+reset|returns?|returning|will\s+return|'
        r'available|becomes?\s+available|try\s+again|come\s+back|until)'
        r'\s*(?:at|on)?\s*(\d{1,2}:\d{2}\s*(?:[AP]\.?\s*M\.?|[AP]M)?)',
        re.IGNORECASE,
    ),
    # Hour only, with AM/PM: "resets at 5 AM"
    re.compile(
        r'\b(?:resets?|resetting|will\s+reset|returns?|returning|will\s+return|'
        r'available|becomes?\s+available|try\s+again|come\s+back|until)'
        r'\s*(?:at|on)?\s*(\d{1,2}\s*[AP]\.?\s*M\.?)',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:resets?|returns?|will\s+reset|will\s+return|available|be\s+available|'
        r'try\s+again|come\s+back)\s+(?:in|after)\s+'
        r'((?:\d+\s*(?:hours?|hrs?|minutes?|mins?))'
        r'(?:\s*(?:,|and)?\s*\d+\s*(?:hours?|hrs?|minutes?|mins?))?)',
        re.IGNORECASE,
    ),
]

SCRIPT_DIR = Path(__file__).resolve().parent
LOG_FILE = SCRIPT_DIR / "activity_log.txt"
DIAGNOSTICS_DIR = SCRIPT_DIR / "Diagnostics"
DIAGNOSTICS_FILE = DIAGNOSTICS_DIR / "events.jsonl"
STATE_FILE = SCRIPT_DIR / "profile_state.json"

pf = os.environ.get("PROGRAMFILES", "")
pfx86 = os.environ.get("PROGRAMFILES(X86)", "")
candidates = [
    Path(pf) / "Google/Chrome/Application/chrome.exe",
    Path(pfx86) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
]
CHROME = next((p for p in candidates if p.exists()), None)
USER_DATA = Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/User Data"

if CHROME is None:
    print("Google Chrome executable was not found.")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

user32 = ctypes.windll.user32
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

# Correct signatures (ctypes defaults to 32-bit int otherwise, which
# truncates HWND/HANDLE values on 64-bit Windows).
user32.SetPropW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p]
user32.SetPropW.restype = ctypes.c_bool
user32.GetPropW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
user32.GetPropW.restype = ctypes.c_void_p
user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetLayeredWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_ubyte, ctypes.c_uint]
user32.SetLayeredWindowAttributes.restype = ctypes.c_bool
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
user32.EnumWindows.argtypes = [EnumWindowsProc, ctypes.c_void_p]
user32.EnumWindows.restype = ctypes.c_bool
user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
user32.IsWindowVisible.restype = ctypes.c_bool
user32.IsWindow.argtypes = [ctypes.c_void_p]
user32.IsWindow.restype = ctypes.c_bool
user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
user32.PostMessageW.restype = ctypes.c_bool
user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_uint]
user32.SetWindowPos.restype = ctypes.c_bool
user32.GetForegroundWindow.restype = ctypes.c_void_p

# ---------- logging + persistence ----------

LOG_RETENTION_DAYS = 3
LOG_CLEANUP_INTERVAL_SECONDS = 3600  # re-check hourly while the tool is running
_last_log_cleanup = 0.0

def prune_old_logs(force=False):
    """Keep only timestamped activity-log entries from the last three days."""
    global _last_log_cleanup
    now_ts = time.time()
    if not force and now_ts - _last_log_cleanup < LOG_CLEANUP_INTERVAL_SECONDS:
        return
    _last_log_cleanup = now_ts
    try:
        if not LOG_FILE.exists():
            return
        cutoff = datetime.now() - timedelta(days=LOG_RETENTION_DAYS)
        kept = []
        changed = False
        with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                # Log entries begin with [YYYY-MM-DD HH:MM:SS].
                try:
                    timestamp = datetime.strptime(line[1:20], "%Y-%m-%d %H:%M:%S")
                    if line.startswith("[") and timestamp < cutoff:
                        changed = True
                        continue
                except (ValueError, IndexError):
                    # Preserve unrecognized lines rather than risk deleting data.
                    pass
                kept.append(line)
        if changed:
            with open(LOG_FILE, "w", encoding="utf-8", newline="") as f:
                f.writelines(kept)
    except Exception:
        pass  # cleanup must never crash the main script

# Clean existing history immediately on startup, then re-check hourly.
prune_old_logs(force=True)

def diagnostic_event(event, **details):
    """Append structured, privacy-conscious diagnostics; never log page contents."""
    try:
        DIAGNOSTICS_DIR.mkdir(parents=True, exist_ok=True)
        # Keep the active file bounded; archive older data instead of deleting it.
        if DIAGNOSTICS_FILE.exists() and DIAGNOSTICS_FILE.stat().st_size > 5 * 1024 * 1024:
            archive = DIAGNOSTICS_DIR / f"events_{datetime.now():%Y%m%d_%H%M%S}.jsonl"
            DIAGNOSTICS_FILE.replace(archive)
        record = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "event": event,
            **details,
        }
        with open(DIAGNOSTICS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass  # diagnostics must never interfere with monitoring

def log(message):
    """Prints, appends the human log, and records a structured diagnostic event."""
    prune_old_logs()
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}"
    print(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass  # logging must never crash the main script
    diagnostic_event("log", message=message)

def resources_safe_for_launch():
    """Sample system load once before a launch; never block the monitoring loop.

    If CPU/RAM is high, the caller skips new launches for this cycle while the
    main loop continues watching already-open profiles.
    """
    global _resource_wait_active, _last_resource_wait_log
    cpu = psutil.cpu_percent(interval=RESOURCE_SAMPLE_SECONDS)
    ram = psutil.virtual_memory().percent
    now_ts = time.time()
    safe = cpu <= SAFE_CPU_PERCENT and ram <= SAFE_RAM_PERCENT
    if safe:
        if _resource_wait_active:
            log(f"System load is back within limits (CPU={cpu:.0f}%, RAM={ram:.0f}%); resuming profile launches.")
        _resource_wait_active = False
        return True
    if (not _resource_wait_active or
            now_ts - _last_resource_wait_log >= RESOURCE_LOG_INTERVAL_SECONDS):
        log(f"Pausing new profile launches because system load is high (CPU={cpu:.0f}% / limit {SAFE_CPU_PERCENT:.0f}%, RAM={ram:.0f}% / limit {SAFE_RAM_PERCENT:.0f}%). Existing profiles will continue to be monitored.")
        _last_resource_wait_log = now_ts
    _resource_wait_active = True
    return False

def record_launch_failure(profile, info):
    """Apply exponential backoff after a failed launch attempt."""
    info["fail_count"] += 1
    exponent = min(max(info["fail_count"] - 1, 0), 20)
    minutes = min(BACKOFF_BASE_MINUTES * (2 ** exponent), BACKOFF_CAP_MINUTES)
    info["backoff_until"] = datetime.now() + timedelta(minutes=minutes)
    log(f"[{profile}] failed to open (attempt {info['fail_count']}) -- temporarily skipped; retry after {minutes} min, at {info['backoff_until']:%H:%M}.")
    save_state(state)

def record_launch_success(profile, info, new_hwnd, hit, state, readable=True):
    """Update tracking for a successfully created browser window.

    readable=False means the page could not be read, so "no limit message" is
    not confirmed: the window is kept open and flagged as unverified, and the
    main loop keeps re-checking it every cycle."""
    info["fail_count"] = 0
    info["backoff_until"] = None
    info["unverified_since"] = None
    info["unreadable_first"] = None
    if hit:
        new_reset_at, reason = compute_reopen_time(hit)
        log(f"[{profile}] still limited -> closing again. Will reopen at {new_reset_at:%Y-%m-%d %H:%M} ({reason}).")
        if close_window(new_hwnd):
            info["hwnd"] = None
            info["reopen_at"] = new_reset_at
            info["batch_complete"] = True
        else:
            # Keep tracking a window that did not close so the watcher can try again.
            info["hwnd"] = new_hwnd
            info["reopen_at"] = None
            # Keep this profile at the head of the one-at-a-time queue until
            # its limited window has closed successfully, including reset retries.
            info["batch_complete"] = False
            log(f"[{profile}] window could not be closed yet; keeping it under monitoring before advancing.")
    elif not user32.IsWindow(new_hwnd):
        # Closed (by the user or by Chrome) while it was still loading: there is
        # nothing to verify, so don't track a dead handle or claim anything about it.
        info["hwnd"] = None
        info["reopen_at"] = None
        log(f"[{profile}] window disappeared while loading -- nothing to verify; it will be reopened.")
    elif readable is None:
        info["hwnd"] = new_hwnd
        info["reopen_at"] = None
        info["launched_at"] = datetime.now()
        log(f"[{profile}] opened; the watcher will check its page in the next scan.")
    elif readable:
        info["hwnd"] = new_hwnd
        info["reopen_at"] = None
        info["batch_complete"] = True
        log(f"[{profile}] open and clear; first inspection completed.")
    else:
        info["hwnd"] = new_hwnd
        info["reopen_at"] = None
        info["unverified_since"] = datetime.now()
        log(f"[{profile}] opened, but its page could not be read -- NOT confirmed clear. "
            f"Keeping it open and re-checking every cycle. {scan_diag()}")
    save_state(state)

def load_state(plist):
    """Restores each profile's reopen_at/backoff schedule from disk, if
    present. hwnd is never restored here -- reconnect_existing_windows()
    handles finding still-open windows separately."""
    state = {p: {"hwnd": None, "reopen_at": None, "fail_count": 0, "backoff_until": None,
                 "batch_complete": False, "unverified_since": None,
                 "next_chat_scan_at": None, "chat_scan_completed": False,
                 "chat_scan_seen": set(), "chat_action_clicked": set()} for p in plist}
    backup_file = STATE_FILE.with_suffix(STATE_FILE.suffix + ".bak")
    saved, source, primary_error, backup_error = read_state_with_backup(STATE_FILE, backup_file)
    if source == "backup":
        log(f"Primary state file is invalid ({primary_error}); recovered state from {backup_file.name}.")
        diagnostic_event("state_recovered_from_backup", primary_error=str(primary_error),
                         backup=str(backup_file.name))
    elif source is None:
        has_real_error = (
            (primary_error is not None and not isinstance(primary_error, FileNotFoundError))
            or (backup_error is not None and not isinstance(backup_error, FileNotFoundError))
        )
        if has_real_error:
            log(f"Could not recover saved state (primary: {primary_error}; backup: {backup_error}); "
                "starting with a clean schedule. Existing files were preserved.")
            diagnostic_event("state_recovery_failed",
                             primary_error=str(primary_error) if primary_error else None,
                             backup_error=str(backup_error) if backup_error else None)
    restored = 0
    for profile, info in saved.items():
        if profile not in state:
            continue
        if info.get("reopen_at"):
            state[profile]["reopen_at"] = datetime.fromisoformat(info["reopen_at"])
            restored += 1
        if info.get("backoff_until"):
            state[profile]["backoff_until"] = datetime.fromisoformat(info["backoff_until"])
        state[profile]["fail_count"] = info.get("fail_count", 0)
        # Legacy pending-reset records have already completed their first run.
        state[profile]["batch_complete"] = info.get("batch_complete", bool(info.get("reopen_at")))
        state[profile]["chat_scan_completed"] = bool(info.get("chat_scan_completed", False))
        seen = info.get("chat_scan_seen", [])
        clicked = info.get("chat_action_clicked", [])
        state[profile]["chat_scan_seen"] = set(x for x in seen if isinstance(x, str)) if isinstance(seen, list) else set()
        state[profile]["chat_action_clicked"] = set(x for x in clicked if isinstance(x, str)) if isinstance(clicked, list) else set()
        if info.get("next_chat_scan_at"):
            state[profile]["next_chat_scan_at"] = datetime.fromisoformat(info["next_chat_scan_at"])
    if restored:
        source_name = STATE_FILE.name if source == "primary" else backup_file.name
        log(f"Restored {restored} pending reopen schedule(s) from {source_name}.")
    return state

def save_state(state):
    """Persist schedules atomically, retry transient Windows file-lock errors,
    and keep a last-known-good backup when possible."""
    temp_file = STATE_FILE.with_name(f"{STATE_FILE.name}.{os.getpid()}.tmp")
    try:
        serializable = {
            profile: {
                "reopen_at": info["reopen_at"].isoformat() if info["reopen_at"] else None,
                "backoff_until": info["backoff_until"].isoformat() if info["backoff_until"] else None,
                "fail_count": info["fail_count"],
                "batch_complete": bool(info.get("batch_complete", False)),
                "next_chat_scan_at": info["next_chat_scan_at"].isoformat() if info.get("next_chat_scan_at") else None,
                "chat_scan_completed": bool(info.get("chat_scan_completed", False)),
                "chat_scan_seen": sorted(info.get("chat_scan_seen", set())),
                "chat_action_clicked": sorted(info.get("chat_action_clicked", set()))[-300:],
            }
            for profile, info in state.items()
        }
        # Write and flush the complete new state before replacing the live file.
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(serializable, f, indent=2)
            f.flush()
            os.fsync(f.fileno())

        # Preserve the previous valid state for recovery. A backup failure must
        # never prevent the primary save from proceeding.
        if STATE_FILE.exists():
            backup_path = STATE_FILE.with_suffix(STATE_FILE.suffix + ".bak")
            if is_valid_state_file(STATE_FILE):
                try:
                    shutil.copy2(STATE_FILE, backup_path)
                except OSError as backup_exc:
                    diagnostic_event("state_backup_failed", error=str(backup_exc))
            else:
                # Never replace a last-known-good backup with a corrupt primary.
                diagnostic_event("state_backup_preserved", reason="primary_state_invalid",
                                 backup_exists=backup_path.exists())

        # Windows may briefly deny replacement while antivirus/indexing/another
        # process touches the file. Retry with a short bounded delay; never force it.
        last_error = None
        for attempt, delay in enumerate((0.0, 0.2, 0.5, 1.0, 2.0), start=1):
            if delay:
                time.sleep(delay)
            try:
                os.replace(temp_file, STATE_FILE)
                diagnostic_event("state_saved", attempt=attempt, backup_exists=
                                 STATE_FILE.with_suffix(STATE_FILE.suffix + ".bak").exists())
                return True
            except PermissionError as exc:
                last_error = exc
            except OSError as exc:
                last_error = exc
                # Retry only common transient access/busy errors on Windows.
                if getattr(exc, "winerror", None) not in (5, 32, 33):
                    break
        raise last_error or OSError("state replacement failed")
    except Exception as exc:
        diagnostic_event("state_save_failed", error=str(exc), temp_exists=temp_file.exists())
        log(f"Could not save state after retries ({exc}).")
        return False
    finally:
        try:
            if temp_file.exists():
                temp_file.unlink()
        except OSError:
            pass


# ---------- window helpers ----------

def _normalized_path(value):
    try:
        return os.path.normcase(os.path.abspath(os.path.expandvars(str(value))))
    except (TypeError, ValueError, OSError):
        return ""

def is_target_executable(executable):
    """True only for the exact Chrome executable this package targets.

    Stable Chrome and Chrome both use chrome.exe, so checking the name
    alone could accidentally control the other browser.
    """
    return bool(executable) and _normalized_path(executable) == _normalized_path(CHROME)

def is_target_window(hwnd):
    """Check the process that owns a window before touching it."""
    try:
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return False
        return is_target_executable(psutil.Process(pid.value).exe())
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
        return False

def all_target_chrome_windows():
    """Return every top-level window belonging to the selected Chrome channel.

    Unlike chrome_windows(), this also counts hidden/minimized windows. The
    concurrency limit must account for windows opened manually or by an older
    run, not only windows currently visible to the watcher.
    """
    found = []
    def cb(hwnd, _):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, buf, 256)
        if buf.value == "Chrome_WidgetWin_1" and is_target_window(hwnd):
            found.append(hwnd)
        return True
    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return found


def chrome_windows():
    """Visible windows belonging only to this package's Chrome channel."""
    return [hwnd for hwnd in all_target_chrome_windows()
            if user32.IsWindowVisible(hwnd)]


def set_window_opacity(hwnd, alpha):
    """alpha: 0 (fully invisible) to 255 (fully opaque). Uses a layered
    window so nothing is actually painted on screen, WITHOUT minimizing
    or hiding it -- Chrome still considers the window normally 'shown',
    so it keeps rendering/loading at full speed instead of being
    background-throttled."""
    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style | WS_EX_LAYERED)
    user32.SetLayeredWindowAttributes(hwnd, 0, alpha, LWA_ALPHA)


def wait_for_new_window(before_handles):
    started = time.time()
    while time.time() - started < MAX_WAIT_FOR_WINDOW:
        current = chrome_windows()
        new_ones = [h for h in current if h not in before_handles]
        if new_ones:
            return new_ones[0]
        time.sleep(0.05)
    return None


def tag_window_with_profile_identity(hwnd, profile):
    """Store a stable profile-folder identity on the OS window itself.

    The property name includes the folder (for example, Profile 3), so it
    remains meaningful if Chrome's profile enumeration order changes.
    """
    property_name = identity_property_name(profile)
    return bool(user32.SetPropW(hwnd, property_name, ctypes.c_void_p(1)))

def get_profile_identity_for_window(hwnd, plist):
    """Return the stable profile-folder identity stamped on this window."""
    for profile in plist:
        if user32.GetPropW(hwnd, identity_property_name(profile)):
            return profile
    return None

def get_profile_index_for_window(hwnd):
    """Read the legacy index tag written by versions before 1.0.5."""
    value = user32.GetPropW(hwnd, LEGACY_PROFILE_TAG_PROP)
    if not value:
        return None
    return value - 1

def get_profile_directory_for_window(hwnd):
    """Best-effort read of the owning Chrome process's --profile-directory."""
    try:
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return None
        return profile_directory_from_command_line(psutil.Process(pid.value).cmdline())
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
        return None

def get_profile_for_window(hwnd, plist):
    """Resolve stable tags first; validate legacy index tags against Chrome."""
    identity = get_profile_identity_for_window(hwnd, plist)
    legacy_index = None if identity is not None else get_profile_index_for_window(hwnd)
    actual_profile = get_profile_directory_for_window(hwnd)
    return resolve_profile_identity(identity, legacy_index, plist, actual_profile)

_reported_duplicate_windows = set()

def report_duplicate_profile_window(profile, hwnd, existing_hwnd, source):
    """Report an extra window for a profile without closing either window."""
    key = (profile, int(hwnd))
    if key in _reported_duplicate_windows:
        return
    _reported_duplicate_windows.add(key)
    diagnostic_event("duplicate_profile_window", profile=profile, hwnd=int(hwnd),
                     tracked_hwnd=int(existing_hwnd), detection_source=source)
    log(f"[{profile}] duplicate Chrome window detected (HWND={int(hwnd)}); "
        "leaving it open and continuing to monitor the already-tracked window.")

def reconnect_existing_windows(state, plist):
    """Reconnect tagged windows and report extra windows for the same profile."""
    reconnected = 0
    for hwnd in all_target_chrome_windows():
        profile = get_profile_for_window(hwnd, plist)
        if profile is None:
            continue
        existing_hwnd = state[profile]["hwnd"]
        if existing_hwnd is None:
            state[profile]["hwnd"] = hwnd
            state[profile]["reopen_at"] = None
            reconnected += 1
        elif existing_hwnd != hwnd:
            report_duplicate_profile_window(profile, hwnd, existing_hwnd, "window_identity")
    if reconnected:
        log(f"Reconnected to {reconnected} already-open window(s) from a previous session.")
    return reconnected


def load_profile_display_names(plist):
    """Reads Chrome's own 'Local State' file to map each profile FOLDER
    name (e.g. 'Profile 3') to its DISPLAY name (the name/avatar label
    shown in Chrome's UI) -- so we can try to recognize windows the user
    opened manually, which we never tagged ourselves."""
    local_state_path = USER_DATA / "Local State"
    display_to_folders = {}
    try:
        with open(local_state_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        info_cache = data.get("profile", {}).get("info_cache", {})
        for folder, info in info_cache.items():
            name = info.get("name")
            if name and folder in plist:
                display_to_folders.setdefault(name, []).append(folder)
    except Exception as exc:
        log(f"Could not read Chrome's Local State file ({exc}); "
            f"manually-opened profiles won't be auto-recognized by name.")
    return display_to_folders

def identify_manual_windows(state, plist, display_to_folders):
    """Identify untagged manual windows by process profile first, then by
    an unambiguous Chrome display name. Extra windows are reported, not closed."""
    found = 0
    tracked_hwnds = {s["hwnd"] for s in state.values() if s["hwnd"] is not None}
    for hwnd in all_target_chrome_windows():
        if (hwnd in tracked_hwnds
                or get_profile_identity_for_window(hwnd, plist) is not None
                or get_profile_index_for_window(hwnd) is not None):
            continue

        # Process command-line identity is stronger than matching visible text.
        folder = get_profile_directory_for_window(hwnd)
        source = "process_command_line"
        if folder not in state:
            folder = None

        texts = None
        if folder is None:
            texts = window_texts(hwnd)
            if not texts:
                continue
            for display_name, folders in display_to_folders.items():
                if len(folders) == 1 and any(display_name in t for t in texts):
                    folder = folders[0]
                    source = "display_name"
                    break
        if folder is None:
            continue

        existing_hwnd = state[folder]["hwnd"]
        if not tag_window_with_profile_identity(hwnd, folder):
            diagnostic_event("profile_identity_tag_failed", profile=folder, hwnd=int(hwnd))
        if existing_hwnd is not None and existing_hwnd != hwnd:
            report_duplicate_profile_window(folder, hwnd, existing_hwnd, source)
            continue
        state[folder]["hwnd"] = hwnd
        state[folder]["reopen_at"] = None
        tracked_hwnds.add(hwnd)
        found += 1
        log(f"[{folder}] recognized a manually-opened window ({source}).")
    return found


# ---------- profile helpers ----------

def chrome_processes():
    """Return only processes for the selected Chrome channel."""
    out = []
    for p in psutil.process_iter(["name", "cmdline", "exe"]):
        try:
            if ((p.info.get("name") or "").lower() == "chrome.exe"
                    and is_target_executable(p.info.get("exe"))):
                out.append(p.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    return out

def running_profile_names():
    """Return unique profile folders represented in target Chrome processes.

    Chrome has many child processes per profile, so process counts are not
    duplicate-window counts. A set is used only to prevent another launch.
    """
    return running_profile_folders(chrome_processes())

def profiles():
    result = []
    if (USER_DATA / "Default").is_dir():
        result.append("Default")
    numbered = []
    for p in USER_DATA.glob("Profile *"):
        if p.is_dir():
            try:
                numbered.append((int(p.name.split()[-1]), p.name))
            except ValueError:
                pass
    numbered.sort()
    result.extend(name for _, name in numbered)
    return result


# ---------- limit-message reading ----------

def window_texts(hwnd):
    """All visible text in the window, read via UI Automation (the same
    tree screen readers use) -- works regardless of which profile owns it."""
    try:
        control = auto.ControlFromHandle(hwnd)
        return tuple(
            c.Name for c, _d in auto.WalkControl(control, includeTop=True, maxDepth=MAX_TREE_DEPTH)
            if c.Name
        )
    except Exception:
        return None

def text_has_limit_phrase(text):
    """Match known Claude limit messages without depending on letter case."""
    normalized = text.casefold()
    return any(phrase.casefold() in normalized for phrase in TARGET_PHRASES)

def find_phrase(texts, phrases):
    if not texts:
        return None
    for n in texts:
        for phrase in phrases:
            if phrase in n:
                return n  # the actual matching text, so we can parse the reset time from it
    return None

EXTRA_NODES_AFTER_HIT = 25  # how many more control names to read once a phrase
                             # is found, so the reset-time sentence -- which
                             # lives in a sibling control, not the matched
                             # heading itself -- gets captured too

_last_scan_info = (0, False, 0)

def scan_diag():
    """One-line description of the last scan, written next to every 'unreadable'
    log line so the log itself shows WHY (UI Automation failed / no page Document
    node / page empty) and MIN_PAGE_NODES / READABILITY_CHECK can be tuned."""
    total, doc_seen, page_nodes = _last_scan_info
    if total == 0 and not doc_seen:
        return "(diag: UI Automation returned nothing)"
    return f"(diag: names={total}, page_document_found={doc_seen}, page_nodes={page_nodes}, need>={MIN_PAGE_NODES})"

def scan_window(hwnd):
    """Walks the window's UI Automation tree, checking for a limit phrase
    as it goes. Once a phrase is found, keeps reading EXTRA_NODES_AFTER_HIT
    more names (instead of stopping immediately) and returns them all
    joined together, because the actual reset-time text ("It resets at
    1:00 AM...") is a separate control from the phrase that matched (e.g.
    the dialog heading "Upgrade to keep chatting") -- returning just the
    matched node's own text means compute_reopen_time() never sees the
    time and silently falls back to the default wait every time. Returns
    (hit_text_or_None, names_tuple). names_tuple is only built when no
    phrase was found (used for page-settle stability comparisons).

    A third value, `readable`, says whether the web PAGE itself could be read
    (enough named nodes under the UI Automation Document node). "No limit
    phrase" only means "clear" when readable is True: if the scan failed or the
    page is frozen/empty, the result is (None, None, False) / (None, names, False)
    and callers must treat the window as UNVERIFIED, not as clear.
    Returns (hit_text_or_None, names_tuple_or_None, readable)."""
    global _last_scan_info
    names = []
    hit_index = None
    page_nodes = 0
    doc_seen = False
    doc_depth = None  # depth of the page's Document node while we are inside it
    node_errors = 0
    _last_scan_info = (0, False, 0)
    try:
        control = auto.ControlFromHandle(hwnd)
        if control is None:
            return None, None, False
        for c, depth in auto.WalkControl(control, includeTop=True, maxDepth=MAX_TREE_DEPTH):
            if isinstance(c, auto.DocumentControl):
                doc_seen = True
                if doc_depth is None:
                    doc_depth = depth
            elif doc_depth is not None and depth <= doc_depth:
                doc_depth = None  # walked out of the page area
            try:
                name = c.Name
            except Exception as node_exc:
                # One unreadable node (UI Automation COMError) must not cancel the
                # whole scan: skip just this node and keep reading the rest.
                node_errors += 1
                if node_errors == 1:
                    diagnostic_event("ui_node_error", hwnd=int(hwnd), error=repr(node_exc))
                continue
            if not name:
                continue
            names.append(name)
            if doc_depth is not None and depth > doc_depth:
                page_nodes += 1
            if hit_index is None:
                if text_has_limit_phrase(name):
                    hit_index = len(names) - 1
            elif len(names) - hit_index > EXTRA_NODES_AFTER_HIT:
                break
    except Exception as exc:
        diagnostic_event("ui_scan_exception", hwnd=int(hwnd), error=repr(exc),
                         traceback=traceback.format_exc(limit=3))
        return None, None, False
    _last_scan_info = (len(names), doc_seen, page_nodes)
    if hit_index is not None:
        return " ".join(names[hit_index:]), None, True
    readable = (page_nodes >= MIN_PAGE_NODES) if READABILITY_CHECK else True
    return None, tuple(names), readable

def parse_reset_time_today(text):
    """Extract an explicit clock time or relative duration from the limit text."""
    if not text:
        return None, None
    date_match = RESET_DATE_TIME_PATTERN.search(text)
    if date_match:
        month_text = date_match.group("month")
        day = int(date_match.group("day"))
        year = int(date_match.group("year") or datetime.now().year)
        clock_text = re.sub(r"\s+", " ", date_match.group("clock").replace(".", "")).strip().upper()
        date_formats = ("%b %d %Y %I:%M %p", "%B %d %Y %I:%M %p")
        for date_format in date_formats:
            try:
                candidate = datetime.strptime(
                    f"{month_text} {day} {year} {clock_text}", date_format
                )
                return candidate, date_match.group(0).strip()
            except ValueError:
                continue

    for pattern in RESET_TIME_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        raw = match.group(1).strip()
        if re.search(r'(?:hours?|hrs?|minutes?|mins?)', raw, re.IGNORECASE):
            parts = re.findall(
                r'(\d+)\s*(hours?|hrs?|minutes?|mins?)', raw, re.IGNORECASE
            )
            if parts:
                total_seconds = 0
                for amount_text, unit_text in parts:
                    amount = int(amount_text)
                    unit = unit_text.lower()
                    total_seconds += amount * (
                        3600 if unit.startswith(("hour", "hr")) else 60
                    )
                if total_seconds > 0:
                    return datetime.now() + timedelta(seconds=total_seconds), raw
            continue
        normalized = re.sub(r'[\s.]+', '', raw).upper()
        has_meridiem = bool(re.search(r'[AP]M$', normalized))
        if not has_meridiem:
            try:
                bare_hour = int(normalized.split(":", 1)[0])
            except (ValueError, IndexError):
                return None, None
            if 1 <= bare_hour <= 12:
                # Ambiguous 12-hour clock text: do not guess AM/PM.
                return None, None
        for fmt in ("%I:%M%p", "%I%p", "%H:%M"):
            try:
                parsed = datetime.strptime(normalized, fmt)
                now = datetime.now()
                return now.replace(hour=parsed.hour, minute=parsed.minute,
                                   second=0, microsecond=0), raw
            except ValueError:
                pass
    return None, None

def compute_reopen_time(hit_text):
    """Decides when to retry this profile. Adds a small buffer past the
    stated reset time (the real reset sometimes lags a few minutes behind
    it). If the stated time already passed recently, treats that as lag
    and retries soon instead of waiting until tomorrow.
    Returns (reset_at, reason) -- reason is a short human-readable string
    logged alongside the decision, so it's always visible from the log
    whether a real reset time was read from the message or the fallback
    kicked in (audit trail for how accurate this actually is in practice)."""
    now = datetime.now()
    candidate, matched_str = parse_reset_time_today(hit_text)
    if candidate is None:
        chosen = now + timedelta(hours=DEFAULT_REOPEN_WAIT_HOURS)
        txt = hit_text or ""
        diagnostic_event("reset_time_decision", parsed=False, fallback_hours=DEFAULT_REOPEN_WAIT_HOURS,
                         reopen_at=chosen.isoformat(),
                         text_length=len(txt), has_digit=bool(re.search(r"\d", txt)),
                         has_am_pm=bool(re.search(r"[AP]\.?\s*M", txt, re.IGNORECASE)),
                         has_colon_time=bool(re.search(r"\d{1,2}:\d{2}", txt)))
        return (chosen, f"no reset time in message, defaulted to {DEFAULT_REOPEN_WAIT_HOURS}h")
    if candidate > now:
        chosen = candidate + timedelta(minutes=RESET_BUFFER_MINUTES)
        diagnostic_event("reset_time_decision", parsed=True, matched_time=matched_str,
                         strategy="future_clock_or_duration", buffer_minutes=RESET_BUFFER_MINUTES,
                         reopen_at=chosen.isoformat())
        return (chosen, f"message said {matched_str}")
    if now - candidate <= timedelta(minutes=STALE_THRESHOLD_MINUTES):
        chosen = now + timedelta(minutes=RETRY_BACKOFF_MINUTES)
        diagnostic_event("reset_time_decision", parsed=True, matched_time=matched_str,
                         strategy="just_passed_retry", retry_minutes=RETRY_BACKOFF_MINUTES,
                         reopen_at=chosen.isoformat())
        return (chosen, f"message said {matched_str}, already just passed -- retrying soon")
    chosen = candidate + timedelta(days=1, minutes=RESET_BUFFER_MINUTES)
    diagnostic_event("reset_time_decision", parsed=True, matched_time=matched_str,
                     strategy="tomorrow", buffer_minutes=RESET_BUFFER_MINUTES,
                     reopen_at=chosen.isoformat())
    return (chosen, f"message said {matched_str}, treated as tomorrow")

def wait_for_page_or_limit(hwnd, stable_reads_required=2,
                            poll_seconds=0.3, max_wait_seconds=30):
    """Polls the window's rendered content instead of guessing a fixed
    delay. Returns (hit_text, readable).
    - (text, True): a limit phrase was found.
    - (None, True): the page was READ, its content stopped changing, and no
      limit phrase is on it -> genuinely clear.
    - (None, False): the page could never be read (UI Automation failed, page
      frozen/empty, window vanished) within max_wait_seconds -> UNVERIFIED.
      This must not be treated as "clear"."""
    last_signature = None
    stable_streak = 0
    last_readable = False
    started = time.time()
    while time.time() - started < max_wait_seconds:
        if not user32.IsWindow(hwnd):
            return None, False
        hit, names, readable = scan_window(hwnd)
        if hit:
            return hit, True
        last_readable = readable
        if readable and names is not None and names == last_signature:
            stable_streak += 1
        else:
            stable_streak = 0
        last_signature = names
        if stable_streak >= stable_reads_required:
            return None, True
        time.sleep(poll_seconds)
    return None, last_readable

def close_window(hwnd, poll_interval=0.1, wm_close_wait=2.0):
    """Request a normal close; never activate the window or answer prompts."""
    if not user32.IsWindow(hwnd):
        return True
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    deadline = time.time() + wm_close_wait
    while time.time() < deadline:
        if not user32.IsWindow(hwnd):
            return True
        time.sleep(poll_interval)
    return not user32.IsWindow(hwnd)

class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

def make_window_full_size(hwnd):
    """Fill the screen work area (the screen minus the taskbar) WITHOUT activating the
    window, so the user's current window/focus is never changed. A minimized window is
    restored first (SW_SHOWNOACTIVATE)."""
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        area = _RECT()
        if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA
            return False
        return bool(user32.SetWindowPos(
            hwnd, HWND_BOTTOM, area.left, area.top,
            area.right - area.left, area.bottom - area.top, SWP_NOACTIVATE))
    except Exception as exc:
        diagnostic_event("full_window_failed", hwnd=int(hwnd), error=repr(exc))
        return False

def find_profile_window(profile):
    """Return an existing target Chrome window confidently mapped to a profile."""
    for hwnd in all_target_chrome_windows():
        if get_profile_identity_for_window(hwnd, plist) == profile:
            return hwnd
        if get_profile_directory_for_window(hwnd) == profile:
            return hwnd
    return None


def launch_profile(profile, index, restore_focus_to=None):
    """Launch only if no other instance is already opening/running this profile.

    The per-profile OS lock closes the race between separate toolkit instances.
    It is held until Chrome's new top-level window has appeared.
    """
    launch_lock = ProfileLaunchLock(profile)
    if not launch_lock.acquire():
        diagnostic_event("duplicate_profile_launch_blocked", profile=profile,
                         reason="launch_lock_unavailable_or_owned")
        log(f"[{profile}] launch skipped: the per-profile launch guard is unavailable or another Toolkit instance is launching it.")
        return None, None, False, "locked"

    try:
        # Recheck after acquiring the lock; another process may have launched
        # this profile just before this instance obtained its turn.
        existing_hwnd = find_profile_window(profile)
        if existing_hwnd is not None:
            if get_profile_identity_for_window(existing_hwnd, plist) is None:
                if not tag_window_with_profile_identity(existing_hwnd, profile):
                    diagnostic_event("profile_identity_tag_failed", profile=profile,
                                     hwnd=int(existing_hwnd))
            diagnostic_event("duplicate_profile_launch_blocked", profile=profile,
                             reason="existing_window_reused")
            log(f"[{profile}] launch skipped: attached to its already-open Chrome window.")
            return existing_hwnd, None, None, "existing"
        if profile in running_profile_names():
            diagnostic_event("duplicate_profile_launch_blocked", profile=profile,
                             reason="profile_process_already_running_without_mappable_window")
            log(f"[{profile}] launch skipped: Chrome reports this profile running, "
                "but no matching window could be safely identified.")
            return None, None, False, "already_running"

        before_handles = set(chrome_windows())
        try:
            subprocess.Popen(
                [str(CHROME), f"--profile-directory={profile}", *CHROME_EXTRA_FLAGS, "--new-window", TARGET_URL],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
        except Exception as exc:
            log(f"[{profile}] launch failed: {exc}")
            return None, None, False, "failed"
        hwnd = wait_for_new_window(before_handles)
        if hwnd is None:
            log(f"[{profile}] window did not appear.")
            return None, None, False, "failed"
        if not tag_window_with_profile_identity(hwnd, profile):
            diagnostic_event("profile_identity_tag_failed", profile=profile, hwnd=int(hwnd))
        # Place the new automation window behind the user's active window without activation.
        # SWP_NOACTIVATE is essential: never switch the foreground profile/chat.
        user32.SetWindowPos(
            hwnd, HWND_BOTTOM, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        )
        if OPEN_FULL_WINDOW:
            make_window_full_size(hwnd)
        return hwnd, None, None, "launched"
    finally:
        launch_lock.release()


# ---------- phase 1: watcher (scans every open window, nothing else in between) ----------

def handle_limit_hit(profile, info, hwnd, hit_text):
    """Closes a window that shows the limit message and schedules its reopen."""
    reset_at, reason = compute_reopen_time(hit_text)
    log(f'[{profile}] limit message found -> closing. Will reopen at {reset_at:%Y-%m-%d %H:%M} ({reason}).')
    if close_window(hwnd):
        info["hwnd"] = None
        info["launched_at"] = None
        info["reopen_at"] = reset_at
        info["batch_complete"] = True
        info["unverified_since"] = None
        info["unreadable_first"] = None
        info["unread_start"] = None
        save_state(state)
        return True
    log(f"[{profile}] could not fully close -- a tab may be blocking it. Will retry on the next scan.")
    return False


def nudge_windows(hwnds):
    """Disabled: automation never raises, hides, or reorders user windows."""
    return


def watch_open_windows(state):
    """Scans every tracked open window once. Closes any that show the limit
    message, tracks unreadable ones, and nudges windows that stay unreadable."""
    for profile, info in state.items():
        hwnd = info["hwnd"]
        if hwnd is None:
            continue
        if not user32.IsWindow(hwnd):
            info["hwnd"] = None  # closed by the user, or something else
            launched = info.get("launched_at")
            if launched is not None and (datetime.now() - launched).total_seconds() < 120:
                info["backoff_until"] = datetime.now() + timedelta(seconds=60)
                log(f"[{profile}] window vanished soon after opening -- waiting 60s before opening it again.")
            info["launched_at"] = None
            info["unverified_since"] = None
            info["unreadable_first"] = None
            info["unread_start"] = None
            continue

        scan_started = time.perf_counter()
        hit, _, readable = scan_window(hwnd)
        scan_ms = round((time.perf_counter() - scan_started) * 1000, 1)
        total, doc_seen, page_nodes = _last_scan_info
        diagnostic_event("window_scan", profile=profile, hwnd=int(hwnd), duration_ms=scan_ms,
                         result=("limit" if hit else "readable_clear" if readable else "unreadable"),
                         named_nodes=total, page_document_found=doc_seen, page_nodes=page_nodes,
                         minimum_page_nodes=MIN_PAGE_NODES)
        trusted_banner = bool(hit) and any(
            phrase.casefold() in hit.casefold() for phrase in TRUSTED_LIMIT_PHRASES
        )
        if hit and page_nodes > LIMIT_MAX_PAGE_NODES and not trusted_banner:
            # Generic limit-like wording inside a big page may be normal chat text.
            # Never close it automatically; warn at most every 5 minutes.
            last = info.get("suspect_logged")
            if last is None or (datetime.now() - last) >= timedelta(minutes=5):
                info["suspect_logged"] = datetime.now()
                diagnostic_event("limit_suspected_false_positive", profile=profile, page_nodes=page_nodes)
                log(f"[{profile}] limit-like words found, but the page is big ({page_nodes} nodes) -- "
                    f"looks like a normal chat, so the window was NOT closed. Check it manually if unsure.")
        elif hit:
            handle_limit_hit(profile, info, hwnd, hit)
        elif readable:
            info["unreadable_first"] = None
            info["unread_start"] = None
            if info.get("unverified_since") is not None:
                info["unverified_since"] = None
                log(f"[{profile}] page is now readable -- no limit message, confirmed clear.")
        else:
            # Could not read the page. Applies to windows that were fine at launch
            # too: an unreadable window must never count as clear.
            t = datetime.now()
            if info.get("unread_start") is None:
                info["unread_start"] = t
            if info.get("unverified_since") is None:
                if info.get("unreadable_first") is None:
                    info["unreadable_first"] = t
                elif (t - info["unreadable_first"]).total_seconds() >= UNREADABLE_FLAG_SECONDS:
                    info["unverified_since"] = t
                    log(f"[{profile}] page became unreadable -- limit status UNKNOWN until it can be "
                        f"read again. {scan_diag()}")
            elif t - info["unverified_since"] >= timedelta(minutes=UNREADABLE_WARN_MINUTES):
                info["unverified_since"] = t  # warn again after another interval
                log(f"[{profile}] WARNING: page still unreadable after {UNREADABLE_WARN_MINUTES}+ min "
                    f"-- limit status unknown, please check this window manually. {scan_diag()}")

            # Recheck in the background; do not alter focus, visibility, or z-order.


# ---------- sequential profile inspection + reset-time reopen ----------

def due_reset_profiles(state, plist, running_profiles, now):
    """Only profiles with a persisted reset time may reopen after the first pass."""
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


def open_window_count(state):
    """Count live target-Chrome windows for status reporting only; there is no window cap."""
    live_hwnds = set(all_target_chrome_windows())
    for info in state.values():
        hwnd = info.get("hwnd")
        if hwnd is not None and user32.IsWindow(hwnd):
            live_hwnds.add(hwnd)
    return len(live_hwnds)


def inspect_profile_once(profile, index, state, initial_pass):
    """Open (or attach to) one profile, wait for a readable stable page, and inspect it once.

    The caller never advances to another profile until this function confirms a
    readable result. An unreadable page remains the current profile and is retried.
    """
    info = state[profile]
    now = datetime.now()
    hwnd = info.get("hwnd")

    if hwnd is not None and not user32.IsWindow(hwnd):
        info["hwnd"] = None
        info["launched_at"] = None
        info["unverified_since"] = None
        info["unreadable_first"] = None
        info["unread_start"] = None
        hwnd = None

    if hwnd is None:
        if info.get("reopen_at") is not None and now < info["reopen_at"]:
            return "waiting"
        if info.get("backoff_until") is not None and now < info["backoff_until"]:
            return "waiting"
        hwnd, _, _, launch_status = launch_profile(profile, index)
        if launch_status in ("locked", "already_running"):
            # Do not launch a duplicate or assume an unidentifiable running window is clear.
            return "waiting"
        if hwnd is None:
            record_launch_failure(profile, info)
            return "failed"
        info["hwnd"] = hwnd
        info["launched_at"] = datetime.now()
        save_state(state)
        if launch_status == "launched":
            log(f"[{profile}] opened; waiting for the page to finish loading before inspection.")
        else:
            log(f"[{profile}] attached to its existing window; waiting for a readable page.")

    hit, readable = wait_for_page_or_limit(hwnd, max_wait_seconds=30)
    if not user32.IsWindow(hwnd):
        info["hwnd"] = None
        info["launched_at"] = None
        info["backoff_until"] = datetime.now() + timedelta(seconds=60)
        save_state(state)
        log(f"[{profile}] window disappeared before its page could be verified; retrying this profile later.")
        return "failed"

    page_nodes = _last_scan_info[2]
    trusted_banner = bool(hit) and any(
        phrase.casefold() in hit.casefold() for phrase in TRUSTED_LIMIT_PHRASES
    )
    if hit and page_nodes > LIMIT_MAX_PAGE_NODES and not trusted_banner:
        diagnostic_event("limit_suspected_false_positive", profile=profile, page_nodes=page_nodes)
        log(f"[{profile}] limit-like wording found on a large page ({page_nodes} nodes); "
            "not closing it because this may be ordinary chat text.")
        hit = None
        readable = True

    if not readable:
        info["unverified_since"] = info.get("unverified_since") or datetime.now()
        info["unread_start"] = info.get("unread_start") or datetime.now()
        log(f"[{profile}] page is not readable yet; keeping this profile open and rechecking it before moving on. {scan_diag()}")
        save_state(state)
        return "unverified"

    record_launch_success(profile, info, hwnd, hit, state, readable=True)
    if hit:
        return "limited"

    if not info.get("chat_scan_completed"):
        completed = scan_chats_for_profile(profile, hwnd, info)
        info["chat_scan_completed"] = bool(completed)
        info["next_chat_scan_at"] = (
            None if completed else datetime.now() + timedelta(seconds=CHAT_SCAN_RETRY_INTERVAL_SECONDS)
        )
        save_state(state)
    return "clear"


# ---------- Claude chat-list Continue / Try again helper ----------

def _control_name(control):
    try:
        return (control.Name or "").strip()
    except Exception:
        return ""


def _control_type(control):
    try:
        return str(control.ControlTypeName or "")
    except Exception:
        return ""


def _control_rect(control):
    try:
        rect = control.BoundingRectangle
        return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    except Exception:
        return None


def _rect_center(rect):
    return ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)


def _window_caption(hwnd):
    try:
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, len(buf))
        return buf.value
    except Exception:
        return ""


def _walk_window(hwnd):
    try:
        root = auto.ControlFromHandle(hwnd)
        if root is None:
            return root, []
        return root, list(auto.WalkControl(root, includeTop=True, maxDepth=MAX_TREE_DEPTH))
    except Exception:
        return None, []



def _chrome_tab_count(hwnd):
    _root, walked = _walk_window(hwnd)
    count = sum(1 for control, _depth in walked if _control_type(control) == "TabItemControl")
    return count if count > 0 else None


def _wait_for_new_scan_tab(hwnd, old_caption, old_tab_count, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline and user32.IsWindow(hwnd):
        caption = _window_caption(hwnd).casefold()
        tab_count = _chrome_tab_count(hwnd)
        if old_tab_count is not None and tab_count is not None and tab_count > old_tab_count:
            return True
        if caption != old_caption.casefold() and ("recents" in caption or "chats" in caption):
            return True
        time.sleep(0.25)
    return False

def _wait_for_stable_window_content(hwnd, ready_check, timeout, stable_reads_required=None):
    """Wait until a ready page exposes an unchanged UIA tree for several polls.

    UI Automation does not expose a dependable Chrome document.readyState, so
    this waits for the expected page controls and for the visible accessibility
    tree to stop changing. This gives slow connections time to finish rendering
    instead of relying on a short fixed sleep.
    """
    required = stable_reads_required or CHAT_STABLE_READS_REQUIRED
    deadline = time.time() + timeout
    previous_signature = None
    stable_reads = 0
    last_progress_log = time.time()
    while time.time() < deadline and user32.IsWindow(hwnd):
        root, walked = _walk_window(hwnd)
        if root is None or not walked:
            stable_reads = 0
            previous_signature = None
            time.sleep(CHAT_LOAD_POLL_SECONDS)
            continue
        named_controls = [
            (_control_type(control), _control_name(control))
            for control, _depth in walked
            if _control_name(control)
        ]
        signature = tuple(named_controls)
        names = [name.casefold() for _kind, name in named_controls]
        busy = any(
            marker in name
            for name in names
            for marker in ("loading conversation", "loading chats", "loading...", "loading…", "connecting...")
        )
        ready = bool(ready_check(root, walked, names)) and len(named_controls) >= 3 and not busy
        if ready and signature == previous_signature:
            stable_reads += 1
        else:
            stable_reads = 0
        previous_signature = signature
        if stable_reads >= required:
            return True
        if time.time() - last_progress_log >= 30:
            log("Still waiting for Claude's page to finish loading; the chat scan is paused until the window content is stable.")
            last_progress_log = time.time()
        time.sleep(CHAT_LOAD_POLL_SECONDS)
    return False


def _wait_for_chat_list(hwnd, timeout=CHAT_LIST_LOAD_TIMEOUT_SECONDS, stable_reads_required=None):
    def list_ready(root, walked, names):
        caption = _window_caption(hwnd).casefold()
        root_rect = _control_rect(root)
        pane_left = root_rect[0] + int((root_rect[2] - root_rect[0]) * 0.19) if root_rect else 0
        main_heading = False
        if root_rect:
            for control, _depth in walked:
                if _control_name(control).casefold() == "chats and tasks":
                    rect = _control_rect(control)
                    if rect and rect[0] >= pane_left and rect[1] <= root_rect[1] + 170:
                        main_heading = True
                        break
        page_identified = bool("recents" in caption or "chats - claude" in caption
                               or "chats and tasks - claude" in caption or main_heading)
        # Do not call a heading-only/skeleton page fully loaded. Require at
        # least one visible main-pane chat row or an explicit empty-state label.
        empty_state = any(
            marker in name
            for name in names
            for marker in ("no chats", "no conversations", "no results")
        )
        has_chat_rows = bool(_chat_entry_controls(hwnd)) if page_identified else False
        return page_identified and (has_chat_rows or empty_state)

    return _wait_for_stable_window_content(
        hwnd, list_ready, timeout, stable_reads_required=stable_reads_required
    )


def _wait_for_chat_page(hwnd, timeout=CHAT_PAGE_LOAD_SECONDS):
    def conversation_ready(_root, _walked, names):
        joined = " ".join(names)
        has_composer = any(("write a message" in name) or ("message claude" in name) for name in names)
        has_paused_banner = any("paused when your free usage ran out" in name for name in names)
        has_limit_modal = text_has_limit_phrase(joined)
        # Do not accept the chat title alone: it can remain visible in the
        # sidebar/tab while the actual conversation is still loading.
        return has_composer or has_paused_banner or has_limit_modal

    return _wait_for_stable_window_content(hwnd, conversation_ready, timeout)


def _click_control(control):
    try:
        if hasattr(control, "IsEnabled") and not control.IsEnabled:
            return False
    except Exception:
        pass
    try:
        control.Click(waitTime=0.12)
        return True
    except TypeError:
        try:
            control.Click()
            return True
        except Exception:
            return False
    except Exception:
        return False


def _find_sidebar_view_all(hwnd):
    root, walked = _walk_window(hwnd)
    root_rect = _control_rect(root) if root is not None else None
    if not root_rect:
        return None
    left_limit = root_rect[0] + int((root_rect[2] - root_rect[0]) * 0.22)
    matches = []
    for control, _depth in walked:
        if _control_name(control).casefold() != "view all":
            continue
        rect = _control_rect(control)
        if rect and rect[0] < left_limit:
            matches.append((rect[1], control))
    return min(matches, key=lambda item: item[0])[1] if matches else None


def _chat_entry_controls(hwnd):
    """Return visible chat titles in the main /chats pane, not sidebar items."""
    root, walked = _walk_window(hwnd)
    root_rect = _control_rect(root) if root is not None else None
    if not root_rect:
        return []
    left, top, right, bottom = root_rect
    pane_left = left + int((right - left) * 0.19)
    list_top = top + 105
    list_bottom = bottom - 45
    ignore = {
        "chats and tasks", "select", "new", "search", "view all", "pinned",
        "chats and tasks", "projects", "artifacts", "code", "plugins",
        "new chat", "recents", "share", "settings",
    }
    # Prefer an actionable row control over a duplicate nested text control.
    priority = {"ListItemControl": 0, "HyperlinkControl": 1, "ButtonControl": 2,
                "CustomControl": 3, "TextControl": 4}
    found = {}
    for control, _depth in walked:
        name = _control_name(control)
        if not name or name.casefold() in ignore or len(name) > 180:
            continue
        rect = _control_rect(control)
        if not rect:
            continue
        if rect[0] < pane_left or rect[1] < list_top or rect[1] > list_bottom:
            continue
        if re.fullmatch(r"\d+\s+(seconds?|minutes?|hours?|days?|weeks?|months?)\s+ago", name.casefold()):
            continue
        ctype = _control_type(control)
        if ctype not in priority:
            continue
        old = found.get(name)
        rank = priority[ctype]
        if old is None or rank < old[0]:
            found[name] = (rank, rect[1], control)
    return [(name, item[2]) for name, item in sorted(found.items(), key=lambda kv: (kv[1][1], kv[0].casefold()))]


def _find_chat_row(hwnd, title):
    for name, control in _chat_entry_controls(hwnd):
        if name == title:
            return control
    return None


def _find_chat_action(hwnd):
    """Find a narrowly qualified in-chat Continue or Try again control."""
    root, walked = _walk_window(hwnd)
    root_rect = _control_rect(root) if root is not None else None
    if not root_rect:
        return None
    pane_left = root_rect[0] + int((root_rect[2] - root_rect[0]) * 0.18)
    main_top = root_rect[1] + 105
    contexts = []
    candidates = []
    for index, (control, _depth) in enumerate(walked):
        name = _control_name(control)
        if not name:
            continue
        normalized = name.casefold()
        rect = _control_rect(control)
        if any(phrase in normalized for phrase in CHAT_CONTINUE_CONTEXTS):
            contexts.append(("continue", index, rect))
        elif any(phrase in normalized for phrase in CHAT_ERROR_CONTEXTS):
            contexts.append(("error", index, rect))
        candidates.append((name, index, rect, _control_type(control), control))
    return select_action_candidate(candidates, contexts, pane_left, main_top)


def _return_to_chat_list(hwnd):
    view_all = _find_sidebar_view_all(hwnd)
    if view_all is not None and _click_control(view_all):
        return _wait_for_chat_list(hwnd, timeout=CHAT_LIST_LOAD_TIMEOUT_SECONDS)
    # Fallback follows the browser's own history, like the manual workflow.
    try:
        root = auto.ControlFromHandle(hwnd)
        root.SetActive()
        root.SendKeys("{Alt}{Left}", waitTime=0.15)
        return _wait_for_chat_list(hwnd, timeout=CHAT_LIST_LOAD_TIMEOUT_SECONDS)
    except Exception:
        return False


def scan_chats_for_profile(profile, hwnd, info):
    """Scan each chat once, persisting completed chat titles across retries."""
    if not user32.IsWindow(hwnd):
        return False
    original_foreground = user32.GetForegroundWindow()
    clicked_count = 0
    inspected_this_run = 0
    seen_titles = set(info.get("chat_scan_seen", set()))
    failed_titles = set()
    idle_pages = 0
    tab_open_requested = False
    tab_confirmed = False
    using_existing_list = False
    original_tab_caption = ""
    original_tab_count = None
    completed = False
    try:
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.15)
        # Inspect the current conversation before visiting the chat list.
        # Use a stable synthetic key so an incomplete scan cannot click the same
        # still-visible action again after a restart/retry.
        current_action = _find_chat_action(hwnd)
        current_action_key = "__current_page__"
        current_clicked = info.setdefault("chat_action_clicked", set())
        if current_action is not None:
            current_label, current_button = current_action
            if current_action_key not in current_clicked:
                diagnostic_event("chat_action_detected", profile=profile, chat="current_page",
                                 action=current_label)
                if _click_control(current_button):
                    time.sleep(CHAT_ACTION_SETTLE_SECONDS)
                    still_present = _find_chat_action(hwnd)
                    current_clicked.add(current_action_key)
                    if still_present is None or still_present[0] != current_label:
                        log(f"[{profile}] [current page] clicked and verified {current_label}.")
                        diagnostic_event("chat_action_click_verified", profile=profile,
                                         chat="current_page", action=current_label)
                    else:
                        log(f"[{profile}] [current page] clicked {current_label}, but it remains visible; suppressing repeat clicks.")
                        diagnostic_event("chat_action_click_unverified", profile=profile,
                                         chat="current_page", action=current_label)
                else:
                    failed_titles.add(current_action_key)
                    log(f"[{profile}] [current page] found {current_label}, but UI Automation could not click it; it remains pending for retry.")
                    diagnostic_event("chat_action_click_failed", profile=profile,
                                     chat="current_page", action=current_label)
            else:
                log(f"[{profile}] [current page] {current_label} was already clicked; skipped.")
        else:
            current_clicked.discard(current_action_key)

        # Give a current /chats tab a short chance to stabilize before creating
        # a temporary tab. If it is still loading, the dedicated tab gets the
        # full load timeout below.
        using_existing_list = _wait_for_chat_list(hwnd, timeout=6, stable_reads_required=2)
        if not using_existing_list:
            old_caption = _window_caption(hwnd)
            original_tab_caption = old_caption
            old_tab_count = _chrome_tab_count(hwnd)
            original_tab_count = old_tab_count
            subprocess.Popen(
                [str(CHROME), f"--profile-directory={profile}", "--new-tab", CHAT_LIST_URL],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            tab_open_requested = True
            if not _wait_for_new_scan_tab(hwnd, old_caption, old_tab_count, timeout=30):
                log(f"[{profile}] chat scan paused: the temporary chat-list tab could not be confirmed; existing tabs left untouched.")
                return False
            tab_confirmed = True
            user32.SetForegroundWindow(hwnd)
        if not _wait_for_chat_list(hwnd, timeout=CHAT_LIST_LOAD_TIMEOUT_SECONDS):
            log(f"[{profile}] chat scan paused: Claude's chat list did not become fully loaded/stable; it will retry later without reopening completed chats.")
            return False

        while inspected_this_run < CHAT_SCAN_MAX_ITEMS and idle_pages < CHAT_LIST_IDLE_PAGES:
            entries = _chat_entry_controls(hwnd)
            pending = [
                (title, control) for title, control in entries
                if title not in seen_titles and title not in failed_titles
            ]
            if not pending:
                try:
                    root = auto.ControlFromHandle(hwnd)
                    root.SetActive()
                    root.SendKeys("{PAGEDOWN}", waitTime=0.1)
                except Exception:
                    break
                time.sleep(CHAT_LIST_SCROLL_WAIT_SECONDS)
                newer = [
                    title for title, _control in _chat_entry_controls(hwnd)
                    if title not in seen_titles and title not in failed_titles
                ]
                if not newer:
                    idle_pages += 1
                else:
                    idle_pages = 0
                continue

            idle_pages = 0
            for title, _old_control in pending:
                if inspected_this_run >= CHAT_SCAN_MAX_ITEMS:
                    break
                row = _find_chat_row(hwnd, title)
                if row is None or not _click_control(row):
                    failed_titles.add(title)
                    log(f"[{profile}] chat scan: could not open chat '{title}'; it remains pending for a later retry.")
                    continue

                page_ready = _wait_for_chat_page(hwnd)
                if not page_ready:
                    failed_titles.add(title)
                    log(f"[{profile}] chat scan: '{title}' did not finish loading within {CHAT_PAGE_LOAD_SECONDS}s; it remains pending and will not be counted as inspected.")
                    if not _return_to_chat_list(hwnd):
                        log(f"[{profile}] chat scan stopped: could not return to the chat list after a load timeout.")
                        return False
                    continue

                action = _find_chat_action(hwnd)
                clicked_titles = info.setdefault("chat_action_clicked", set())
                if action is not None:
                    label, button = action
                    if title not in clicked_titles:
                        diagnostic_event("chat_action_detected", profile=profile, chat=title, action=label)
                        if _click_control(button):
                            clicked_count += 1
                            time.sleep(CHAT_ACTION_SETTLE_SECONDS)
                            still_present = _find_chat_action(hwnd)
                            clicked_titles.add(title)
                            if still_present is None or still_present[0] != label:
                                log(f"[{profile}] [{title}] clicked and verified in-chat {label}.")
                                diagnostic_event("chat_action_click_verified", profile=profile,
                                                 chat=title, action=label)
                            else:
                                log(f"[{profile}] [{title}] clicked {label}, but the action remains visible; repeat clicks suppressed.")
                                diagnostic_event("chat_action_click_unverified", profile=profile,
                                                 chat=title, action=label)
                        else:
                            failed_titles.add(title)
                            log(f"[{profile}] [{title}] found {label}, but the button could not be clicked; this chat remains pending.")
                            diagnostic_event("chat_action_click_failed", profile=profile,
                                             chat=title, action=label)
                    else:
                        log(f"[{profile}] [{title}] {label} is still present; already clicked earlier, skipped.")
                elif title in clicked_titles:
                    clicked_titles.discard(title)

                # Persist this title only after its conversation reached a
                # stable, readable state. A later retry will skip it entirely.
                if title not in failed_titles:
                    seen_titles.add(title)
                    inspected_this_run += 1
                    diagnostic_event("chat_inspected", profile=profile, chat=title)
                info["chat_scan_seen"] = seen_titles
                save_state(state)

                if not _return_to_chat_list(hwnd):
                    log(f"[{profile}] chat scan stopped: could not return to the fully loaded chat list; remaining chats stay pending.")
                    return False

        info["chat_scan_seen"] = seen_titles
        reached_cap = inspected_this_run >= CHAT_SCAN_MAX_ITEMS
        completed = not failed_titles and not reached_cap and idle_pages >= CHAT_LIST_IDLE_PAGES
        if completed:
            log(f"[{profile}] one-time chat scan complete: inspected {len(seen_titles)} chat(s), clicked {clicked_count} Continue/Try again action(s). No more periodic rescans will occur for this profile.")
            diagnostic_event("chat_scan_completed", profile=profile, inspected=len(seen_titles),
                             clicked=clicked_count)
        elif reached_cap:
            log(f"[{profile}] chat scan paused at the {CHAT_SCAN_MAX_ITEMS}-chat safety cap; completed chats are saved and only remaining chats will be scanned on retry.")
        elif failed_titles:
            log(f"[{profile}] chat scan partially complete: {len(seen_titles)} chat(s) saved, {len(failed_titles)} chat(s) unresolved; only unresolved chats will be retried.")
        else:
            log(f"[{profile}] chat scan ended without confirming the end of the chat list; saved {len(seen_titles)} chats and will continue later.")
        return completed
    except Exception as exc:
        log(f"[{profile}] chat scan error: {exc}")
        return False
    finally:
        if tab_open_requested and tab_confirmed and user32.IsWindow(hwnd):
            try:
                current_tab_count = _chrome_tab_count(hwnd)
                scanner_tab_is_current = _wait_for_chat_list(
                    hwnd, timeout=1, stable_reads_required=1
                )
                tab_count_confirms_extra_tab = (
                    original_tab_count is not None
                    and current_tab_count is not None
                    and current_tab_count > original_tab_count
                )
                if scanner_tab_is_current and tab_count_confirms_extra_tab:
                    user32.SetForegroundWindow(hwnd)
                    root = auto.ControlFromHandle(hwnd)
                    root.SetActive()
                    root.SendKeys("{Ctrl}w", waitTime=0.15)
                    time.sleep(0.25)
                else:
                    log(f"[{profile}] temporary chat-list tab was not safely identifiable at cleanup; leaving tabs open rather than closing a possibly unrelated tab.")
                    diagnostic_event("chat_scan_tab_cleanup_skipped", profile=profile,
                                     current_tab_count=current_tab_count,
                                     original_tab_count=original_tab_count)
            except Exception as cleanup_exc:
                log(f"[{profile}] could not safely close the temporary chat-list tab: {cleanup_exc}")
                diagnostic_event("chat_scan_tab_cleanup_error", profile=profile,
                                 error=repr(cleanup_exc))
        if original_foreground and user32.IsWindow(original_foreground):
            user32.SetForegroundWindow(original_foreground)

# ================= main: one profile at a time, one initial pass =================

plist = profiles()

log("=" * 64)
log("SMART CHROME PROFILE OPENER + LIMIT WATCHER -- session started")
diagnostic_event("session_start", python=platform.python_version(), windows=platform.platform(),
                 profiles_detected=len(plist), check_interval_seconds=CHECK_INTERVAL_SECONDS,
                 readability_check=READABILITY_CHECK, min_page_nodes=MIN_PAGE_NODES)
log(f"Detected profiles={len(plist)}. Each profile will be opened and inspected individually, "
    "in order, exactly once during the initial pass.")

state = load_state(plist)
reconnect_existing_windows(state, plist)
if chrome_processes():
    log("NOTE: Chrome was already running when this script started. Chrome ignores the page-reading "
        "switches in that case, so some windows may stay unreadable. Existing windows will be checked "
        "one at a time; the next profile will wait until the current page is readable.")
display_to_folders = load_profile_display_names(plist)
save_state(state)

print("\nOpening and inspecting profiles one by one. Each profile is checked once in the initial pass; "
      "after its page is readable, its current conversation and chat list are scanned for Continue / Try again. "
      "Clear profiles stay open, limited profiles are closed normally and scheduled for their reset time. "
      "After the last profile, the initial pass will not start over. Press Ctrl+C to stop.\n")

cycle_count = 0
last_heartbeat = time.time()
pass_seconds = 0.0

try:
    while True:
        cycle_count += 1
        pass_started = time.time()

        if display_to_folders and cycle_count % IDENTIFY_MANUAL_EVERY_N_CYCLES == 0:
            if identify_manual_windows(state, plist, display_to_folders):
                save_state(state)

        # Always finish the earliest uninspected profile before opening another.
        pending_profile = next(
            (p for p in plist if not state[p].get("batch_complete", False)),
            None
        )
        if pending_profile is not None:
            profile_index = plist.index(pending_profile)
            if resources_safe_for_launch() or state[pending_profile].get("hwnd") is not None:
                inspect_profile_once(pending_profile, profile_index, state, initial_pass=True)
        else:
            # The first pass is complete. Finish verifying any reset-reopened
            # page that is still unreadable before considering another profile.
            unverified_profile = next(
                (p for p in plist
                 if state[p].get("hwnd") is not None
                 and state[p].get("unverified_since") is not None),
                None
            )
            if unverified_profile is not None:
                profile_index = plist.index(unverified_profile)
                inspect_profile_once(unverified_profile, profile_index, state, initial_pass=False)
            else:
                pending_chat_scan = next(
                    (p for p in plist
                     if state[p].get("hwnd") is not None
                     and user32.IsWindow(state[p]["hwnd"])
                     and not state[p].get("chat_scan_completed", False)
                     and state[p].get("next_chat_scan_at") is not None
                     and datetime.now() >= state[p]["next_chat_scan_at"]),
                    None
                )
                if pending_chat_scan is not None:
                    scan_hwnd = state[pending_chat_scan]["hwnd"]
                    completed = scan_chats_for_profile(pending_chat_scan, scan_hwnd, state[pending_chat_scan])
                    state[pending_chat_scan]["chat_scan_completed"] = bool(completed)
                    state[pending_chat_scan]["next_chat_scan_at"] = (
                        None if completed else datetime.now() + timedelta(seconds=CHAT_SCAN_RETRY_INTERVAL_SECONDS)
                    )
                    save_state(state)
                # Only profiles with a saved reset time may reopen; never cycle
                # back through clear profiles from the start.
                due = due_reset_profiles(state, plist, running_profile_names(), datetime.now())
                if due:
                    profile, profile_index = due[0]
                    if resources_safe_for_launch():
                        inspect_profile_once(profile, profile_index, state, initial_pass=False)

        pass_seconds = time.time() - pass_started

        if time.time() - last_heartbeat >= HEARTBEAT_SECONDS:
            last_heartbeat = time.time()
            inspected = sum(1 for p in plist if state[p].get("batch_complete", False))
            waiting = sum(1 for p in plist if state[p]["hwnd"] is None and state[p]["reopen_at"] is not None)
            log(f"Heartbeat: inspected={inspected}/{len(plist)}, open={open_window_count(state)}, "
                f"waiting for reset={waiting}, last inspection={pass_seconds:.1f}s.")

        print(f"\r  Last check: {datetime.now():%H:%M:%S}  inspected="
              f"{sum(1 for p in plist if state[p].get('batch_complete', False))}/{len(plist)}  "
              f"open={open_window_count(state)}   ", end="", flush=True)
        time.sleep(CHECK_INTERVAL_SECONDS)
except KeyboardInterrupt:
    log("Session stopped by user (Ctrl+C).")
    diagnostic_event("session_stop", reason="keyboard_interrupt")
    save_state(state)
except Exception as exc:
    log(f"FATAL ERROR: {type(exc).__name__}: {exc}")
    diagnostic_event("fatal_exception", error=repr(exc), traceback=traceback.format_exc())
    save_state(state)
    raise

input("\nPress Enter to close...")
