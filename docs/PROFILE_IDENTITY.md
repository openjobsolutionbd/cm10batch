# Profile Identity Protection

## Purpose

A Chrome window must remain associated with the same Chrome profile even if the order returned by the profile-folder scan changes. An array position is not a durable identity: the index for a folder can change when profiles are added, removed, or enumerated differently.

## Stable window tag

Newly launched and recognized manual windows receive a Win32 window property whose name includes the Chrome profile folder, such as:

- `ClaudeAutomationProfileIdentity:Default`
- `ClaudeAutomationProfileIdentity:Profile 3`

The tag is stored on the window itself, so it remains available to a later monitor process while that window stays open. Reconnection searches for the exact profile-folder identity rather than looking up a saved list index.

## Legacy compatibility

Older toolkit versions stored an integer under the property name `ClaudeAutomationProfileIndex`. The current version still reads that property for compatibility, but it does not trust the old index by itself. It checks the owning Chrome process command line for `--profile-directory` and reconnects only when that folder matches the profile currently at the legacy index.

If the legacy tag and Chrome process disagree, or the process identity cannot be verified, the window is left unassigned instead of risking attachment to the wrong profile.

## Manual windows

The existing best-effort manual-window recognition remains based on an unambiguous Chrome display name. When a match is found, the stable profile-folder tag is applied. If the Win32 tag cannot be written, a diagnostic event is recorded.

## Scope boundaries

This release changes only profile/window identity handling. It does not change:

- Batch size or concurrent profile limits.
- Reset-time parsing or scheduling.
- Page-load checks or limit-message detection.
- Chrome window close behavior.
- Resource monitoring, retry timing, or shutdown behavior.

## Tests

Run the platform-independent identity tests from the repository root:

~~~text
py -m unittest discover -s tests -v
~~~

The tests cover stable identity across reordered profile lists, extraction of Chrome's profile-directory command-line argument, and safe validation of legacy index tags.

These unit tests do not replace an end-to-end test on Windows. Keep two or more profiles open, restart the monitor while the windows remain open, and confirm each window reconnects to its original profile. Also test after adding or removing a profile folder so the profile enumeration order changes.
