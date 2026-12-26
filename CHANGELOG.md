# Changelog

All notable repository changes are recorded here. Dates use ISO format (YYYY-MM-DD).

## 1.14.1 - 2026-12-20

Documentation update. No program code changed.

### Added
- `docs/PROJECT_STATUS_BN.md`: a plain-Bengali status document - what the problems were and which version fixed each, how each part was verified and what has not been tested (real Windows + Chrome), open decisions (close a window that shows a limit later, legacy `.bat` files, personal data tracked in the repository), what is not yet on GitHub, privacy notes, and a map of the documentation.

### Changed
- README links the new document; `docs/USER_GUIDE_BN.md` refers to it and shows the current version.

## 1.14.0 - 2026-12-18

Phase 18 - Final Health Check and release.

### Added
- `Health_Check.py`: read-only self-check (version and document consistency, README file table and links, forbidden patterns such as force-kill / AI libraries / fixed profile limits / merge conflict markers, syntax, unit tests, saved state validity). Exit code 1 on any failure. It always states that real Windows + Chrome behavior is not covered.
- `tests/test_workflow_simulation.py`: a 120-profile simulation on a fake clock using the real scheduler, processing manager, retry policy and idle-sleep modules. It asserts the sequential-workflow invariants: no switch away from an unverified profile, each profile completes its initial inspection once, clear profiles are never inspected again, limited profiles reopen individually and only after their reset time, a failing profile never blocks the queue and is backed off then parked, resume after a restart does not restart the pass.
- `tests/test_health_check.py`, including a test that the shipped repository passes the static checks.
- `docs/ARCHITECTURE.md` (full technical overview for another developer), `docs/USER_GUIDE_BN.md` (Bengali user guide), new sections in `docs/USER_GUIDE.md` (dashboard, attention messages, health check, shutdown order).

### Changed
- README rewritten: every document linked, complete file table checked by `Health_Check.py`, current quick start, honest testing status.
- `README_BN.txt` now points to the Bengali guide.
- Removed an unused import from `tests/test_duplicate_profile_guard.py`; `pyflakes` is clean for all project files and tests.

### Notes
- Whole-repository audit of Phases 1-17 found no regression. Remaining known limitation: nothing has been validated on real Windows + Chrome (see `docs/ARCHITECTURE.md`, section 10).

## 1.13.0 - 2026-12-18

Phase 17 - Dashboard.

### Added
- `dashboard.py`: builds the status snapshot and renders a plain-text table (ASCII, fits a normal console).
- The Toolkit writes `status.json` (atomically, at most every 5 s, and on start and stop). It holds profile folder names, statuses and times only, never page text.
- `Chrome_Opener_Dashboard.py`: read-only viewer (`py Chrome_Opener_Dashboard.py [--watch]`); no `.bat` file.
- Shows detected / open / inspected / limited / pending profiles, saved reset times, close-pending (`reset*`) and retry times, failure counts, health issues, pending and failed operations, application status, current profile, next scheduled event and the resource summary. A stale snapshot or a dead process is reported as not running instead of showing old data.
- `docs/DASHBOARD.md`, `tests/test_dashboard.py` (includes real runs of the viewer in a separate process); `.gitignore` covers `status.json`.

### Notes
- The viewer was run for real on sample data; the Toolkit side (writing the snapshot while Chrome runs) is verified by stub tests only. No Windows end-to-end validation yet.

## 1.12.0 - 2026-12-18

Phase 16 - Log Rotation.

### Added
- `log_rotation.py`: atomic size-based rotation with gzip compression (the data is kept uncompressed if compression fails), bounded archives (10 files / 14 days / 30 MB, newest 2 always kept) and a per-key event throttle.
- `Diagnostics/archive/` holds compressed history for both `events.jsonl` (rotated at 5 MB) and `activity_log.txt` (rotated at 2 MB, in addition to the existing 3-day entry cleanup).
- Old uncompressed `events_*.jsonl` archives from earlier versions are moved into the archive and compressed automatically; archive limits are enforced hourly and at startup (`log_housekeeping` event).
- `Analyze_Diagnostics.py --include-archive` reads the compressed history too.
- `docs/LOG_ROTATION.md`, `tests/test_log_rotation.py`; `.gitignore` covers `Diagnostics/archive/`.

### Changed
- The routine `state_saved` event is recorded at most once per minute (immediately when a save needed a retry) instead of on every save.

### Notes
- Unit tests use real temporary files; the analyzer was also run on sample data. No Windows end-to-end validation yet.

## 1.11.0 - 2026-12-18

Phase 15 - Safe Shutdown.

### Fixed
- The shutdown script closed Chrome while the monitor was still running, so the monitor could relaunch windows or write state in the middle of the shutdown. The Toolkit is now stopped first.

### Added
- `shutdown_coordination.py`: a `shutdown.request` file the Toolkit polls (nothing is signalled or killed), process check, bounded wait.
- Shutdown order enforced by `Chrome_Opener_Shut_Down.py`: stop the Toolkit (it saves state and exits without waiting for a key press), close Chrome normally, clean old temp files, request a normal Windows shutdown. If the Toolkit does not stop within 150 s the shutdown is cancelled and nothing is forced.
- Console-close / logoff / system-shutdown handler that saves state and releases the session marker.
- A chat scan pauses on a stop request and keeps its progress.
- `Chrome_Opener_Close_All.py` warns when a Toolkit is running.
- `docs/SHUTDOWN_AND_CLEANUP.md` section, `tests/test_shutdown_coordination.py`, `tests/test_safe_shutdown_structure.py` (including a check that no script uses taskkill, kill, terminate or `/f`).

### Notes
- Unit and structural tests only; a real Windows shutdown has not been exercised.

## 1.10.0 - 2026-12-18

Phase 14 - Crash Recovery.

### Added
- `crash_recovery.py`: a `session.json` marker (atomic, refreshed every 30 s, removed on a normal stop) that distinguishes a crash, a stop after an error, a normal stop and a running instance.
- Second-instance guard: a second Toolkit refuses to start while another is alive, so two instances cannot overwrite each other's state or process the same profile twice.
- Startup repair: a limited profile whose reset time was saved but whose close was never recorded is finished (not relaunched before its reset time) when its window is gone, or re-closed normally when the window is still open.
- Startup log line states the resume position; the initial pass is never restarted and finished profiles are never re-inspected.
- Events `previous_session_abnormal`, `second_instance_refused`, `recovery_action`.
- `.gitignore` for `session.json`, temp files and caches. (Existing tracked runtime files were left untouched.)
- `docs/CRASH_RECOVERY.md`, `tests/test_crash_recovery.py`.

### Notes
- Unit tests only; no real crash has been exercised on Windows.

## 1.9.0 - 2026-12-18

Phase 13 - Resource Monitoring.

### Added
- `resource_monitor.py`: sustained-pattern findings for system CPU/RAM, Toolkit memory/growth/CPU and Chrome memory growth; one report per condition (repeated at most every 30 minutes) and a recovery message. Observation only - nothing is terminated or throttled.
- `sample_resources()` (every 30 s) and a resource summary in the heartbeat line; events `resource_finding` and `resource_recovered`.
- Adaptive idle sleep: idle cycles sleep 1-5 s (aiming at the next scheduled event) instead of polling every 0.35 s.
- `scheduler_core.seconds_until_next_event()`.
- `docs/RESOURCE_MONITORING.md`, `tests/test_resource_monitor.py`.

### Changed
- The Chrome process list is walked only when a saved reset time is actually due (previously every cycle after the initial pass).

### Notes
- Thresholds are untuned defaults. Unit tests only; no Windows end-to-end validation yet.

## 1.8.0 - 2026-12-18

Phase 12 - Error Classification.

### Added
- `error_classes.py`: five categories (browser, network, page, profile, application) and seven recovery actions; classification of exceptions and of the event codes already used by retries and page health. Tests assert no retry kind or health status is unclassified.
- `report_error()`: one consistent log line plus an `error` diagnostic event (category, code, recovery, detail).
- `category` added to `retry_scheduled`, `page_health_attention`, `page_health_change`, `ui_scan_exception` and `fatal_exception` events.
- Guarded main loop: a recoverable error is logged and the Toolkit continues after a 5 s cooldown, at most 5 in a row; bugs and unknown errors still stop the Toolkit safely (state saved, exception re-raised).
- `docs/ERROR_CLASSIFICATION.md`, `tests/test_error_classes.py`.

### Changed
- A failed state save is reported through `report_error()`.

### Notes
- Unit and stub tests only; no Windows end-to-end validation yet.

## 1.7.0 - 2026-12-18

Phase 11 - Page Health Monitoring.

### Fixed
- A browser error page, security challenge or empty page with no limit text could end up classified as clear. Such pages are now unverified and re-read.
- A logged-out profile (login page) was classified as clear. It is now flagged `login_required` (`health_issue`), not reported as clear, and no longer needs to block the queue.

### Added
- `page_health.py`: deterministic health classification (network error, browser error, security challenge, not responding, empty, login required) separate from usage-limit detection.
- Read-only monitoring of open, already-inspected windows, one window per minute in turn; a problem is recorded only after two consecutive sightings; recovery is logged. A limit message visible on an open window is reported (`limit_visible`) but not acted on.
- Persisted optional `health_issue`; the processing manager reports an `attention` status.
- `docs/PAGE_HEALTH_MONITORING.md`, `tests/test_page_health.py`, `tests/test_page_health_integration.py`.

### Notes
- Unit and stub tests only; no Windows end-to-end validation yet.

## 1.6.0 - 2026-12-18

Phase 10 - Continue / Try Again Detection (integrated).

The feature itself was written earlier on branch `phase-10-continue-retry-detection` (based on 1.0.9) and had not been merged. In this release it is merged with, and checked against, the work of Phases 4-9.

### Included from that branch
- `chat_action_rules.py`: exact-label, context-aware matching for in-chat Continue / Try again controls (header buttons and unrelated buttons are rejected).
- One-time per-profile scan of the Claude chat list: chats are opened one at a time, each is loaded and verified stable before inspection, each chat is inspected once, and progress is saved so a restart does not repeat chats.
- Click verification, duplicate-click suppression, incomplete-scan retry after 15 minutes, persisted fields `chat_scan_completed`, `chat_scan_seen`, `chat_action_clicked`, `next_chat_scan_at`.
- `docs/CONTINUE_TRY_AGAIN_DETECTION.md`, `tests/test_chat_action_rules.py`, extended state-validation tests.

### Integration fixes
- Merge conflicts resolved against the new scheduler, processing manager, page-load, detection, reset-time and retry code; state schema now carries both `pending_reset_at` and the chat-scan fields.
- The chat scan runs only after the page is verified readable and has no limit, inside the current profile's turn, never in parallel.
- Documentation of the focus / Ctrl+W behaviour added.

### Notes
- Unit tests and static checks only. The scanner depends on Claude's current English accessibility labels and has never been run against a real Windows session by this release process; real end-to-end validation is required.

## 1.5.0 - 2026-12-18

Phase 9 - Smart Retry.

### Added
- `retry_policy.py`: failures are classified as temporary or permanent; every retry kind has a bounded schedule. After repeated failures a profile is parked (long pause, `NEEDS ATTENTION` log) while the other profiles continue; it gets a fresh round afterwards.
- `schedule_retry()` and the `retry_scheduled` diagnostic event.
- A limited window that will not close is retried at a slowing pace (10 s up to 5 min) instead of every cycle, with an attention message from the 5th failed attempt. It is never abandoned and keeps its saved reset time.
- Escalating reporting for an unverified page (log every 5 min; `NEEDS ATTENTION` after 30 min). The profile is still never skipped.
- A missing Chrome executable is recognised as a permanent failure.
- `docs/RETRY_BEHAVIOR.md`, `tests/test_retry_policy.py`.

### Changed
- `locked` / `already_running` launch results no longer retry every 0.35 s cycle; they back off.
- "Window disappeared" uses the policy (1, 2, 4 ... min) instead of a fixed 60 s.

### Notes
- Retry attempt counters are in memory only. Unit tests and static checks only; no Windows end-to-end validation yet.

## 1.4.0 - 2026-12-18

Phase 8 - Reset Time Validation.

### Added
- `reset_time.py`: reset-time parsing and the reopen decision, moved out of `Chrome_Opener.py` and made testable (`now` is passed in).
- Validation: ambiguous or impossible values are rejected (bare "5:30", "13:00 PM", minutes over 59, "Feb 30", zero duration) and replaced by a flagged fallback; any reset more than 8 days ahead is rejected.
- Date-boundary handling: next-day times across midnight, month and year end; "Jan 2" read in December means next year.
- Saved `reopen_at` / `pending_reset_at` / `backoff_until` values that are implausibly far ahead (clock change, corrupt value) are pulled back on startup and logged.
- `tests/test_reset_time.py`.

### Fixed
- An explicit date that had already passed (seen in logs: "Dec 18 at 2:10 AM" read at 14:35 on Dec 18) was pushed one day ahead. The profile is now rechecked after 30 minutes.

### Notes
- All times are naive local time; time-zone and daylight-saving changes are documented limitations.
- Unit tests and static checks only; no Windows end-to-end validation yet.

## 1.3.0 - 2026-12-18

Phase 7 - Detection Reliability.

### Added
- `limit_detection.py`: the limit phrase list (now split into strong and generic phrases) and explicit verification rules. `classify_hit()` returns `limit`, `not_limit` or `uncertain`.
- Matching tolerates case, non-breaking spaces, repeated whitespace and typographic apostrophes.
- Generic phrases ("reached the limit", "out of messages", "message limit") need supporting reset/upgrade/try-again wording; otherwise the page is `uncertain` and stays unverified instead of being called clear or limited.
- A phrase inside a long paragraph (over 200 characters) is treated as ordinary chat text, not a banner.
- Diagnostic event `limit_uncertain`; `limit_suspected_false_positive` now includes the reason.
- `tests/test_limit_detection.py`.

### Changed
- `Chrome_Opener.py` takes its phrase constants from `limit_detection.py`; the old inline large-page check is replaced by `classify_hit()` with the same 100-node threshold and trusted-banner exception.

### Notes
- Unit tests and static checks only; no Windows end-to-end validation yet.

## 1.2.0 - 2026-12-18

Phase 6 - Page Load Verification.

### Fixed
- A page that was readable but never became stable within 30 seconds was treated as clear. It is now unverified and the profile is rechecked before moving on.

### Added
- `page_load.py` (`PageLoadVerifier`): explicit page-load decisions - limit, clear (readable + 2 identical reads), waiting, timeout (unverified), window gone.
- Slow-connection handling: the wait is extended (up to 120 s total) while the page is still visibly changing; frozen or blank pages are not extended.
- Detection of a not-responding browser window (`IsHungAppWindow`); such a window is never verified.
- Diagnostic events `page_load_slow`, `page_load_slow_but_verified`, `page_load_timeout`.
- `docs/PAGE_LOAD_VERIFICATION.md`, `tests/test_page_load.py`.

### Notes
- Unit tests (simulated polls) and static checks only; no Windows end-to-end validation yet.

## 1.1.0 - 2026-12-18

Phase 5 - Smart Profile Processing Manager. The sequential workflow is unchanged.

### Added
- `profile_manager.py` (`ProcessingManager`): derived per-profile status, a guard that refuses to start a second profile while another is in progress or unverified, refusal of a second initial inspection, processed/pending tracking and a summary used by the heartbeat log.
- `scheduler_core.initial_pass_complete()` and the optional `now` argument of `next_pending_profile()`.
- `docs/PROFILE_PROCESSING_MANAGER.md`, `tests/test_profile_manager.py`.

### Changed
- A profile whose launch failed (active backoff, no window) no longer blocks the profiles after it; it stays pending and is retried when its backoff ends. Unverified open profiles still block progress.
- Every inspection goes through `managed_inspect()`.

### Notes
- Unit tests and static checks only. Windows end-to-end validation with real Chrome is still required.

## 1.0.10 - 2026-12-18

Phase 4 hardening. The sequential workflow is unchanged.

### Fixed
- A detected reset time is now saved (`pending_reset_at`) before the window is closed. Previously, if the limited window could not be closed, the reset time was discarded and nothing was persisted.
- A limited window that cannot be closed no longer writes the same log lines every cycle; they repeat at most every 5 minutes.

### Added
- `scheduler_core.py`: the scheduling decisions (next uninspected profile, next unverified profile, due reset reopens) moved out of the Windows-only script so they can be unit-tested. Behavior is identical to 1.0.9.
- Tests: `tests/test_scheduler_core.py`, `tests/test_limit_close_persistence.py`, and new state-validation cases.
- `state_recovery.py` validates the optional `pending_reset_at` field. Older state files without it remain valid.

### Notes
- `pending_reset_at` is a safety record. It does not make a profile eligible to reopen; only `reopen_at` does, and it is set after the window has closed.
- `watch_open_windows`, `handle_limit_hit`, `nudge_windows` and `set_window_opacity` in `Chrome_Opener.py` are not called anywhere. They were left untouched; whether already-open clear profiles should be re-scanned is deferred to the page-health phase (Phase 11).
- Verified by unit tests and static compilation only. Windows end-to-end validation with real Chrome profiles is still required.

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
