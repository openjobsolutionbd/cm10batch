# Retry Behavior (Phase 9)

Retry decisions live in `retry_policy.py` (pure, unit-tested). `schedule_retry()`
in `Chrome_Opener.py` applies them. Retries are always **bounded** and every one
is logged and recorded as a `retry_scheduled` diagnostic event.

## Temporary versus permanent

| Kind | Class | Delay before the next attempt | After repeated failures |
|---|---|---|---|
| `launch_failed` (Chrome did not start / window never appeared) | temporary | 5, 10, 20, 40, 60 min | parked 6 h at the 6th failure |
| `window_disappeared` (window vanished before verification) | temporary | 1, 2, 4 ... up to 30 min | parked 6 h at the 8th |
| `locked` (another Toolkit instance holds the launch guard) | temporary | 30 s, 1, 2 ... up to 10 min | parked 6 h at the 8th |
| `already_running` (Chrome runs the profile, no window matched) | temporary | 30 s, 1, 2 ... up to 10 min | parked 6 h at the 8th |
| `close_failed` (limited window ignores the normal close) | temporary | 10 s, 20 s ... up to 5 min | never parked; "needs attention" from the 5th |
| `chrome_not_found` (executable missing) | permanent | 24 h | parked immediately |

**Parked** means: the profile is skipped for the pause (stored in
`backoff_until`), a `NEEDS ATTENTION` line is logged, other profiles continue,
and after the pause it gets a fresh round of attempts. Parked profiles are still
inspected exactly once when they finally succeed.

## What is not retried blindly

- **Unverified pages** are never skipped: the profile stays current and is re-read
  (see `PAGE_LOAD_VERIFICATION.md`). Only the reporting escalates: a log line
  every 5 minutes, and `NEEDS ATTENTION` after 30 minutes.
- **A limited window that will not close** keeps its saved reset time, is retried
  at a slowing pace, and is never abandoned. Its log message repeats at most every
  5 minutes. From the 5th failed attempt the message asks for the window to be
  closed manually.

## State

Launch failures update the persisted `fail_count` and `backoff_until`
(`profile_state.json`). Per-kind attempt counters (`retry_attempts`) and the close
retry time are in memory only; after a restart a profile starts a fresh round.

## Tests

`py -m unittest tests.test_retry_policy tests.test_limit_close_persistence -v`
