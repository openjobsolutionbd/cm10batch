import gzip
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import log_rotation as lr

NOW = datetime(2026, 12, 18, 12, 0, 0)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.archive = self.dir / "archive"

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, name, size, age_days=0, folder=None):
        folder = folder or self.dir
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(b"x" * size)
        stamp = (NOW - timedelta(days=age_days)).timestamp()
        os.utime(path, (stamp, stamp))
        return path


class RotateTests(Base):
    def test_small_file_is_not_rotated(self):
        active = self.make("events.jsonl", 100)
        self.assertIsNone(lr.rotate_active(active, self.archive, 1000, NOW))
        self.assertTrue(active.exists())

    def test_missing_file_is_fine(self):
        self.assertIsNone(lr.rotate_active(self.dir / "nope.jsonl", self.archive, 10, NOW))

    def test_large_file_is_archived_compressed_and_active_file_is_gone(self):
        active = self.dir / "events.jsonl"
        content = b'{"event":"log"}\n' * 500
        active.write_bytes(content)
        archive = lr.rotate_active(active, self.archive, 1000, NOW)
        self.assertFalse(active.exists())                     # a new one is created by the next write
        self.assertTrue(archive.name.endswith(".jsonl.gz"))
        self.assertEqual(gzip.open(archive, "rb").read(), content)    # nothing lost
        self.assertEqual([p.name for p in self.archive.iterdir()], [archive.name])   # no temp leftovers

    def test_same_second_rotations_do_not_overwrite_each_other(self):
        first = self.make("events.jsonl", 2000)
        a1 = lr.rotate_active(first, self.archive, 1000, NOW)
        second = self.make("events.jsonl", 2000)
        a2 = lr.rotate_active(second, self.archive, 1000, NOW)
        self.assertNotEqual(a1, a2)
        self.assertEqual(len(list(self.archive.iterdir())), 2)

    def test_tag_names_the_archive(self):
        active = self.make("activity_log.txt", 2000)
        archive = lr.rotate_active(active, self.archive, 1000, NOW, tag="activity")
        self.assertTrue(archive.name.startswith("activity_20261218_120000"))
        self.assertTrue(archive.name.endswith(".txt.gz"))


class MigrateTests(Base):
    def test_legacy_uncompressed_archives_are_moved_and_compressed(self):
        self.make("events_20261201_101010.jsonl", 500)
        self.make("events.jsonl", 500)                        # the active file must not be touched
        migrated = lr.migrate_legacy_archives(self.dir, self.archive)
        self.assertEqual(migrated, 1)
        self.assertTrue((self.archive / "events_20261201_101010.jsonl.gz").exists())
        self.assertFalse((self.dir / "events_20261201_101010.jsonl").exists())
        self.assertTrue((self.dir / "events.jsonl").exists())
        self.assertEqual(lr.migrate_legacy_archives(self.dir, self.archive), 0)     # idempotent


class PruneTests(Base):
    def test_old_archives_are_removed_but_newest_are_protected(self):
        for i in range(5):
            self.make(f"a{i}.gz", 100, age_days=30 + i, folder=self.archive)
        deleted = lr.prune_archives(self.archive, NOW, max_age_days=14, keep_newest=2)
        self.assertEqual(len(deleted), 3)
        self.assertEqual(sorted(p.name for p in self.archive.iterdir()), ["a0.gz", "a1.gz"])

    def test_count_limit_removes_oldest_first(self):
        for i in range(6):
            self.make(f"a{i}.gz", 10, age_days=i, folder=self.archive)
        lr.prune_archives(self.archive, NOW, max_files=4, keep_newest=1)
        self.assertEqual(sorted(p.name for p in self.archive.iterdir()), ["a0.gz", "a1.gz", "a2.gz", "a3.gz"])

    def test_total_size_limit(self):
        for i in range(5):
            self.make(f"a{i}.gz", 1000, age_days=i, folder=self.archive)
        lr.prune_archives(self.archive, NOW, max_total_bytes=2500, keep_newest=1)
        remaining = sorted(p.name for p in self.archive.iterdir())
        self.assertEqual(remaining, ["a0.gz", "a1.gz"])

    def test_nothing_to_prune(self):
        self.make("a0.gz", 10, folder=self.archive)
        self.assertEqual(lr.prune_archives(self.archive, NOW), [])
        self.assertEqual(lr.prune_archives(self.dir / "missing", NOW), [])

    def test_partial_files_are_never_touched(self):
        self.make("x.gz.part", 10, age_days=100, folder=self.archive)
        lr.prune_archives(self.archive, NOW, keep_newest=0)
        self.assertTrue((self.archive / "x.gz.part").exists())


class ThrottleTests(unittest.TestCase):
    def test_allows_once_per_interval_per_key(self):
        t = lr.EventThrottle(60)
        self.assertTrue(t.allow("state_saved", 0))
        self.assertFalse(t.allow("state_saved", 30))
        self.assertTrue(t.allow("other", 30))
        self.assertTrue(t.allow("state_saved", 60))


if __name__ == "__main__":
    unittest.main()
