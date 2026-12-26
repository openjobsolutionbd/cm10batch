# Log Rotation (Phase 16)

File helpers are in `log_rotation.py` (tested with real temporary files). The
Toolkit applies them to its two logs.

## Files

| File | Purpose | Limit |
|---|---|---|
| `activity_log.txt` | human-readable log | entries older than 3 days are removed (unchanged); also archived when it passes **2 MB** |
| `Diagnostics/events.jsonl` | structured events | archived when it passes **5 MB** |
| `Diagnostics/archive/` | compressed history (`events_<time>.jsonl.gz`, `activity_<time>.txt.gz`) | at most **10 files**, **14 days**, **30 MB** total; the newest 2 are always kept |

## How rotation works

1. The active file is renamed into the archive folder (atomic), so new log lines
   simply start a fresh file; nothing written is lost.
2. It is compressed (gzip). If compression fails, the renamed file is kept
   uncompressed rather than deleted.
3. Same-second rotations get a counter and never overwrite each other.
4. Archives beyond the age, count or total-size limit are deleted oldest first
   (hourly, and at startup). Partial `.part` files are never touched.
5. **Older versions** left uncompressed `events_*.jsonl` files next to
   `events.jsonl`; on first start they are moved into `archive/` and compressed.

## Less noise

- `state_saved` (written on every save) is recorded at most once a minute, or
  immediately when the save needed a retry.
- Repeating warnings are already throttled elsewhere (close failures every 5
  minutes, resource warnings every 30 minutes, unverified-page notices every 5
  minutes).
- Every human log line is still mirrored as a `log` event in `events.jsonl` so a
  diagnostics file is self-contained.

## Reading history

`py Analyze_Diagnostics.py` summarises the active file. Add `--include-archive` to
include the compressed archive as well.

## Limits

Page text is never logged. Rotation checks run on every 50th log line and on
every diagnostic write, so a file can exceed its limit by a small amount before it
rotates. Verified by unit tests with real temporary files.

`Diagnostics/archive/` is listed in `.gitignore`.

## Tests

`py -m unittest tests.test_log_rotation -v`
