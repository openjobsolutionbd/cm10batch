# Diagnostics Guide

## What Is Logged

When Chrome_Opener.py is running, diagnostic events are appended to Diagnostics/events.jsonl. Depending on the event, records can include:

- Session start and stop events.
- Window scan timestamps, outcomes, and durations.
- Whether a page Document control was found and how many named page nodes were read.
- UI Automation scan failures and individual node-read errors.
- Reset-time parsing outcomes, parsed values, and fallback decisions.

## Generate a Human-Readable Report

1. Run Analyze_Diagnostics.bat.
2. The report is written to Diagnostics/diagnostics_report.txt.
3. Review the report together with activity_log.txt and events.jsonl when troubleshooting.

The analyzer summarizes scan outcomes, scan durations, reset decisions, fallback counts, and UI scan/fatal errors.

## Privacy and Retention

- The diagnostic logger is designed not to store complete web-page text or chat content.
- Profile labels/names, window handles, timestamps, event types, and error details may be recorded.
- Diagnostic logging failures should not stop the main monitoring loop.
- When the JSONL log exceeds 5 MB, the previous log is archived with a date suffix; the archive is not automatically deleted.
- Review logs before sharing them because operational metadata can still be sensitive.

## Troubleshooting Guidance

- Many unreadable scans: check Chrome accessibility, UI Automation, page loading, and whether Chrome was launched with the expected flags.
- High scan durations: reduce the number of concurrent profiles or investigate slow windows.
- Many reset fallbacks: inspect the exact reset wording exposed to the scanner and improve the parser only after confirming the wording.
- Repeated exceptions: include the report and relevant diagnostic events in a bug report.

## What the Report Does Not Do

The report identifies patterns that may help locate a problem. It does not automatically repair code, change settings, or prove the root cause. Review the source events before changing the implementation.
