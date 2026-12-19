import ctypes
import time
import os
from pathlib import Path

try:
    import psutil
except ImportError:
    print("psutil is required. Run: py -m pip install psutil")
    input("\nPress Enter to exit...")
    raise SystemExit(1)

BROWSER_LABEL = "Google Chrome"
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
    print(f"{BROWSER_LABEL} executable was not found; no windows were closed.")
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

CONFIRM_ROUNDS = 1
ROUND_WAIT_SECONDS = 3
POLL_INTERVAL = 0.1

def is_target_window(hwnd):
    try:
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return False
        return is_target_executable(psutil.Process(pid.value).exe())
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
        return False

def chrome_windows():
    found = []
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, buf, 256)
            if buf.value == "Chrome_WidgetWin_1" and is_target_window(hwnd):
                found.append(hwnd)
        return True
    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return found

print("=" * 64)
print(f"        CLOSE ALL {BROWSER_LABEL.upper()} PROFILES")
print("=" * 64)

# Closing every window while the Toolkit is running makes it think the windows vanished and it may
# reopen them. Warn only; this script never stops the Toolkit (use Chrome_Opener_Shut_Down.py for that).
try:
    import shutdown_coordination
    _toolkit_pid = shutdown_coordination.running_toolkit_pid(
        Path(__file__).resolve().parent / "session.json",
        lambda pid: shutdown_coordination.is_toolkit_process(pid, psutil))
except Exception:
    _toolkit_pid = None
if _toolkit_pid:
    print(f"WARNING: the Chrome Opener Toolkit is running (pid {_toolkit_pid}). It may reopen windows closed here.")
    print("Stop it first (Ctrl+C in its window) if you want these windows to stay closed.")
    print()

for round_num in range(1, CONFIRM_ROUNDS + 1):
    windows = chrome_windows()
    if not windows:
        break
    print(f"Round {round_num}: closing {len(windows)} target-browser window(s)...")
    for hwnd in windows:
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    deadline = time.time() + ROUND_WAIT_SECONDS
    while time.time() < deadline:
        if not chrome_windows():
            break
        time.sleep(POLL_INTERVAL)


remaining = chrome_windows()
print()
if remaining:
    print(f"{len(remaining)} {BROWSER_LABEL} window(s) could not be closed automatically.")
    print("A save/confirmation prompt may be blocking closure. It was left untouched.")
else:
    print(f"All {BROWSER_LABEL} windows closed. Other Chrome channels are left untouched.")
time.sleep(2)
