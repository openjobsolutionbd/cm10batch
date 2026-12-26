# Error Classification (Phase 12)

`error_classes.py` (pure, unit-tested) puts every error into one category and
gives it one recovery action. `report_error()` in `Chrome_Opener.py` reports every
classified error the same way: one log line
`[subject] CATEGORY ERROR (code): summary -> recovery: action.` and one
`error` diagnostic event with `category`, `code`, `recovery`, `detail`.

## Categories

| Category | Covers |
|---|---|
| `browser` | Chrome will not start, window vanished / will not close / not responding, Chrome error page, process information unavailable |
| `network` | Offline/connectivity error page, security challenge page, timeouts, connection errors |
| `page` | Page unreadable, unstable or still loading, UI Automation failures, uncertain limit wording |
| `profile` | Profile locked, already running, identity mismatch, logged out, limit visible on an open window |
| `application` | State/log file problems, programming errors, out of memory, anything unexpected |

## Recovery actions

`retry` (soon, bounded), `backoff` (longer, bounded), `park` (long pause for that
profile), `wait_for_user`, `use_backup` (saved state backup), `continue`
(harmless), `stop_safely` (save state, then stop). Nothing terminates a process.

The same codes are used by `retry_policy.py` (failure kinds) and `page_health.py`
(statuses); tests assert that none of them is unclassified. Retry events and page
health events now carry `category`.

## Behavior changes in the main loop

- Each monitoring cycle is guarded. A **recoverable** error (UI Automation failure,
  file I/O problem, network exception, ...) is classified and logged, the Toolkit
  waits 5 seconds and continues - but at most **5 recoverable errors in a row**; a
  successful cycle resets the count. After that it stops safely like before.
- **Bugs and unknown errors are never swallowed**: `KeyError`, `TypeError`,
  `AttributeError`, `IndexError`, `NameError`, memory errors and unclassified
  exceptions classify as `stop_safely`: state is saved, a `FATAL ERROR` line and
  `fatal_exception` event (with category and traceback) are written, and the
  exception is re-raised.
- A failed state save is reported as `application / state_write_failed` (`retry`:
  the next save attempt repeats it; the in-memory state is kept).

## Known limitations

Only the places listed above use `report_error()`; many older log lines
(e.g. launch messages) keep their wording and are classified through the retry
events instead. Verified by unit and stub tests only.
