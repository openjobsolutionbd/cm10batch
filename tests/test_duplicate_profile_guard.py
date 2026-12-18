import tempfile
import unittest
from pathlib import Path

from duplicate_profile_guard import ProfileLaunchLock, running_profile_folders


class DuplicateProfileGuardTests(unittest.TestCase):
    def test_running_profile_folders_are_unique(self):
        processes = [
            {"cmdline": ["chrome.exe", "--profile-directory=Default"]},
            {"cmdline": ["chrome.exe", "--type=renderer", "--profile-directory=Default"]},
            {"cmdline": ["chrome.exe", "--profile-directory", "Profile 4"]},
            {"cmdline": ["chrome.exe", "--type=gpu-process"]},
        ]
        self.assertEqual(
            running_profile_folders(processes), {"Default", "Profile 4"}
        )

    def test_launch_lock_blocks_a_second_instance_until_release(self):
        with tempfile.TemporaryDirectory() as directory:
            first = ProfileLaunchLock("Profile 2", directory)
            second = ProfileLaunchLock("Profile 2", directory)
            self.assertTrue(first.acquire())
            try:
                self.assertFalse(second.acquire())
            finally:
                first.release()
            self.assertTrue(second.acquire())
            second.release()

    def test_different_profiles_use_independent_locks(self):
        with tempfile.TemporaryDirectory() as directory:
            first = ProfileLaunchLock("Default", directory)
            second = ProfileLaunchLock("Profile 2", directory)
            self.assertTrue(first.acquire())
            self.assertTrue(second.acquire())
            first.release()
            second.release()

    def test_lock_file_is_stable_for_case_insensitive_profile_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            first = ProfileLaunchLock("Profile 2", directory)
            second = ProfileLaunchLock("profile 2", directory)
            self.assertEqual(first.path, second.path)


if __name__ == "__main__":
    unittest.main()
