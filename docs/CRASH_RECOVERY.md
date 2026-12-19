# Crash Recovery (Phase 14)

Logic: `crash_recovery.py` (testable, no Windows code). Hook-up: the startup and
shutdown parts of `Chrome_Opener.py`. Runtime file: `session.json`.

## Session marker

While the Toolkit runs, `session.json` holds its process id, start time and a
`last_seen` time refreshed every 30 seconds. It is deleted on a normal stop
(Ctrl+C). If the Toolkit stops itself after an unrecoverable error, the file stays
and records the error. The file is written atomically.

At startup the previous marker is classified:

| Result | Meaning | Action |
|---|---|---|
| `running` | another Toolkit instance is alive (the pid is a live `Chrome_Opener.py`) | This instance **refuses to start** (`second_instance_refused`). Two instances would overwrite each other's state and could process the same profile twice. |
| `crashed` | marker exists, its process is gone | Logged with the last-seen time (`previous_session_abnormal`), then normal recovery below. |
| `errored` | previous run stopped itself after an error | Same, with the recorded error text. |
| `none` | first run, or the previous run stopped normally | Normal start. |

A reused process id is not mistaken for the Toolkit: the process must really be
running `Chrome_Opener.py`.

## What is restored

Saved state (`profile_state.json`, with `.bak` fallback - see
`STATE_BACKUP_RECOVERY.md`) restores reset times, backoff, which profiles finished
their initial inspection, chat-scan progress and health flags. Then open Chrome
windows are re-attached, and interrupted operations are repaired:

- **A limit was found and its reset time saved, but the close was never recorded.**
  - If the window is **gone**, the close did happen: the reset time becomes the
    profile's `reopen_at` and the profile counts as limited. It is **not**
    relaunched before its reset time.
  - If the window is **still open**, it is left alone; the normal inspection finds
    the limit again and closes it.
- Every other profile is left exactly as saved. Finished profiles stay finished,
  so the **initial pass is never restarted** and no profile is inspected twice. The
  pass resumes at the first profile that has not finished.

Each repair is logged (`recovery: limited_close_completed ...`, event
`recovery_action`) and the startup line states the position, for example
`Startup state: inspected 12/30, waiting for reset 9, pending 18; the initial pass
resumes at Profile 13 (it does not restart).`

## Limits

- A profile that was mid-inspection (window open, page not yet verified) is
  inspected again after a restart; its window is re-attached, not relaunched.
- Retry counters are in memory only, so a restarted Toolkit starts a fresh round.
- Windows crash dialogs, a power loss in the middle of a file write, and Chrome
  itself crashing are covered only as far as the atomic state file and `.bak` allow.
- Verified by unit tests; not yet by a real crash on Windows.

`session.json` is listed in `.gitignore`.

## Tests

`py -m unittest tests.test_crash_recovery -v`
