import ctypes
import os
import subprocess
import time
from pathlib import Path

try:
    import psutil
except ImportError:
    print("psutil is required. Run: py -m pip install psutil")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

BROWSER_LABEL = "Google Chrome"

# Cleanup policy: only the current user's Windows Temp folder(s), and only
# items older than 24 hours. Personal files, browser data and toolkit data
# are deliberately outside the cleanup scope.
TEMP_FILE_MAX_AGE_SECONDS = 24 * 60 * 60
CLEANUP_TIMEOUT_SECONDS = 45


def find_target_executable():
    candidates = [
        Path(os.environ.get("PROGRAMFILES", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    return next((p for p in candidates if p.exists()), None)


TARGET_EXE = find_target_executable()


def normalized_path(value):
    try:
        return os.path.normcase(os.path.abspath(os.path.expandvars(str(value))))
    except (TypeError, ValueError, OSError):
        return ""


def is_target_executable(executable):
    return bool(TARGET_EXE and executable) and normalized_path(executable) == normalized_path(TARGET_EXE)


if TARGET_EXE is None:
    print(f"{BROWSER_LABEL} executable was not found; shutdown cancelled.")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

user32 = ctypes.windll.user32
WM_CLOSE = 0x0010
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
user32.EnumWindows.argtypes = [EnumWindowsProc, ctypes.c_void_p]
user32.EnumWindows.restype = ctypes.c_bool
user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
user32.IsWindowVisible.restype = ctypes.c_bool
user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
user32.PostMessageW.restype = ctypes.c_bool

CLOSE_TIMEOUT_SECONDS = 30
POLL_INTERVAL_SECONDS = 0.25


def is_target_window(hwnd):
    try:
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return False
        return is_target_executable(psutil.Process(pid.value).exe())
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
        return False


def target_windows():
    found = []

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            class_name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_name, 256)
            if class_name.value == "Chrome_WidgetWin_1" and is_target_window(hwnd):
                found.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return found


def target_browser_running():
    # A background-only Chrome process may legitimately remain after its last
    # window closes. Only a remaining visible Chrome frame means close is blocked.
    return bool(target_windows())


def safe_user_temp_roots():
    """Return only verified per-user AppData\Local\Temp directories."""
    candidates = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Temp")

    temp_env = os.environ.get("TEMP") or os.environ.get("TMP")
    if temp_env:
        candidates.append(Path(temp_env))

    roots = []
    seen = set()
    for candidate in candidates:
        try:
            if candidate.is_symlink():
                continue
            root = candidate.resolve(strict=True)
            # Do not accept arbitrary TEMP/TMP values: require the conventional
            # ...\AppData\Local\Temp location and the current user's AppData.
            if root.name.casefold() != "temp":
                continue
            if root.parent.name.casefold() != "local" or root.parent.parent.name.casefold() != "appdata":
                continue
            if local_app_data:
                expected_parent = Path(local_app_data).resolve(strict=True)
                if root.parent != expected_parent:
                    continue
            key = os.path.normcase(str(root))
            if key not in seen and root.is_dir():
                seen.add(key)
                roots.append(root)
        except (OSError, RuntimeError):
            continue
    return roots


def clean_user_temp():
    """Delete only stale items in verified user Temp; skip locks and errors."""
    roots = safe_user_temp_roots()
    if not roots:
        print("Cleanup: no verified user Temp folder found; nothing was deleted.")
        return

    cutoff = time.time() - TEMP_FILE_MAX_AGE_SECONDS
    deadline = time.monotonic() + CLEANUP_TIMEOUT_SECONDS
    deleted_files = 0
    deleted_dirs = 0
    skipped = 0
    timed_out = False

    for root in roots:
        # Bottom-up traversal lets us remove a directory only after its stale
        # contents are gone. Symlinks are never followed or removed.
        for current, dirnames, filenames in os.walk(root, topdown=False, followlinks=False):
            if time.monotonic() >= deadline:
                timed_out = True
                break

            current_path = Path(current)
            for filename in filenames:
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                item = current_path / filename
                try:
                    if item.is_symlink() or not item.is_file():
                        skipped += 1
                        continue
                    if item.stat(follow_symlinks=False).st_mtime < cutoff:
                        item.unlink()
                        deleted_files += 1
                except (OSError, PermissionError):
                    skipped += 1

            if timed_out:
                break

            for dirname in dirnames:
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                item = current_path / dirname
                try:
                    if item.is_symlink() or not item.is_dir():
                        continue
                    # Remove only empty, old directories. Recent content keeps
                    # its parent directory intact.
                    if item.stat(follow_symlinks=False).st_mtime < cutoff:
                        item.rmdir()
                        deleted_dirs += 1
                except (OSError, PermissionError):
                    skipped += 1

        if timed_out:
            break

    print(
        "Cleanup finished: "
        f"{deleted_files} old temporary file(s), "
        f"{deleted_dirs} empty folder(s) removed; "
        f"{skipped} item(s) skipped."
    )
    if timed_out:
        print(f"Cleanup time limit ({CLEANUP_TIMEOUT_SECONDS}s) reached; remaining items were left untouched.")
    print("Cleanup scope: current user's AppData\\Local\\Temp only; files newer than 24 hours were kept.")


print("Requesting Google Chrome windows to close normally (no forced close)...")
for hwnd in target_windows():
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)

deadline = time.time() + CLOSE_TIMEOUT_SECONDS
while target_browser_running() and time.time() < deadline:
    time.sleep(POLL_INTERVAL_SECONDS)

if target_browser_running():
    print("A visible Chrome window is still open; a save/confirmation prompt or other blocker may be present.")
    print("Shutdown CANCELLED. No prompt was answered and no window was forced closed.")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

print("Chrome closed. Cleaning old temporary files before Windows shutdown...")
clean_user_temp()

print("Cleanup step finished. Requesting normal Windows shutdown for all remaining applications.")
print("Windows will allow applications to save work or veto shutdown.")
# Deliberately omit /f: remaining applications must not be force-closed.
result = subprocess.run(["shutdown", "/s", "/t", "0"], check=False)
if result.returncode != 0:
    print("Windows did not accept the shutdown request; shutdown was not forced.")
    input("\nPress Enter to exit...")
