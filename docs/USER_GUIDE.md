# User Guide

## 1. Before You Start

Use a Windows 10/11 PC with Google Chrome and Python installed. Python 3.10 or later is recommended.

Open Command Prompt and install the dependencies:

~~~bat
py -m pip install psutil uiautomation
~~~

If the py command is unavailable, install Python from the official Python distribution and enable the Python Launcher during setup.

## 2. Keep the Toolkit Together

Keep the Python scripts, helper modules, tests, profile_state.json, and activity_log.txt in the same toolkit folder. Do not move or delete the state and log files while the monitor is running.

## 3. Start Monitoring

1. Save any work in Chrome.
2. (Optional) Run `py Chrome_Opener_Close_All.py` to close existing windows of the target Chrome installation before a fresh start.
3. Run `py Chrome_Opener.py`.
4. The monitor opens one profile, waits for its page to become readable and stable, inspects it, and only then proceeds to the next profile. It processes every detected profile in order; there is no seven-window cap or fixed profile-count cap.
5. A profile with no detected limit remains open. A limited profile is normally closed and its reset time is saved for a later individual reopen.
6. After the last profile has been inspected, the initial pass does not restart from the first profile. Only profiles with saved reset times are eligible for later reopen attempts.
7. After a profile's current page is verified, the toolkit checks its Claude chat list for eligible Continue / Try again actions. It waits for each chat to become readable and stable, checks each saved chat title once, and records progress so completed chats are not reopened after a restart.
8. Check activity_log.txt for sequential inspection, detected limit messages, Continue / Try again actions, and reopen schedules.

Closing existing Chrome windows before starting is recommended because Chrome may ignore new command-line flags when an existing Chrome process is already running.

## 4. Close Chrome

Run `py Chrome_Opener_Close_All.py`. The utility sends a normal close request to visible windows belonging to the target Chrome executable. It does not automatically answer save or confirmation dialogs.

If a dialog remains, review it yourself and choose the appropriate action.

## 5. Clean Temporary Files and Shut Down

Run `py Chrome_Opener_Shut_Down.py` only after saving your work.

The utility:
- Requests normal closure of target Chrome windows.
- Cancels the operation if a visible target Chrome window remains after the timeout.
- Attempts to remove eligible temporary files older than 24 hours from the verified current-user Temp directory.
- Requests normal Windows shutdown without force-closing other applications.

It does not clean the entire PC. Read Shutdown and Temporary-File Cleanup for the precise scope.

## 6. Read Logs and Diagnostics

- activity_log.txt: human-readable operational events.
- Diagnostics/events.jsonl: structured diagnostic events.
- Run `py Analyze_Diagnostics.py` to generate Diagnostics/diagnostics_report.txt.

See the Diagnostics Guide in Diagnostics/README_BN.txt.

## 7. Troubleshooting

### The scripts say a Python package is missing
Run:

~~~bat
py -m pip install psutil uiautomation
~~~

### Continue / Try again is not detected
- Confirm the chat scan is not already marked complete in profile_state.json.
- Check activity_log.txt for chat-list load, conversation load, and action-click verification messages.
- Claude's current UI Automation labels and layout must match the documented contextual rules; a page-header Continue button is intentionally ignored.
- A failed or unreadable chat remains pending and may be retried after 15 minutes; already inspected chats are skipped.

### Claude's limit message is not detected
- Restart the monitor after updating the code.
- Close existing Chrome windows and relaunch through the toolkit.
- Check the exact text exposed by the accessibility tree and inspect the logs.
- Read the Limit Detection and Reset-Time Parsing guide.

### The reopen time seems wrong
Check whether the message included a calendar date, whether the PC clock/time zone is correct, and whether the parser used the five-hour fallback. Check the log before assuming the reset time was parsed correctly.

### Shutdown does not happen
A visible Chrome window may still be open, or another Windows application may block shutdown to protect unsaved work. The utility deliberately does not force-close applications.

## 8. Data and Privacy

The diagnostic logger is designed not to store the full text of web pages or chats. Diagnostic records may still contain profile labels, window handles, timestamps, event names, and error details. Review logs before sharing them.

Do not share browser profile folders, cookies, authentication files, or personal documents when reporting an issue.
