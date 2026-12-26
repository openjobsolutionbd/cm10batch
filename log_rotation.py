"""Phase 16: bounded, organised logs (pure file helpers; no Windows code).

* The active log files stay small: when one exceeds its size limit it is moved aside
  atomically, compressed into `Diagnostics/archive/` and a fresh file starts.
* Archives are bounded by age, count and total size (the newest few are always kept), so
  history stays useful but can never grow without limit.
* Nothing is lost silently: if compressing fails the moved file is kept uncompressed.
* Old uncompressed archives from earlier versions are moved into the archive folder.
"""
import gzip
import os
import shutil
from datetime import timedelta

DEFAULT_MAX_AGE_DAYS = 14
DEFAULT_MAX_FILES = 10
DEFAULT_MAX_TOTAL_BYTES = 30 * 1024 * 1024
DEFAULT_KEEP_NEWEST = 2


def _compress(src, dst):
    tmp = dst.with_name(dst.name + ".part")
    with open(src, "rb") as fin, gzip.open(tmp, "wb", compresslevel=6) as fout:
        shutil.copyfileobj(fin, fout)
    os.replace(tmp, dst)


def rotate_active(path, archive_dir, max_bytes, now, tag=None):
    """Archive `path` when it is larger than `max_bytes`. Returns the archive path or None.

    The active file is renamed first (atomic), so a writer that appends afterwards simply
    creates a new file; nothing written is lost."""
    try:
        if not path.exists() or path.stat().st_size <= max_bytes:
            return None
    except OSError:
        return None
    archive_dir.mkdir(parents=True, exist_ok=True)
    stem = tag or path.stem
    suffix = path.suffix
    moved = archive_dir / f"{stem}_{now:%Y%m%d_%H%M%S}{suffix}"
    counter = 1
    while moved.exists() or moved.with_name(moved.name + ".gz").exists():
        moved = archive_dir / f"{stem}_{now:%Y%m%d_%H%M%S}_{counter}{suffix}"
        counter += 1
    os.replace(path, moved)
    try:
        _compress(moved, moved.with_name(moved.name + ".gz"))
        moved.unlink()
        return moved.with_name(moved.name + ".gz")
    except OSError:
        return moved                       # keep the data, just not compressed


def migrate_legacy_archives(diagnostics_dir, archive_dir, pattern="events_*.jsonl"):
    """Move old uncompressed `events_*.jsonl` files from the Diagnostics folder into the
    archive folder (compressed). Returns the number migrated."""
    migrated = 0
    for old in sorted(diagnostics_dir.glob(pattern)):
        try:
            archive_dir.mkdir(parents=True, exist_ok=True)
            target = archive_dir / (old.name + ".gz")
            if target.exists():
                continue
            _compress(old, target)
            old.unlink()
            migrated += 1
        except OSError:
            continue
    return migrated


def prune_archives(archive_dir, now, max_age_days=DEFAULT_MAX_AGE_DAYS, max_files=DEFAULT_MAX_FILES,
                   max_total_bytes=DEFAULT_MAX_TOTAL_BYTES, keep_newest=DEFAULT_KEEP_NEWEST):
    """Delete the oldest archives beyond the age, count or total-size limits.
    The `keep_newest` most recent archives are never deleted. Returns the deleted paths."""
    if not archive_dir.exists():
        return []
    files = []
    for entry in archive_dir.iterdir():
        if entry.is_file() and not entry.name.endswith(".part"):
            try:
                stat = entry.stat()
            except OSError:
                continue
            files.append((stat.st_mtime, stat.st_size, entry))
    files.sort(key=lambda item: item[0], reverse=True)       # newest first
    cutoff = (now - timedelta(days=max_age_days)).timestamp()
    deleted = []
    total = sum(size for _m, size, _p in files)
    for index in range(len(files) - 1, keep_newest - 1, -1):  # oldest first, never the newest few
        mtime, size, entry = files[index]
        kept_count = index + 1
        if mtime < cutoff or kept_count > max_files or total > max_total_bytes:
            try:
                entry.unlink()
            except OSError:
                continue
            deleted.append(entry)
            total -= size
    return deleted


class EventThrottle:
    """Allows a repeating event at most once per `min_interval` seconds per key."""

    def __init__(self, min_interval):
        self.min_interval = min_interval
        self._last = {}

    def allow(self, key, now):
        last = self._last.get(key)
        if last is None or now - last >= self.min_interval:
            self._last[key] = now
            return True
        return False
