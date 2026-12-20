# Architecture (for developers and maintainers)

This document describes what the repository **actually contains** as of version
1.14.0. Where a behavior is not proven on real Windows + Chrome, it says so.

## 1. Purpose

The Toolkit opens the configured Chrome profiles of the **Windows PC it runs on**
one at a time, loads `https://claude.ai/new` in each, decides whether a Claude
usage limit is showing, and:

- **no limit** - the profile is marked inspected and its window stays open;
- **limit** - the reset time is read, validated and saved, the window is closed
  normally, and that profile alone is reopened after the reset time.

It is deterministic automation (Windows UI Automation, Win32 window messages,
`psutil`). There is no AI model, no network service and no forced process kill.

## 2. Layers

```
Chrome_Opener.py         Windows glue + main loop (UI Automation, launching, closing, state I/O)
  |- decision modules    pure Python, unit-tested, no Windows code
  |    scheduler_core, profile_manager, page_load, limit_detection, reset_time,
  |    retry_policy, page_health, chat_action_rules, error_classes, resource_monitor,
  |    crash_recovery, shutdown_coordination, log_rotation, dashboard
  |- safety modules      profile_identity, duplicate_profile_guard, state_recovery
Chrome_Opener_*.py       utilities: Close_All, Shut_Down, Dashboard
Analyze_Diagnostics.py   report from the diagnostics log
Health_Check.py          read-only self-check
```

Rule of thumb: **decisions live in the pure modules, side effects live in
`Chrome_Opener.py`.** That keeps the risky Windows code small and the logic
testable on any machine.

## 3. Main execution flow (`Chrome_Opener.py`)

Startup:

1. Detect profiles (`Default`, `Profile 1`, `Profile 2` ... sorted numerically; no
   limit on the count) in the Chrome user-data folder of the selected channel.
2. Session check (`crash_recovery`): refuse to start if another Toolkit is alive;
   report a crash or an error stop of the previous run; write `session.json`.
3. Load `profile_state.json` (validated; `.bak` fallback), clamp implausible saved
   times, re-attach still-open Chrome windows, repair interrupted operations, log the
   resume position. The initial pass is **never restarted**.
4. Install the console-close handler; create the `ProcessingManager`.

Each cycle (inside a guarded loop):

1. Stop check: shutdown request or console close -> leave the loop (state saved).
2. Sample resources (every 30 s); refresh the session marker (30 s).
3. **If a profile is current (still unverified) it is inspected again first.**
4. Otherwise the next uninspected profile (`scheduler_core.next_pending_profile`,
   skipping profiles in launch backoff) is inspected.
5. After the initial pass: an open, unverified profile; else a read-only health
   check of one open window (every 60 s); else a pending chat scan; else a profile
   whose saved reset time is due is reopened - **individually**.
6. Heartbeat (5 min), status snapshot (5 s), then an adaptive sleep: 0.35 s after
   work, 1-5 s when idle (never past the next scheduled event).

One inspection (`inspect_profile_once`):

launch or attach -> `wait_for_page_or_limit` (readable **and** stable, slow pages
get more time, hung windows never verify) -> limit classification
(`limit_detection`) -> page health (`page_health`) ->

| Result | Effect |
|---|---|
| limit | reset time decided (`reset_time`) and saved as `pending_reset_at` **first**, window closed normally, `reopen_at` set, profile marked inspected |
| clear | marked inspected, window stays open, one-time chat scan (Continue / Try again) |
| attention (logged out) | marked inspected but **not clear** (`health_issue`), queue moves on |
| unverified (unreadable, unstable, error page, hung, uncertain wording) | profile stays current; nothing else starts until it is verified |
| launch failure | classified, bounded backoff, parked after repeated failures; other profiles continue |

## 4. State

| File | Content | Written by |
|---|---|---|
| `profile_state.json` (+ `.bak`) | per profile: `reopen_at`, `pending_reset_at`, `backoff_until`, `fail_count`, `batch_complete` (legacy name: "initial inspection done"), `health_issue`, chat-scan fields | Toolkit, atomically, validated on load |
| `session.json` | pid, start, last seen, error text | Toolkit; removed on a normal stop |
| `status.json` | dashboard snapshot | Toolkit; read by the dashboard |
| `shutdown.request` | stop request | Shut_Down script; read and removed by the Toolkit |
| `activity_log.txt`, `Diagnostics/events.jsonl`, `Diagnostics/archive/` | logs | Toolkit |

In-memory only: per-kind retry counters, unverified timers, close-retry times.
`batch_complete` keeps its old name only for state-file compatibility.

## 5. Module responsibilities

| Module | Responsibility |
|---|---|
| `scheduler_core` | next profile, unverified profile, due reopens (lazy process scan), time to next event |
| `profile_manager` | per-profile status, one-at-a-time guard, no duplicate initial inspection |
| `page_load` | readable + stable verification, slow-page extension, timeouts = unverified |
| `limit_detection` | phrase list, `limit` / `not_limit` / `uncertain` |
| `reset_time` | parse, validate (ambiguity, horizon, date boundaries), reopen decision, clamp saved times |
| `retry_policy` | temporary vs permanent, backoff schedules, parking |
| `page_health` | error page / challenge / empty / logged-out classification, two-sighting confirmation |
| `chat_action_rules` | exact-label, contextual matching of Continue / Try again controls |
| `error_classes` | categories, recovery actions, `ErrorBudget` |
| `resource_monitor` | sustained-load findings, adaptive sleep |
| `crash_recovery` | session marker, crash detection, repair of interrupted limit closes |
| `shutdown_coordination` | stop-request file, process check, bounded wait |
| `log_rotation` | rotation, compression, bounded archives, event throttle |
| `dashboard` | snapshot and text rendering |
| `profile_identity`, `duplicate_profile_guard`, `state_recovery` | window-to-profile identity, per-profile launch lock, state validation and backup |

## 6. Hard rules (enforced by tests and `Health_Check.py`)

No force-kill (no `taskkill`, `kill`, `terminate`, `/f`); no AI/model libraries; no
fixed profile count or batch size; no parallel profile launching; an unreadable,
unstable, errored or uncertain page is never "clear"; a clear profile is never
reopened by the scheduler; every limited profile has its reset time saved.
Existing `.bat` launchers are legacy; no new ones are created and none are needed.

## 7. Configuration

Constants at the top of `Chrome_Opener.py` and in the pure modules; there is no
config file. Notable values: `TARGET_URL` (`https://claude.ai/new`), poll interval
0.35 s, page wait 30 s (up to 120 s while progressing), `LIMIT_MAX_PAGE_NODES` 100,
heartbeat 300 s, launch gate CPU > 65% / RAM > 80%, chat-scan retry 900 s,
`CHAT_SCAN_MAX_ITEMS` 1000. Chrome is launched with accessibility flags so page
text is readable (see the comments next to `CHROME_EXTRA_FLAGS`).

## 8. Testing

`py -m unittest discover -s tests -v` (all tests) and `py Health_Check.py`.
Categories: pure-logic tests; file-based tests with temporary folders; stub tests
that load functions from `Chrome_Opener.py` with `ast` and fake Windows helpers; a
120-profile workflow simulation on a fake clock; real runs of the dashboard script.
The glue code itself (UI Automation, `ctypes`, real Chrome) is not run by any
automated test.

## 9. Version history

See `CHANGELOG.md`. Phases: 1 identity, 2 duplicate guard, 3 state backup, 4
sequential scheduler (1.0.9, hardened in 1.0.10), 5 processing manager (1.1.0),
6 page load (1.2.0), 7 detection (1.3.0), 8 reset time (1.4.0), 9 retry (1.5.0),
10 Continue / Try again (1.6.0), 11 page health (1.7.0), 12 error classes (1.8.0),
13 resources (1.9.0), 14 crash recovery (1.10.0), 15 safe shutdown (1.11.0),
16 log rotation (1.12.0), 17 dashboard (1.13.0), 18 final check (1.14.0).

## 10. Known limitations and open decisions

- **Not validated on real Windows + Chrome.** Every release so far was verified by
  unit, file-based, stub and simulation tests only.
- The scanner depends on Claude's current English page text and accessibility
  labels; wording changes need an update in `limit_detection.py`,
  `page_health.py` or `chat_action_rules.py`.
- An open window that later shows a limit is **reported** (`limit_visible`) but not
  closed automatically; reopening follows saved reset times only. Whether to close
  such windows is an undecided product question.
- A page that never stops changing stays unverified (the Toolkit refuses to guess).
- Times are naive local time; daylight-saving and time-zone changes are not
  specially handled.
- Chat scanning needs the profile window to come to the front briefly and sends one
  Ctrl+W to close its own temporary tab.
- `profile_state.json`, logs and `activity_log.txt` of an earlier session are
  tracked in the repository; they are personal runtime data and should be removed
  from version control by the owner.
