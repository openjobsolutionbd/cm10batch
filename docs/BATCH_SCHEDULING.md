# Seven-Profile Batch Scheduling

## Overview

The main monitor processes the detected Chrome profile list in its existing stable order: Default first (when present), followed by numbered Profile N folders in numeric order. It divides that list into groups of seven; the final group may contain fewer than seven profiles.

MAX_CONCURRENT_PROFILES and BATCH_SIZE are both set to 7. The window cap is checked against actual target-Chrome top-level windows before each launch.

## Completion gate

A profile completes its first pass through its batch only after a usage-limit message is detected and its Chrome window closes successfully. The completion marker is saved in profile_state.json.

The next group is not eligible to start until every profile in the current group has completed. A failed launch, an unreadable page, a missing limit message, or a window that refuses a normal close does not mark that profile complete. In those cases, later groups remain queued. The monitor continues scanning open windows and retrying eligible launches according to the existing backoff rules.

This means a profile that remains clear and open for a long time can hold the batch gate. This is intentional: the toolkit does not assume that a profile has finished its work merely because its window opened.

## Reset-time reopens

When a profile in a completed group reaches its saved reset time, it becomes eligible for an individual reopen attempt. Reopening an earlier completed profile does not reset its completion marker and does not move the active batch backward. All launches, including reset-time reopens, remain subject to the seven-window cap.

## Restart compatibility

The batch_complete flag is persisted with each profile's schedule. On startup, it is restored along with reopen_at and backoff_until.

For older state files that do not contain batch_complete, a profile with a non-null reopen_at is inferred to have completed its first pass because that record represents a previously detected limit and scheduled close. Other legacy records default to incomplete. The state backup/recovery validation accepts only boolean values for the new field.

## Logs and diagnostics

- batch_activated records the newly active group number, group size, and completed count.
- batch_completed records each group whose profiles have all completed their first pass.
- all_batches_complete records that every profile has completed its initial pass; only due reset-time reopens remain.
- Human-readable logs report the active group and its progress.

## Tests and limitations

Run all platform-independent tests with:

~~~text
py -m unittest discover -s tests -v
~~~

These tests verify grouping, the completion gate, protection against skipping an incomplete profile, eligibility of earlier reset-time reopens, and a shorter final group. They do not replace a Windows test with real Chrome windows and the actual Claude UI. Verify the seven-window cap, sequential group progression, persisted progress after restarting the monitor, and scheduled reset-time reopens on the target PC.
