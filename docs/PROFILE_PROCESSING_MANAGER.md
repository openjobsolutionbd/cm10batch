# Profile Processing Manager (Phase 5)

## Purpose

`profile_manager.py` manages the complete detected profile list while the
Toolkit keeps its strict one-profile-at-a-time workflow. It contains no Windows
code and never launches or closes anything. The persisted `profile_state.json`
remains the single source of truth; the manager only reads it and remembers
which profile is currently being processed.

## What it does

- **Status per profile** (derived, never stored): `pending`, `backoff`,
  `inspecting`, `unverified`, `closing`, `clear`, `limited`, `reopened`.
- **One at a time:** `begin(profile)` is refused while a different profile is
  still being processed or is still unverified. The refusal is logged
  (`processing_guard_blocked`) and nothing is launched.
- **No duplicate processing:** during the initial pass a profile that already
  completed its initial inspection cannot begin again. Reset-time reopens use
  `initial_pass=False`.
- **Processed / pending tracking:** `processed_profiles()`, `pending_profiles()`,
  `summary()`. The heartbeat log line uses the summary.
- **No fixed limits:** there is no batch size and no maximum profile count.

## Launch-failure backoff no longer blocks the queue

Before 1.1.0 a profile whose launch failed stayed at the head of the queue, so
every other profile waited for its backoff (up to 60 minutes). Now a profile with
no window and an active `backoff_until` is skipped for the moment and picked up
again when the backoff ends. It stays pending, so it is still inspected exactly
once. A profile that is open and unverified is never skipped: the next profile
does not start until it is verified.

## Files

| File | Role |
|---|---|
| `profile_manager.py` | `ProcessingManager`, `derive_status`, `ProcessingError`. |
| `scheduler_core.py` | `next_pending_profile(plist, state, now=None)`, `initial_pass_complete`. |
| `Chrome_Opener.py` | `managed_inspect()` wraps every inspection; the main loop gives the current (unverified) profile priority. |
| `tests/test_profile_manager.py` | Unit tests for statuses, guards, summaries, backoff skipping. |

## Limits

Verified by unit tests and static checks only. Real Windows Chrome behaviour is
not yet validated.
