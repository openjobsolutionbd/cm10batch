# Duplicate Profile Protection

## Goal

The toolkit must not launch a second managed Chrome window for a profile that is already running. It must also avoid two simultaneous toolkit instances racing to launch the same profile.

## Existing-window detection

Chrome process command lines are inspected for `--profile-directory`. The result is a set of profile-folder names, not a raw process count: Chrome starts multiple child processes for one profile, so counting every `chrome.exe` process would incorrectly report duplicates.

On startup, the toolkit reconnects tagged windows using the stable profile-folder identity from Phase 1. If more than one top-level window resolves to the same profile, it keeps tracking the first window and records the additional window as a duplicate. It does not close duplicate windows automatically.

Un-tagged manual windows are also checked against their owning Chrome process command line before the display-name fallback is attempted.

## Concurrent launch protection

Immediately before starting a profile, the toolkit obtains a non-blocking operating-system file lock whose name is a SHA-256 digest of the profile-folder identity. The lock directory is shared under the current user's Local AppData (or the system temporary directory if Local AppData is unavailable), so separate toolkit copies for the same Windows user coordinate with each other.

While holding the lock, the launcher rechecks Chrome's running profile folders, starts Chrome only if the profile is still absent, and waits for the new window to appear. The lock is then released. Windows releases the lock automatically if the process exits or crashes; stale lock files are harmless because the lock is on the open file handle, not on file existence.

If another toolkit instance owns the lock, this cycle skips the profile without treating it as a launch failure or increasing its retry backoff. A later cycle can retry after the other instance completes its launch hand-off.

## Duplicate-window behavior

- Existing duplicate windows are never force-closed or automatically closed by this feature.
- The toolkit continues monitoring the first window assigned to the profile.
- Additional windows are reported through the activity log and structured diagnostics.
- All target Chrome windows still count toward the existing concurrent-window limit.
- Profiles found in Chrome process command lines are not launched again.

## Limits

A process whose command line does not expose `--profile-directory` cannot be conclusively mapped by process inspection alone. The existing stable window tags and unambiguous Chrome display-name fallback are used where available. This feature does not attempt to infer identity from ambiguous display names.

## Tests

Run:

```text
py -m unittest discover -s tests -v
```

The focused tests cover unique profile extraction despite Chrome child processes, inter-instance lock exclusion, independent locks for different profiles, and case-insensitive lock identity. Windows end-to-end testing is still required to verify the launch hand-off against the installed Chrome build.
