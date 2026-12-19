# Resource Monitoring (Phase 13)

The Toolkit **observes and reports**. It never terminates, suspends or restarts
any process, and it does not throttle Chrome. Decisions are made in
`resource_monitor.py` (pure, unit-tested); `sample_resources()` in
`Chrome_Opener.py` only collects numbers with `psutil`.

## What is sampled

Every 30 seconds (cheap, non-blocking): system CPU %, system RAM %, this
Toolkit's memory and CPU, and the total memory of the selected Chrome channel's
processes. The latest values are appended to the 5-minute heartbeat log line.

## What is reported as abnormal

Only sustained patterns, never a single spike:

| Finding | Condition |
|---|---|
| `system_cpu` | CPU above 90% for 10 consecutive samples (5 minutes) |
| `system_ram` | RAM above 92% for 4 consecutive samples |
| `toolkit_memory` | Toolkit above 500 MB |
| `toolkit_memory_growth` | Toolkit grew more than 200 MB across 20 samples (possible leak) |
| `toolkit_cpu` | Toolkit above 30% of a core for 10 samples (it should be mostly idle) |
| `chrome_memory_growth` | Chrome grew more than 3000 MB across 20 samples |

A finding is logged once as `RESOURCE WARNING`, repeated at most every 30
minutes while it persists, and `Resource condition cleared` is logged when it
ends. Structured events: `resource_finding`, `resource_recovered`. The existing
launch gate (no new profile launches while CPU > 65% or RAM > 80%) is unchanged.

## Less background activity

- **Adaptive idle sleep.** A cycle that did no work (nothing inspected, no
  health check, no scan, nothing reopened) sleeps 1 to 5 seconds, aiming for the
  next scheduled event (reopen time, backoff end, close retry, chat-scan retry),
  instead of polling every 0.35 s. Cycles that do work keep the 0.35 s interval.
  Ctrl+C reacts within the sleep.
- **The process scan is lazy.** Before 1.9.0 the full Chrome process list was
  walked every cycle after the initial pass just to learn which profiles were
  running. It is now only walked when a saved reset time has actually become due.

## Limits

Thresholds are conservative defaults in `Thresholds`; they have not been tuned on
a real machine. Verified by unit tests only (the sampling code itself needs
Windows + Chrome).

## Tests

`py -m unittest tests.test_resource_monitor -v`
