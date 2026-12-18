# Changelog

All notable repository changes are recorded here. Dates use ISO format (YYYY-MM-DD).

## 1.0.10 — 2026-12-18

### Added
- Adds a one-time, resumable Claude chat-list scan for each profile after its current page is readable.
- Checks the current conversation first, then visits unseen chat-list entries one at a time and waits for each conversation's UI Automation tree to become ready and stable.
- Detects only exact in-chat Continue / Try again controls using contextual text, accepted control types, and main-pane geometry; rejects the unrelated page-header Continue control.
- Clicks eligible actions through UI Automation, waits briefly, checks whether the action disappeared, and records separate detection/click-verification diagnostics.
- Persists inspected chat titles, click-suppression keys, scan completion, and retry time in profile_state.json; incomplete scans retry without reopening already inspected chats.
- Adds platform-independent tests for action labels, context requirements, control types, and geometry.

### Notes
- Chat titles are the available stable key; two different chats with identical titles can collide.
- The chat list and each conversation may wait up to 180 seconds for a stable readable UI; incomplete scans retry after 15 minutes.
- A completed one-time scan does not automatically include chats created later.
- Windows end-to-end validation with the live Claude UI is still required.
- The existing sequential profile-opening flow, reset scheduling, normal close behavior, and no-force-kill rule are preserved.

## 1.0.9 — 2026-12-18

### Changed
- Replaces seven-profile completion-gated batches with strict one-at-a-time profile processing.
- Opens or attaches to one profile, waits for its page to become readable and stable, inspects it, and only then advances to the next profile.
- Processes every detected profile in stable order without a seven-window cap or a fixed 35-profile cap.
- Leaves profiles with no detected limit open; normally closes limited profiles and persists their individual reset times.
- Persists completion of each profile's one-time initial inspection, including clear profiles, so restarting the Toolkit does not restart the initial pass from profile one.
- After the initial pass, only profiles with saved reset times may be reopened; clear profiles are not automatically cycled or relaunched.
- Keeps unreadable pages unverified and blocks progression to the next profile until the current profile can be read.

### Notes
- Existing `batch_complete` state is retained for compatibility and now represents completion of the one-time initial inspection.
- Reset-time reopens remain individual and do not restart the initial profile pass.
- Windows end-to-end validation with real Chrome profiles and UI Automation is still required.

## 1.0.8 — 2026-12-18

### Changed
- Limits the active Chrome window count to seven.
- Processes profiles in stable, ordered groups of seven (the final group may contain fewer).
- Does not activate the next group until every profile in the current group has reached a detected limit and its window has closed successfully.
- Persists per-profile batch completion so progress survives Toolkit restarts.
- Keeps completed earlier groups eligible for their individually scheduled reset-time reopen attempts, subject to the seven-window cap.
- Adds batch activation, per-group completion, and all-groups-complete diagnostics plus platform-independent scheduler tests.

### Compatibility and behavior
- Legacy saved profiles with a pending reopen_at are treated as having completed their first run.
- A profile whose launch fails, whose limit is not detected, or whose window cannot be closed does not complete its batch; later groups remain queued.
- This release does not change limit detection, reset-time calculation, or normal Chrome close behavior.
- Windows end-to-end validation is still required.

## 1.0.7 — 2026-12-18

### Added
- Validates the complete persisted profile-state document before restoring schedules.
- Falls back to profile_state.json.bak when the primary state file is missing, unreadable, corrupt, or invalid.
- Preserves both state files when neither can be recovered; no corrupt file is deleted or overwritten during recovery.
- Prevents an invalid primary state file from replacing a last-known-good backup during the next save.
- Adds diagnostics for backup recovery, recovery failure, and backup preservation.
- Adds platform-independent automated tests for primary preference, backup fallback, schema validation, and file preservation.

### Notes
- Existing valid primary state remains authoritative.
- Existing legacy state records without optional fields remain valid and retain their defaults.
- Reset-time calculation, launch scheduling rules, batch size, page detection, and Chrome close behavior are unchanged.
- Windows end-to-end validation is still required.

## 1.0.6 — 2026-12-18

### Added
- Prevents launching a profile already present in target Chrome process command lines.
- Adds a non-blocking per-profile OS file lock to coordinate launch hand-offs between concurrent Toolkit instances.
- Detects and reports extra top-level windows resolved to the same profile without closing them.
- Recognizes manually opened windows by their owning Chrome process profile before using the display-name fallback.
- Adds unit tests and documentation for duplicate-profile protection.

### Notes
- Duplicate windows are reported and left open; this feature does not close or force-terminate Chrome.
- Existing batch size, concurrent-window limit, reset scheduling, page detection, and close behavior are unchanged.
- Windows end-to-end validation is still required.


## 1.0.5 — 2026-12-18

### Added
- Replaced index-based Chrome window tags with stable profile-folder identity tags.
- Reconnects tagged windows by profile folder name, so profile enumeration order changes do not redirect a window to another profile.
- Retains compatibility with legacy index tags, accepting them only when the owning Chrome process confirms the same profile folder.
- Added platform-independent unit tests for stable identity, command-line profile extraction, and legacy-tag validation.

### Notes
- This release changes only profile/window identity handling.
- Batch size, reset scheduling, page detection, and normal Chrome close behavior are unchanged.
- Windows end-to-end validation is still required.

## 1.0.4 — 2026-12-17

### Added
- Added recognition of Claude's dated usage-limit banner, for example: "Your usage limit resets Dec 18 at 3:40 AM."
- Added parsing for month/day/time reset messages, including abbreviated and full English month names.
- Added a trusted-phrase exception for the exact "your usage limit resets" banner so it is not rejected solely because it appears on a large chat page.
- Added English project documentation covering setup, operation, detection logic, diagnostics, shutdown cleanup, safety boundaries, and testing status.

### Notes
- The reset date parser uses the current local year when the message omits a year.
- The existing 10-minute reset buffer remains in effect.
- Windows UI Automation end-to-end validation is still required.

## 1.0.3 — 2026-12-17

### Added
- Added a pre-shutdown cleanup attempt for old files in the verified current user's AppData\Local\Temp directory.
- Restricted eligible files to those older than 24 hours.
- Added a 45-second cleanup time limit.
- Added safeguards to skip symbolic links and inaccessible or locked items.
- Kept normal shutdown behavior without the /f force-close option.

## 1.0.2 — 2026-12-16

### Added
- Added the full-window launch option for newly opened profile windows.
- Added Chrome accessibility/rendering flags used by the monitoring workflow.

## 1.0.1 — 2026-12-09

### Changed
- Added safeguards for limit-like wording found inside large pages.
- Improved handling of newly opened windows and individual UI Automation node errors.
- Expanded reset-time recognition, including hour-only AM/PM wording.
- Added diagnostic details for reset-time parsing and fallback decisions.

### Fixed
- Avoided treating some newly opened or partially unreadable windows as verified clear pages.

## Earlier development

The repository also contains the initial profile-opening, profile-state persistence, window monitoring, and diagnostics implementation. See the source history for the complete commit-by-commit record.
