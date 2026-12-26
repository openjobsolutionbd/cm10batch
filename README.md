# Chrome Opener Toolkit

**Current documented version:** 1.13.0  
**Platform:** Windows 10/11  
**Primary browser:** Google Chrome  
**Status:** Active development; Windows end-to-end validation is still required.

Chrome Opener Toolkit opens and monitors selected Chrome profiles, detects known Claude usage-limit messages, and schedules a profile to be reopened after the detected reset time. It also includes utilities to close Chrome windows, request a safe Windows shutdown, and summarize diagnostic logs.

> This project uses Windows UI Automation and Win32 window APIs. Behavior can vary with Chrome, Windows, Claude's page structure, and accessibility-tree changes.

## Documentation

- [User Guide](docs/USER_GUIDE.md) — installation, setup, normal operation, and troubleshooting.
- [Profile Identity Protection](docs/PROFILE_IDENTITY.md) — stable window identity and legacy-tag compatibility.
- [Duplicate Profile Protection](docs/DUPLICATE_PROFILE_PROTECTION.md) — detects existing profile windows and coordinates concurrent launches.
- [State Backup and Recovery](docs/STATE_BACKUP_RECOVERY.md) — validates saved schedules and falls back to the last-known-good backup.
- [Sequential Profile Inspection](docs/BATCH_SCHEDULING.md) — one-at-a-time inspection, one-time pass persistence, and reset-time reopens.
- [Continue / Try Again Detection](docs/CONTINUE_TRY_AGAIN_DETECTION.md) — one-time chat-list scanning, contextual action matching, safe clicks, and persisted progress.
- [Limit Detection and Reset-Time Parsing](docs/LIMIT_DETECTION.md) — supported message patterns, date/time handling, safeguards, and known limitations.
- [Shutdown and Temporary-File Cleanup](docs/SHUTDOWN_AND_CLEANUP.md) — exact cleanup scope and shutdown behavior.
- [Diagnostics Guide](Diagnostics/README_BN.txt) — diagnostic events, reports, privacy, and support bundle.
- [Changelog](CHANGELOG.md) — project changes and release notes.
- [Version](VERSION.txt) — current documented version.

Some older documentation filenames retain the _BN suffix for compatibility, but their contents are now written in English.

## Main Files

| File | Purpose |
|---|---|
| Chrome_Opener.py | Opens and monitors configured Chrome profiles; detects limit messages and schedules reopen attempts. |
| profile_identity.py | Platform-independent stable profile identity and legacy-tag resolution helpers. |
| tests/test_profile_identity.py | Unit tests for profile identity resolution and legacy compatibility. |
| duplicate_profile_guard.py | Cross-process per-profile launch lock and running-profile detection helpers. |
| scheduler_core.py | Platform-independent decisions: next uninspected profile, next unverified profile, and which saved reset times are due. |
| tests/test_scheduler_core.py | Unit tests for the sequential scheduling decisions (stable order, no profile-count limit, clear profiles never reopened). |
| tests/test_limit_close_persistence.py | Stub-based tests that the detected reset time is saved before closing and is kept when a window cannot be closed. |
| profile_manager.py | Phase 5 processing manager: per-profile status, one-at-a-time guard, processed/pending tracking. |
| tests/test_profile_manager.py | Unit tests for the processing manager. |
| page_load.py | Phase 6 page-load verification state machine (readable + stable before any decision, slow-page extension). |
| tests/test_page_load.py | Unit tests for page-load verification. |
| limit_detection.py | Phase 7 usage-limit phrase list and explicit classification rules (limit / not_limit / uncertain). |
| tests/test_limit_detection.py | Unit tests for limit detection rules. |
| reset_time.py | Phase 8 reset-time parsing, validation and reopen decision. |
| tests/test_reset_time.py | Unit tests for reset-time parsing, validation and date boundaries. |
| retry_policy.py | Phase 9 classified, bounded retry schedules and parking. |
| tests/test_retry_policy.py | Unit tests for retry classification, backoff, parking and the retry scheduler. |

| page_health.py | Phase 11 page-health classification and false-alarm confirmation. |
| tests/test_page_health.py | Unit tests for page-health rules. |
| tests/test_page_health_integration.py | Stub-based tests for the open-window health monitor. |
| error_classes.py | Phase 12 error categories, recovery actions and the bounded error budget. |
| tests/test_error_classes.py | Unit tests for error classification. |
| resource_monitor.py | Phase 13 resource findings (sustained CPU/RAM/memory patterns) and adaptive idle sleep. |
| tests/test_resource_monitor.py | Unit tests for resource monitoring and scheduler timing helpers. |
| crash_recovery.py | Phase 14 session marker, second-instance guard and startup repair of interrupted operations. |
| tests/test_crash_recovery.py | Unit tests for crash detection and recovery. |
| shutdown_coordination.py | Phase 15 stop-request file, Toolkit process check and bounded wait used by the shutdown script. |
| tests/test_shutdown_coordination.py | Unit tests for shutdown coordination. |
| tests/test_safe_shutdown_structure.py | Structural tests for the safe-shutdown wiring and the no-force rule. |
| log_rotation.py | Phase 16 size-based log rotation, compressed bounded archives and event throttling. |
| tests/test_log_rotation.py | Unit tests for log rotation. |
| dashboard.py | Phase 17 status snapshot builder and text renderer. |
| Chrome_Opener_Dashboard.py | Phase 17 read-only dashboard viewer (reads status.json). |
| tests/test_dashboard.py | Tests for the snapshot, renderer and viewer script. |
| state_recovery.py | Validates persisted state and safely recovers from the backup file. |
| chat_action_rules.py | Platform-independent contextual matching rules for Continue / Try again controls. |
| tests/test_chat_action_rules.py | Unit tests for exact labels, context, control type, and page geometry. |
| tests/test_duplicate_profile_guard.py | Unit tests for duplicate profile launch protection. |
| tests/test_state_recovery.py | Unit tests for state validation, backup fallback, and preservation. |
| Chrome_Opener.bat | Windows launcher for the main Python script. |
| Chrome_Opener_Close_All.py | Requests normal closure of visible windows belonging to the selected Chrome installation. |
| Chrome_Opener_Close_All.bat | Launcher for the close-all utility. |
| Chrome_Opener_Shut_Down.py | Closes visible Chrome windows, cleans eligible old user temporary files, then requests Windows shutdown. |
| Chrome_Opener_Shut_Down.bat | Launcher for the shutdown utility. |
| Analyze_Diagnostics.py | Builds a readable report from Diagnostics/events.jsonl. |
| Analyze_Diagnostics.bat | Launcher for the diagnostics analyzer. |
| profile_state.json | Persistent profile scheduling/state data. Do not delete while the toolkit is in use. |
| activity_log.txt | Human-readable activity log. |
| Diagnostics/events.jsonl | Structured diagnostic event log. |

## Requirements

- Windows 10 or Windows 11.
- Python 3.10 or later is recommended.
- Google Chrome installed in a standard Program Files or Local AppData location.
- Python packages: psutil and uiautomation (uiautomation is required by the main monitoring script).

Install from Command Prompt:

~~~bat
py -m pip install psutil uiautomation
~~~

## Quick Start

1. Download or clone the repository to a normal local folder.
2. Install the Python packages listed above.
3. Optionally close existing target Chrome windows with `py Chrome_Opener_Close_All.py` before starting a fresh monitoring session. This allows the Chrome accessibility/rendering launch flags to take effect.
4. Run `py Chrome_Opener.py`.
5. Review activity_log.txt for sequential profile inspection, detected limit messages, and reopen schedules.
6. To close Chrome normally, run `py Chrome_Opener_Close_All.py`.
7. To clean eligible temporary files and request shutdown, run `py Chrome_Opener_Shut_Down.py`.

Do not run multiple copies of the monitor at the same time unless the scripts have explicitly been designed and tested for that configuration.

## Important Safety Notes

- The scripts identify the target Chrome installation by executable path; other Chrome channels/installations are intended to be left alone.
- Chrome windows are asked to close with the normal Windows WM_CLOSE message. The scripts do not send keystrokes to approve Save/Leave prompts.
- The shutdown script cancels the shutdown sequence if a visible target Chrome window remains after the close timeout.
- Temporary cleanup is limited to verified current-user AppData/Local/Temp content older than 24 hours. It does not clean the entire PC.
- Locked files, symbolic links, inaccessible entries, and files that cannot be removed are skipped.
- Windows shutdown is requested without the /f force-close option; other applications are not deliberately force-closed.
- Keep backups of profile_state.json and important logs. Do not manually remove profile data unless you understand the consequences.

## Testing Status

Focused profile-identity, duplicate-profile, state-recovery, and Continue / Try again rule unit tests are included under tests/ and can be run with:

~~~text
py -m unittest discover -s tests -v
~~~

This does not replace a Windows integration test. Confirm on the target PC that a window remains associated with the same Chrome profile after restarting the monitor, profile-list ordering changes do not misidentify it, a deliberately corrupted primary state file recovers from a valid .bak file, and Claude's current chat-list/accessibility layout exposes the expected Continue / Try again controls.

The repository also requires Windows testing for Chrome UI Automation, page detection, reset-time scheduling, safe cleanup, and graceful shutdown. Always save work before testing shutdown.
