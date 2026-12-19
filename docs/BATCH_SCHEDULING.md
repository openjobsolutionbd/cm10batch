# Sequential Profile Inspection

## Overview

The monitor processes every detected Chrome profile in its stable order: Default first (when present), followed by numbered Profile N folders in numeric order. There is no fixed maximum profile count and no seven-window concurrency cap.

## One-time initial pass

For each profile, the monitor:

1. Opens that profile (or attaches to its already-open, confidently identified window).
2. Waits for the page to become readable and its content to stabilize.
3. Checks the page for a usage-limit message.
4. Only after that inspection is verified does it proceed to the next profile.

Only one new profile is launched for inspection at a time. If the current page cannot be read, that profile remains open and is retried; the monitor does not move on and does not treat an unreadable page as clear.

A profile with no detected limit remains open. A profile with a detected limit is asked to close through the normal Windows WM_CLOSE message. Its reset time is saved (as `pending_reset_at`) before the close is attempted, and becomes the profile's `reopen_at` once the close succeeds. If the window cannot be closed, the reset time stays saved and the profile remains the current one until it closes. The monitor does not force-kill Chrome.

## No restart from the first profile

The completion marker is persisted for every inspected profile, whether clear or limited. After the final detected profile is inspected, the initial pass stays complete and does not start over at profile one.

The existing state field name `batch_complete` is retained for compatibility. It now means that the profile's one-time initial inspection has completed; it no longer represents a seven-profile batch.

## Reset-time reopens

Only profiles with a saved `reopen_at` time are eligible for a later reopen. When a saved reset time becomes due, the monitor opens and inspects that profile individually. A profile that is still limited is normally closed again and receives its next saved reset time. A profile that is clear remains open. These individual reset attempts never restart the initial pass.

## Scheduling decisions

The decisions "which profile is next", "which open profile is still unverified" and "which saved reset times are due" live in `scheduler_core.py`. It contains no Windows code and is covered by `tests/test_scheduler_core.py`.

## Restart compatibility

Saved `reopen_at`, `backoff_until`, and `batch_complete` values continue to be restored. Older state records with a pending `reopen_at` are treated as already having completed their initial inspection. Older records without either marker remain eligible for the one-time initial pass.

## Logs and validation

Logs report profile-by-profile opening, page verification, limit detection, normal closure, and reset-time scheduling. Run platform-independent tests with:

~~~text
py -m unittest discover -s tests -v
~~~

These tests do not replace Windows end-to-end testing with real Chrome windows and the live website. Verify that only one profile is launched at a time, an unreadable page blocks progression, clear profiles remain open, limited profiles close normally, every detected profile is inspected once, and the initial pass does not restart after a Toolkit restart.
