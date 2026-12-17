# Chrome Opener Toolkit

**Current documented version:** 1.0.4  
**Platform:** Windows 10/11  
**Primary browser:** Google Chrome  
**Status:** Active development; Windows end-to-end validation is still required.

Chrome Opener Toolkit opens and monitors selected Chrome profiles, detects known Claude usage-limit messages, and schedules a profile to be reopened after the detected reset time. It also includes utilities to close Chrome windows, request a safe Windows shutdown, and summarize diagnostic logs.

> This project uses Windows UI Automation and Win32 window APIs. Behavior can vary with Chrome, Windows, Claude's page structure, and accessibility-tree changes.

## Documentation

- [User Guide](docs/USER_GUIDE.md) — installation, setup, normal operation, and troubleshooting.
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
3. Close existing Chrome windows with Chrome_Opener_Close_All.bat before starting a fresh monitoring session. This allows the Chrome accessibility/rendering launch flags to take effect.
4. Run Chrome_Opener.bat.
5. Review activity_log.txt for detected limit messages and scheduled reopen times.
6. To close Chrome normally, run Chrome_Opener_Close_All.bat.
7. To clean eligible temporary files and request shutdown, run Chrome_Opener_Shut_Down.bat.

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

The repository changes have been reviewed at source level, and the dated reset-time expression has been checked against the example wording:

~~~text
Your usage limit resets Dec 18 at 3:40 AM.
~~~

This is not equivalent to a full Windows integration test. The following still require testing on the target PC:

- Chrome UI Automation tree behavior and detection in a real Claude session.
- Reset-time parsing using the exact text exposed by Chrome's accessibility tree.
- Profile scheduling across midnight and after the reset buffer.
- Safe cleanup behavior with locked files, nested folders, and junction/symlink edge cases.
- Graceful Windows shutdown behavior when other applications have unsaved work.

Always save work before testing shutdown. See the individual guides for details.
