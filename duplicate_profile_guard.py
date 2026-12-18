"""Cross-process guard for launching the same Chrome profile twice.

The lock is held only during the launch hand-off (process start + window discovery).
OS file locks are released automatically if the toolkit exits or crashes.
"""
import hashlib
import os
import tempfile
from pathlib import Path

from profile_identity import profile_directory_from_command_line


def running_profile_folders(processes):
    """Return unique Chrome profile folders found in process command lines."""
    found = set()
    for process in processes or ():
        command_line = process.get("cmdline") if isinstance(process, dict) else None
        profile = profile_directory_from_command_line(command_line)
        if profile:
            found.add(profile)
    return found


class ProfileLaunchLock:
    """Non-blocking per-profile inter-process launch lock."""

    def __init__(self, profile, lock_dir=None):
        if not isinstance(profile, str) or not profile.strip():
            raise ValueError("profile must be a non-empty string")
        if lock_dir is None:
            root = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
            lock_dir = Path(root) / "ChromeOpenerToolkit" / "profile_launch_locks"
        digest = hashlib.sha256(profile.casefold().encode("utf-8")).hexdigest()
        self.path = Path(lock_dir) / (digest + ".lock")
        self._handle = None
        self._backend = None

    def acquire(self):
        if self._handle is not None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = open(self.path, "a+b")
        except OSError:
            return False
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"\\0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                self._backend = ("msvcrt", msvcrt)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._backend = ("fcntl", fcntl)
        except (OSError, BlockingIOError):
            handle.close()
            self._backend = None
            return False
        self._handle = handle
        return True

    def release(self):
        handle = self._handle
        if handle is None:
            return
        try:
            backend, module = self._backend
            handle.seek(0)
            if backend == "msvcrt":
                module.locking(handle.fileno(), module.LK_UNLCK, 1)
            else:
                module.flock(handle.fileno(), module.LOCK_UN)
        finally:
            handle.close()
            self._handle = None
            self._backend = None

    def __enter__(self):
        if not self.acquire():
            raise BlockingIOError("another toolkit instance is launching this profile")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.release()
