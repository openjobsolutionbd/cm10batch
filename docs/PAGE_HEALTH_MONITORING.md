# Page Health Monitoring (Phase 11)

A **usage limit** is not a health problem, and a health problem is **never
reported as clear**. Health rules live in `page_health.py` (pure, unit-tested,
deterministic text rules - no AI).

## At inspection time

After a page is verified readable and stable and **no usage-limit message** was
found, `classify_page()` decides whether it is healthy:

| Status | Meaning | What the Toolkit does |
|---|---|---|
| `network_error` | Chrome error page ("This site can't be reached", `ERR_...`, offline) | **Blocking**: profile stays unverified and is re-read. |
| `browser_error` | "Aw, Snap!", "Page unresponsive", "This page isn't working" | Blocking, as above. |
| `security_challenge` | "Just a moment...", "Verify you are human" | Blocking; it often resolves itself. |
| `window_not_responding` | Windows reports the window as hung | Blocking. |
| `empty_or_unreadable` | Fewer than 3 named page nodes | Blocking. |
| `login_required` | Small page offering "Continue with Google / email" | **Attention**: the profile is marked inspected but **not clear** (`health_issue`), the window stays open, a `NEEDS ATTENTION` line is logged, and the queue moves on so one logged-out profile cannot block the rest. |

Blocking problems follow the normal unverified rules (`RETRY_BEHAVIOR.md`): the
profile is not skipped, the log repeats at most every 5 minutes, and
`NEEDS ATTENTION` appears after 30 minutes. In-chat wording such as "Something
went wrong" is **not** a page-health problem; it belongs to the Try again feature.

## Open windows (read-only monitoring)

After the initial pass, one already-open, already-inspected profile window is
health-checked about every 60 seconds, in turn. This check only **reads**: it never
launches, clicks, reloads or closes anything.

- A problem is recorded in `health_issue` only after it is seen on **two
  consecutive checks** of the same window (no false alarms from a page that is just
  reloading). Recovery is recorded immediately.
- A usage-limit message that appears on an open window is reported as
  `limit_visible` (`NEEDS ATTENTION`) but **not acted on**: the Toolkit still
  schedules reopening only from saved reset times. Whether such a window should be
  closed automatically is a product decision that has not been made.
- Events: `page_health_attention`, `page_health_change`.

`health_issue` is persisted (optional string) and validated on load; older state
files stay valid. The processing manager reports such profiles as `attention`.

## Known limitations

- Phrase lists are English and based on Chrome's and Claude's current wording.
- A login page is recognised only when small and offering Google/e-mail sign-in.
- Verified by unit and stub tests only; no Windows end-to-end validation yet.

## Tests

`py -m unittest tests.test_page_health tests.test_page_health_integration -v`
