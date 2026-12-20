# Chrome Opener Toolkit

**Current documented version:** 1.14.1  
**Platform:** Windows 10/11  
**Primary browser:** Google Chrome  
**Status:** Active development; Windows end-to-end validation is still required.

Chrome Opener Toolkit opens and monitors selected Chrome profiles, detects known Claude usage-limit messages, and schedules a profile to be reopened after the detected reset time. It also includes utilities to close Chrome windows, request a safe Windows shutdown, and summarize diagnostic logs.

> This project uses Windows UI Automation and Win32 window APIs. Behavior can vary with Chrome, Windows, Claude's page structure, and accessibility-tree changes.

## Documentation

- [User Guide (English)](docs/USER_GUIDE.md) — installation, setup, normal operation, and troubleshooting.
- [ইউজার গাইড (বাংলা)](docs/USER_GUIDE_BN.md) — সহজ ভাষায় ব্যবহারবিধি, সমস্যা হলে কী করবেন।
- [প্রকল্পের অবস্থা (বাংলা)](docs/PROJECT_STATUS_BN.md) — কী সমস্যা ছিল, কী ঠিক হয়েছে, কী বাকি, আসল পিসিতে পরীক্ষা কেন দরকার।
- [Architecture](docs/ARCHITECTURE.md) — modules, execution flow, state, configuration, testing, known limitations. Start here if you are a developer.
- [Profile Identity Protection](docs/PROFILE_IDENTITY.md) — stable window identity and legacy-tag compatibility.
- [Duplicate Profile Protection](docs/DUPLICATE_PROFILE_PROTECTION.md) — detects existing profile windows and coordinates concurrent launches.
- [State Backup and Recovery](docs/STATE_BACKUP_RECOVERY.md) — validates saved schedules and falls back to the last-known-good backup.
- [Sequential Profile Inspection](docs/BATCH_SCHEDULING.md) — one-at-a-time inspection, one-time pass persistence, and reset-time reopens.
- [Profile Processing Manager](docs/PROFILE_PROCESSING_MANAGER.md) — per-profile status, one-at-a-time guard, backoff that never blocks the queue.
- [Page Load Verification](docs/PAGE_LOAD_VERIFICATION.md) — readable-and-stable rule, slow connections, never "clear" from an unfinished page.
- [Limit Detection and Reset-Time Parsing](docs/LIMIT_DETECTION.md) — message patterns, classification rules, reset-time validation and date boundaries.
- [Retry Behavior](docs/RETRY_BEHAVIOR.md) — temporary vs permanent failures, bounded backoff, parking.
- [Continue / Try Again Detection](docs/CONTINUE_TRY_AGAIN_DETECTION.md) — one-time chat-list scanning, contextual action matching, safe clicks, and persisted progress.
- [Page Health Monitoring](docs/PAGE_HEALTH_MONITORING.md) — error pages, logged-out profiles, read-only monitoring of open windows.
- [Error Classification](docs/ERROR_CLASSIFICATION.md) — categories, recovery actions, bounded loop recovery.
- [Resource Monitoring](docs/RESOURCE_MONITORING.md) — sustained-load findings and adaptive idle sleep.
- [Crash Recovery](docs/CRASH_RECOVERY.md) — session marker, second-instance guard, startup repair.
- [Shutdown and Temporary-File Cleanup](docs/SHUTDOWN_AND_CLEANUP.md) — safe shutdown order, exact cleanup scope.
- [Log Rotation](docs/LOG_ROTATION.md) — bounded, compressed log history.
- [Dashboard](docs/DASHBOARD.md) — read-only status view.
- [Diagnostics Guide](Diagnostics/README_BN.txt) — diagnostic events, reports, privacy, and support bundle.
- [Changelog](CHANGELOG.md) — project changes and release notes.
- [Version](VERSION.txt) — current documented version.

Some older documentation filenames retain the _BN suffix for compatibility, but their contents are written in English.

## Main Files

| File | Purpose |
|---|---|
| Chrome_Opener.py | Main monitor: opens profiles one at a time, verifies pages, detects limits, schedules reopens, scans chats, monitors health. Windows-only glue around the modules below. |
| Chrome_Opener_Dashboard.py | Read-only status view (`py Chrome_Opener_Dashboard.py [--watch]`). |
| Chrome_Opener_Close_All.py | Requests normal closure of visible windows of the selected Chrome installation (warns if the monitor is running). |
| Chrome_Opener_Shut_Down.py | Stops the monitor, closes Chrome normally, cleans eligible old temp files, then requests a normal Windows shutdown. |
| Analyze_Diagnostics.py | Builds a readable report from Diagnostics/events.jsonl (`--include-archive` adds compressed history). |
| Health_Check.py | Read-only repository/installation self-check (`py Health_Check.py`). |
| profile_identity.py | Stable profile identity and legacy-tag resolution. |
| duplicate_profile_guard.py | Cross-process per-profile launch lock and running-profile detection. |
| state_recovery.py | Validates persisted state and recovers from the backup file. |
| scheduler_core.py | Which profile is next, which saved reset times are due, time until the next event. |
| profile_manager.py | Per-profile status, one-at-a-time guard, processed/pending tracking. |
| page_load.py | Page-load verification state machine (readable + stable before any decision). |
| limit_detection.py | Usage-limit phrases and classification (limit / not_limit / uncertain). |
| reset_time.py | Reset-time parsing, validation and the reopen decision. |
| retry_policy.py | Classified, bounded retry schedules and parking. |
| chat_action_rules.py | Contextual matching rules for Continue / Try again controls. |
| page_health.py | Page-health classification and false-alarm confirmation. |
| error_classes.py | Error categories, recovery actions and the bounded error budget. |
| resource_monitor.py | Sustained resource findings and adaptive idle sleep. |
| crash_recovery.py | Session marker, second-instance guard and startup repair. |
| shutdown_coordination.py | Stop-request file and process checks used by the shutdown script. |
| log_rotation.py | Size-based log rotation, compressed bounded archives, event throttling. |
| dashboard.py | Status snapshot builder and text renderer. |
| Chrome_Opener.bat | Legacy launcher for the main script (not required: use `py Chrome_Opener.py`). |
| Chrome_Opener_Close_All.bat | Legacy launcher for the close-all utility. |
| Chrome_Opener_Shut_Down.bat | Legacy launcher for the shutdown utility. |
| Analyze_Diagnostics.bat | Legacy launcher for the diagnostics analyzer. |
| tests/test_chat_action_rules.py | Tests: Continue / Try again rules. |
| tests/test_crash_recovery.py | Tests: crash detection and repair. |
| tests/test_dashboard.py | Tests: dashboard and viewer script. |
| tests/test_duplicate_profile_guard.py | Tests: duplicate launch protection. |
| tests/test_error_classes.py | Tests: error classification. |
| tests/test_health_check.py | Tests: the health check itself. |
| tests/test_limit_close_persistence.py | Tests: reset time saved before closing; close retries (stub-based). |
| tests/test_limit_detection.py | Tests: limit detection rules. |
| tests/test_log_rotation.py | Tests: log rotation. |
| tests/test_page_health.py | Tests: page-health rules. |
| tests/test_page_health_integration.py | Tests: open-window health monitor (stub-based). |
| tests/test_page_load.py | Tests: page-load verification. |
| tests/test_profile_identity.py | Tests: profile identity. |
| tests/test_profile_manager.py | Tests: processing manager. |
| tests/test_reset_time.py | Tests: reset-time parsing and boundaries. |
| tests/test_resource_monitor.py | Tests: resource findings and timing helpers. |
| tests/test_retry_policy.py | Tests: retry policy and scheduler. |
| tests/test_safe_shutdown_structure.py | Tests: shutdown wiring and the no-force rule. |
| tests/test_scheduler_core.py | Tests: scheduling decisions. |
| tests/test_shutdown_coordination.py | Tests: shutdown coordination. |
| tests/test_state_recovery.py | Tests: state validation and backup fallback. |
| tests/test_workflow_simulation.py | Tests: 120-profile sequential workflow simulation. |

Runtime files created next to the scripts (not part of the source; not for committing): `profile_state.json` (+ `.bak`) saved schedules, `activity_log.txt` human log, `Diagnostics/events.jsonl` structured events, `Diagnostics/archive/` compressed history, `session.json` crash marker, `status.json` dashboard snapshot, `shutdown.request` stop request.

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
5. Watch progress with `py Chrome_Opener_Dashboard.py --watch` (read-only) or read activity_log.txt.
6. To stop for the night: run `py Chrome_Opener_Shut_Down.py`. It first asks the monitor to save its state and stop, then closes Chrome normally, cleans old temp files and requests a normal Windows shutdown.
7. To check the installation at any time: `py Health_Check.py`.

Only one monitor can run at a time: a second copy refuses to start.

## Important Safety Notes

- The scripts identify the target Chrome installation by executable path; other Chrome channels/installations are intended to be left alone.
- Chrome windows are asked to close with the normal Windows WM_CLOSE message. The scripts do not send keystrokes to approve Save/Leave prompts.
- The shutdown script cancels the shutdown sequence if a visible target Chrome window remains after the close timeout.
- Temporary cleanup is limited to verified current-user AppData/Local/Temp content older than 24 hours. It does not clean the entire PC.
- Locked files, symbolic links, inaccessible entries, and files that cannot be removed are skipped.
- Windows shutdown is requested without the /f force-close option; other applications are not deliberately force-closed.
- Keep backups of profile_state.json and important logs. Do not manually remove profile data unless you understand the consequences.

## Testing Status

Run all unit tests:

~~~text
py -m unittest discover -s tests -v
~~~

The suite covers the logic modules, a 120-profile workflow simulation, file-based tests (state, logs, rotation), stub-based tests of the glue code, and real runs of the dashboard script. **It does not replace a Windows integration test.** The following has never been exercised by an automated test and must be checked on the target PC: Chrome UI Automation and window handling, limit-message detection on live Claude pages, the Continue / Try again scan, reopening at a reset time, console-close and shutdown behavior, and recovery after a real crash. Always save your work before testing shutdown.
