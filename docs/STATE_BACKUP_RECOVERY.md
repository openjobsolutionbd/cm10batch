# State Backup and Recovery

## Purpose

The toolkit persists per-profile reopen schedules and launch backoff values in
`profile_state.json`, with `profile_state.json.bak` as a last-known-good copy.
Version 1.0.7 adds startup recovery from that backup.

## Startup recovery order

1. Read and validate `profile_state.json`.
2. If the primary file is missing, unreadable, invalid JSON, or fails schema
   validation, read and validate `profile_state.json.bak`.
3. If the backup is valid, restore schedules from it and record
   `state_recovered_from_backup` in `Diagnostics/events.jsonl`.
4. If neither file is valid, start with an empty in-memory schedule, log the
   recovery failure, and leave both files untouched for manual inspection.

A valid primary file always takes precedence over the backup.

## Validation

The state document must be a JSON object keyed by non-empty profile-folder
names. Each profile value must be an object. Optional `reopen_at` and
`backoff_until` values must be null or ISO-formatted datetime strings.
Optional `pending_reset_at` (version 1.0.10) is validated like `reopen_at`; state files without it stay valid. It holds a detected reset time whose window has not closed yet.

Optional `batch_complete` must be a boolean. This legacy field name now records
whether the profile has completed its one-time initial inspection, regardless of
whether it was clear or limited. A pending `reopen_at` also implies that the
profile's initial inspection was already completed. Optional
`fail_count` must be a non-negative integer; booleans are rejected.
Unknown fields are ignored for forward compatibility. Older records that omit
optional fields remain supported.

Validation is performed on the entire document before any record is restored,
so malformed records cannot cause partial schedule restoration.

## Protecting the backup during saves

Before copying the primary file to the backup path, the save routine validates
the primary document. If invalid, it does not overwrite the existing backup
and records `state_backup_preserved`. The existing atomic temporary-file write
and replace process remains in place.

When the primary is valid, it can replace the previous backup before the new
state is atomically promoted to the primary path. If the backup copy fails,
the primary save is still attempted and the failure is recorded.

## Diagnostics

- `state_recovered_from_backup`: startup recovered from the backup.
- `state_recovery_failed`: neither primary nor backup could be loaded.
- `state_backup_preserved`: invalid primary was not copied over the backup.
- `state_backup_failed`: copying a valid primary to the backup failed.

Diagnostics record error descriptions and filenames, not browser page contents.

## Tests

~~~text
py -m unittest discover -s tests -p "test_state_recovery.py" -v
py -m unittest discover -s tests -v
~~~

These tests do not replace Windows integration testing with the real Chrome
monitor and filesystem.
