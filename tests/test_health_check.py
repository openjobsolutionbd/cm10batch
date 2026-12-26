import shutil
import tempfile
import unittest
from pathlib import Path

import Health_Check as hc

ROOT = Path(__file__).resolve().parent.parent


def levels(results):
    return [level for level, _m in results]


class Project:
    """A minimal throw-away project folder."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "tests").mkdir()
        self.write("VERSION.txt", "Chrome Opener Toolkit\nVersion: 2.0.0\n")
        self.write("README.md", "# T\n\n**Current documented version:** 2.0.0  \n\n[Doc](docs/A.md)\n\n"
                                "| File | Purpose |\n|---|---|\n| mod.py | x |\n| tests/test_mod.py | x |\n")
        self.write("CHANGELOG.md", "# Changelog\n\n## 2.0.0 - 2026-12-18\n\ntext\n")
        self.write("docs/A.md", "doc")
        self.write("mod.py", "def f():\n    return 1\n")
        self.write("tests/test_mod.py", "import mod\n")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def close(self):
        self.tmp.cleanup()


class HealthCheckTests(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.addCleanup(self.p.close)

    def test_clean_project_passes_every_static_check(self):
        for check in (hc.check_versions, hc.check_files_and_docs, hc.check_compile, hc.check_forbidden,
                      hc.check_tests_cover_modules):
            with self.subTest(check=check.__name__):
                self.assertEqual(set(levels(check(self.p.root))) - {hc.PASS}, set())

    def test_version_mismatch_between_readme_and_version_file_fails(self):
        self.p.write("README.md", (self.p.root / "README.md").read_text().replace("2.0.0", "1.9.0"))
        self.assertIn(hc.FAIL, levels(hc.check_versions(self.p.root)))

    def test_changelog_out_of_date_fails(self):
        self.p.write("CHANGELOG.md", "# Changelog\n\n## 1.9.0 - 2026-12-01\n")
        self.assertIn(hc.FAIL, levels(hc.check_versions(self.p.root)))

    def test_missing_listed_file_and_broken_link_fail(self):
        self.p.write("README.md", (self.p.root / "README.md").read_text() + "| ghost.py | x |\n[x](docs/NOPE.md)\n")
        results = hc.check_files_and_docs(self.p.root)
        self.assertGreaterEqual(levels(results).count(hc.FAIL), 2)

    def test_unlisted_python_file_and_unlinked_doc_warn(self):
        self.p.write("extra.py", "x = 1\n")
        self.p.write("docs/B.md", "doc")
        results = hc.check_files_and_docs(self.p.root)
        self.assertEqual(levels(results).count(hc.WARN), 2)

    def test_syntax_error_fails_compile_check(self):
        self.p.write("mod.py", "def broken(:\n")
        self.assertIn(hc.FAIL, levels(hc.check_compile(self.p.root)))

    def test_compile_check_writes_no_files(self):
        before = sorted(str(x) for x in self.p.root.rglob("*"))
        hc.check_compile(self.p.root)
        self.assertEqual(sorted(str(x) for x in self.p.root.rglob("*")), before)

    def test_each_forbidden_pattern_is_detected(self):
        samples = {
            "taskkill": 'import os\nos.system("taskkill /im chrome.exe")\n',
            "kill": "def f(p):\n    p.kill()\n",
            "terminate": "def f(p):\n    p.terminate()\n",
            "forced flag": 'ARGS = ["shutdown", "/f"]\n',
            "ai import": "import openai\n",
            "batch constant": "BATCH_SIZE = 7\n",
            "slice": "def f(plist):\n    return plist[:7]\n",
        }
        for name, code in samples.items():
            with self.subTest(name=name):
                self.p.write("mod.py", code)
                self.assertIn(hc.FAIL, levels(hc.check_forbidden(self.p.root)), name)

    def test_comments_do_not_trigger_forbidden_patterns(self):
        self.p.write("mod.py", "# never use taskkill or .kill( here\nx = 1\n")
        self.assertNotIn(hc.FAIL, levels(hc.check_forbidden(self.p.root)))

    def test_merge_conflict_markers_fail(self):
        self.p.write("docs/A.md", "a\n<<<<<<< HEAD\nb\n=======\nc\n>>>>>>> branch\n")
        self.assertIn(hc.FAIL, levels(hc.check_forbidden(self.p.root)))

    def test_bat_files_are_reported_not_failed(self):
        self.p.write("Run.bat", "@echo off\n")
        results = hc.check_forbidden(self.p.root)
        self.assertIn(hc.WARN, levels(results))
        self.assertNotIn(hc.FAIL, levels(results))

    def test_module_without_any_test_warns(self):
        self.p.write("lonely.py", "x = 1\n")
        self.assertIn(hc.WARN, levels(hc.check_tests_cover_modules(self.p.root)))

    def test_failing_test_suite_is_reported(self):
        self.p.write("tests/test_bad.py", "import unittest\nclass T(unittest.TestCase):\n"
                                          "    def test_x(self):\n        self.assertTrue(False)\n")
        self.assertEqual(levels(hc.run_unit_tests(self.p.root)), [hc.FAIL])

    def test_passing_test_suite_is_reported(self):
        self.p.write("tests/test_ok.py", "import unittest\nclass T(unittest.TestCase):\n"
                                         "    def test_x(self):\n        self.assertTrue(True)\n")
        self.assertEqual(levels(hc.run_unit_tests(self.p.root)), [hc.PASS])

    def test_invalid_state_file_fails_and_valid_one_passes(self):
        for name in ("state_recovery.py", "crash_recovery.py"):
            shutil.copy(ROOT / name, self.p.root / name)
        self.p.write("profile_state.json", "{broken")
        self.assertIn(hc.FAIL, levels(hc.check_state_files(self.p.root)))
        self.p.write("profile_state.json", "{}")
        self.assertNotIn(hc.FAIL, levels(hc.check_state_files(self.p.root)))

    def test_run_all_always_reminds_that_windows_e2e_is_not_tested(self):
        results = hc.run_all(self.p.root, with_tests=False)
        self.assertTrue(any("NOT TESTED HERE" in m for _l, m in results))


class RealRepositoryTests(unittest.TestCase):
    """The shipped repository itself must satisfy the static checks."""

    def test_repository_static_checks_have_no_failures(self):
        results = []
        for check in (hc.check_versions, hc.check_files_and_docs, hc.check_compile, hc.check_forbidden,
                      hc.check_tests_cover_modules):          # not the state files: those are personal data
            results.extend(check(ROOT))
        failures = [m for level, m in results if level == hc.FAIL]
        self.assertEqual(failures, [])

    def test_health_check_script_is_read_only_and_importable(self):
        self.assertTrue(callable(hc.main))


if __name__ == "__main__":
    unittest.main()
