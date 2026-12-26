# Claude Usage-Limit Detection and Reset-Time Parsing

## Purpose

The monitor scans the accessibility tree of each tracked Chrome window. It looks for known Claude usage-limit messages and, when a reliable reset time is available, schedules that profile to be retried after the reset time plus a safety buffer.

This feature depends on the text exposed by Chrome's Windows UI Automation tree. It does not inspect Claude's private APIs or account data.

## Known Message Phrases

The current high-confidence phrase list includes:

- Upgrade to keep chatting
- out of free
- free messages return
- your usage limit resets
- hit your limit
- reached your limit
- reached your usage limit
- reached the limit
- out of messages
- message limit

Matching is case-insensitive. Claude may change its wording or page layout; new phrases should be added only after checking that they do not commonly occur in ordinary conversation text.

## Large-Page Safeguard

A generic limit-like phrase found deep inside a large chat page may be part of a user's conversation rather than an actual limit banner. The monitor therefore has a page-size safeguard based on the number of named UI Automation nodes found under the page's Document control.

The exact phrase "your usage limit resets" is currently treated as a trusted status-banner phrase and can bypass that large-page safeguard. This exception was added for Claude's usage-limit banner, which may appear in a page whose accessibility tree contains many nodes.

This is a deliberate trade-off:
- It helps detect the exact Claude banner even on a large chat page.
- It increases the importance of keeping the trusted phrase specific.
- Do not add broad phrases such as "limit" or "reset" to the trusted list.

## Reset-Time Formats

The parser supports:
- Clock times such as "resets at 4:30 PM".
- Hour-only times such as "resets at 5 AM".
- Relative durations such as "try again in 2 hours" or "available in 30 minutes".
- Calendar-date wording such as "Your usage limit resets Dec 18 at 3:40 AM."

For a calendar date:
- Month names may be abbreviated or written in full.
- The day number is read from the message.
- If the message does not include a year, the computer's current local year is used.
- The time is interpreted using the computer's local time zone because the script uses the local system clock.

The current example is expected to parse as December 18 at 3:40 AM when the computer's local current year is 2026.

## Scheduling Buffer and Fallback

The main script currently defines:
- RESET_BUFFER_MINUTES = 10
- DEFAULT_REOPEN_WAIT_HOURS = 5
- RETRY_BACKOFF_MINUTES = 5

The normal scheduled reopen time is the parsed reset time plus the 10-minute buffer. If parsing fails, the script uses the configured five-hour fallback. If Claude still reports a limit shortly after the expected reset, the retry/backoff logic can schedule another attempt.

A fallback time is an estimate, not confirmation of the real account reset time.

## UI Automation Scan Behavior

The scanner reads named controls from the Chrome window's UI Automation tree. It continues reading a limited number of controls after finding a phrase so that a separate reset-time control can also be captured. UI Automation may expose the banner and date/time as separate controls, or may change their order.

If the reset time is not captured in the same scan result, the parser may fall back to the default wait. Check activity_log.txt and Diagnostics/events.jsonl rather than assuming a successful detection always means successful time parsing.

## Troubleshooting

1. Confirm the monitor was restarted after updating the script.
2. Close existing Chrome windows and relaunch through the toolkit so the configured accessibility flags are applied.
3. Check activity_log.txt for the detected phrase and the scheduled reopen time.
4. Run Analyze_Diagnostics.bat and inspect the reset-time decision and fallback counts.
5. If detection still fails, capture the exact banner wording and the corresponding diagnostic events. Do not share private chat content unnecessarily.

## Known Limitations

- Claude may change the banner wording, DOM structure, or accessibility tree.
- The script has not been fully validated against every Chrome/Windows configuration.
- The monitor does not guarantee that Claude's displayed reset time is the account's authoritative server-side reset time.
- Local clock or time-zone errors on the PC can affect scheduling.
- The date parser assumes the current local year when the message omits a year; year-boundary wording should be tested carefully.
- UI Automation can fail temporarily or return incomplete data. The monitor should treat unreadable pages as unverified rather than as proof that no limit exists.

## Detection reliability rules (Phase 7, version 1.3.0)

The phrase list and the decision rules now live in `limit_detection.py` (no
Windows code, no AI; plain deterministic text rules covered by
`tests/test_limit_detection.py`). A page is only evaluated after it has been
verified readable and stable (see `docs/PAGE_LOAD_VERIFICATION.md`).

Matching ignores letter case, non-breaking/narrow spaces, repeated whitespace
and typographic apostrophes.

When a phrase is found, `classify_hit()` returns one of three verdicts:

| Verdict | When | What the Toolkit does |
|---|---|---|
| `limit` | The trusted banner ("your usage limit resets"), or a strong phrase on a small page in a short banner-sized text node, or a generic phrase with supporting wording (reset / return / upgrade / try again / until / wait / subscribe / available). | Saves the reset time and closes the window normally. |
| `not_limit` | The page is large (more than 100 named nodes) and the wording is not the trusted banner, or the matching text is a long paragraph (over 200 characters) rather than a banner. | Logs `limit_suspected_false_positive` and treats the page as having no limit. |
| `uncertain` | A generic phrase ("reached the limit", "out of messages", "message limit") on a small page with no supporting wording. | The page is **not** called clear and **not** called limited. It stays unverified and is re-read, because the reset text may not have rendered yet. Event: `limit_uncertain`. |

False clears: an unreadable page, a page that is not yet stable, a not-responding
window and an `uncertain` page are all unverified, never clear.

Known limitation: phrases and thresholds come from observed Claude pages; if the
website's wording changes, `limit_detection.py` is the single place to update.
A page that stays `uncertain` keeps the Toolkit on that profile (it does not skip
ahead); Phase 9 adds bounded retry and clearer escalation.

## Reset-time validation (Phase 8, version 1.4.0)

Parsing and the reopen decision now live in `reset_time.py` (pure; the current
time is passed in, so every date-boundary case is unit-tested in
`tests/test_reset_time.py`). `compute_reopen_time()` in `Chrome_Opener.py` is a
thin wrapper that logs the decision.

**Time zone.** Claude shows reset times in the browser's local zone, which is the
Windows zone the Toolkit runs in. All times are naive local wall-clock times; no
zone conversion is done. If the PC's time zone is changed while profiles are
waiting, saved times are interpreted in the new zone.

**Rejected as invalid or ambiguous** (a flagged fallback of now + 5 hours is used
instead, with `valid=false` in the `reset_time_decision` event and the reason in
the log): a bare clock such as "5:30" without AM/PM, "13:00 PM", minutes above 59,
an impossible date such as "Feb 30", a zero-length duration, a text with no time,
and any reset more than 8 days ahead.

**Decision rules** (every result is in the future and within 8 days):

| Situation | Reopen time |
|---|---|
| Stated time is in the future | stated time + 10 minutes |
| Clock time passed up to 30 minutes ago | now + 5 minutes |
| Clock-only time passed more than 30 minutes ago | next day at that time + 10 minutes (correct across midnight, month and year end) |
| Explicit date that is already past while the page still shows a limit | now + 30 minutes (a day is **not** added to an explicit date) |
| Explicit date without a year (e.g. "Jan 2" read on Dec 31) | next year when the date this year is more than 180 days past |

**Saved times are sanity-checked on startup.** A saved `reopen_at`,
`pending_reset_at` or `backoff_until` that is implausibly far ahead (for example
after the system clock was moved) is pulled back to a sane wait and logged
(`saved_time_clamped`); past values are kept so a due profile reopens.

Daylight-saving changes are not specially handled (naive local time).
