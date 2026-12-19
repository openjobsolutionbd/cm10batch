# Shutdown and Temporary-File Cleanup

## Execution Order

When Chrome_Opener_Shut_Down.bat is run, it starts Chrome_Opener_Shut_Down.py. The Python script follows this sequence:

1. Verify that the target Google Chrome executable can be found.
2. Enumerate visible top-level Chrome windows belonging to that executable.
3. Send each matching window a normal Windows WM_CLOSE message.
4. Wait up to 30 seconds for visible target Chrome windows to close.
5. If a visible target Chrome window remains, cancel cleanup and shutdown. The script does not dismiss confirmation prompts or force-close the window.
6. If no visible target Chrome window remains, attempt the restricted temporary-file cleanup described below.
7. Request normal Windows shutdown using shutdown /s /t 0, without the /f force-close option.

A background-only Chrome process may remain after its last visible window closes. The shutdown script checks for visible target Chrome windows, not every remaining background process.

## Exact Cleanup Scope

The cleanup routine only accepts a verified current-user directory matching:

%LOCALAPPDATA%\Temp

It may also consider %TEMP% or %TMP%, but only if the resolved path is the same verified current user's AppData\Local\Temp directory. Other paths are rejected.

Only files whose last-modified time is older than 24 hours are eligible for deletion. Empty old subdirectories may be removed after their contents have been processed.

## Explicitly Excluded

The script does not intentionally clean or modify:

- Downloads, Documents, Desktop, or other personal folders.
- The Recycle Bin.
- Google Chrome user data, profiles, cache, cookies, or login sessions.
- Claude sessions or browser authentication data.
- profile_state.json.
- activity_log.txt.
- The Diagnostics directory.
- Windows system temporary folders such as C:\Windows\Temp.

This is a narrow temporary-file cleanup operation, not a full PC cleanup or Windows Disk Cleanup replacement.

## Safety Controls

- The cleanup root is validated against the current user's Local AppData directory.
- Symbolic links are skipped and are not followed during traversal.
- Items that are locked, inaccessible, or cannot be removed are skipped.
- No force-delete operation is used.
- The cleanup attempt is limited to 45 seconds. Remaining items are left untouched when the time limit is reached.
- A cleanup failure is not intended to block the subsequent normal shutdown request.
- Windows is asked to shut down without /f, allowing other applications to save work or veto shutdown.

## Important Windows Behavior

The script's successful return from the shutdown command means Windows accepted the shutdown request; it does not prove that the PC has powered off. Another application may display an unsaved-work prompt or prevent shutdown. The user remains responsible for saving work before running the utility.

## Verification Checklist

Test on the target Windows PC before relying on this feature:

1. Create a disposable test file inside the verified user Temp directory and set its modification time to older than 24 hours.
2. Create a second test file with a recent modification time.
3. Run the shutdown utility only when prepared for the PC to shut down, or temporarily test the cleanup function separately in a controlled development copy.
4. Confirm the old test file is removed and the recent file remains.
5. Confirm locked files are skipped.
6. Confirm personal folders, Chrome profile data, toolkit state, and diagnostic logs remain unchanged.
7. Confirm an open Chrome confirmation dialog causes shutdown to be cancelled.

Do not experiment with real personal files. Full Windows integration testing has not yet been completed for this repository revision.

## Safe shutdown order (Phase 15, version 1.11.0)

`Chrome_Opener_Shut_Down.py` now stops the monitor first. The order is fixed:

1. **Stop the Toolkit.** If a Toolkit is running (found through `session.json` and
   a check that the pid really runs `Chrome_Opener.py`), the script writes
   `shutdown.request` and waits up to 150 seconds. The Toolkit notices the request
   at the start of its next cycle (within a few seconds when idle; a running page
   check or chat scan finishes or pauses first), saves its state, removes
   `session.json` and exits **without waiting for a key press and without touching
   Chrome**.
2. **Close Chrome windows normally** (`WM_CLOSE`, as before). The monitor is gone, so
   nothing can reopen a window or race a state write.
3. **Clean old temporary files** (unchanged: current user's temp folder, only items
   older than 24 hours).
4. **Ask Windows for a normal shutdown** (no `/f`, unchanged).

If the Toolkit does not stop within 150 seconds, the request file is withdrawn and
the shutdown is **cancelled**: nothing was closed, nothing was forced. A visible
Chrome window that will not close still cancels the shutdown, as before.

### Other ways the Toolkit ends

| How it ends | State saved? | Session marker |
|---|---|---|
| Shutdown request (above) | yes | removed |
| Ctrl+C | yes | removed |
| Console window closed, user logoff or Windows shutdown | yes, from a console-control handler (Windows gives it only a few seconds) | removed |
| Unrecoverable error | yes | kept, with the error text (next start reports it) |
| Crash or power loss | last periodic save | kept (next start reports a crash) |

A chat scan that is interrupted by a stop request keeps its progress and resumes
after the next start.

`Chrome_Opener_Close_All.py` only **warns** if a Toolkit is running (it may reopen
windows that script closes); it does not stop it. Use Shut_Down for a full stop.

### Limits

The console-close handler depends on Windows delivering the event in time; the
periodic state save is the fallback. Verified by unit and structural tests only; a
real Windows shutdown has not been exercised.
