# Page Load Verification (Phase 6)

## Rule

A profile may only be called **clear** or **limited** from a page that was fully
read. The decision logic is in `page_load.py` (`PageLoadVerifier`, no Windows
code) and is used by `wait_for_page_or_limit()` in `Chrome_Opener.py`.

## How a page is verified

The page is polled (about every 0.3 s). For each poll the verifier receives:
whether the window still exists, whether Windows reports it as not responding,
the limit text (if any), whether the page was readable, and a signature of the
visible text.

| Situation | Result |
|---|---|
| Limit text found | `limit` immediately. |
| Readable and the signature identical for 2 consecutive reads | `clear`. |
| Content still changing, or not yet readable, before the wait budget ends | keep waiting. |
| Window closed or missing | `window_gone` (unverified; the profile is retried later). |
| Window not responding (Windows "hung" state) | keep waiting; never verified; times out after the hard cap. |
| Wait budget used up without a stable readable page | `timeout` = **unverified**, never clear. |

## Slow connections

The normal wait is 30 seconds. If the page is still visibly progressing (its
text changed within the last 10 seconds) the wait is extended, up to 120 seconds
in total. A blank or frozen page is not extended. The first time a wait is
extended, a log line and a `page_load_slow` diagnostic event are written.

## What changed from 1.1.0

Before 1.2.0, a page that could be read but did not become stable within
30 seconds was returned as readable and treated as clear. It is now returned as
unverified, so the profile stays current and is rechecked. Reasons recorded in
the `page_load_timeout` diagnostic event: `page_not_readable`, `page_not_stable`,
`page_still_changing_at_wait_limit`, `window_not_responding`.

## Known limitation

A page that never stops changing (for example continuous animation text) will
stay unverified and block the queue, because the Toolkit refuses to guess.
Real-page behaviour on Windows has not been validated yet.

## Tests

`py -m unittest tests.test_page_load -v` (simulated polls with a fake clock).
