import unittest

from profile_identity import (
    LEGACY_PROFILE_TAG_PROP,
    PROFILE_IDENTITY_TAG_PREFIX,
    identity_property_name,
    profile_directory_from_command_line,
    resolve_profile_identity,
)


class ProfileIdentityTests(unittest.TestCase):
    def test_identity_property_is_based_on_folder_name(self):
        self.assertEqual(
            identity_property_name("Profile 3"),
            PROFILE_IDENTITY_TAG_PREFIX + "Profile 3",
        )
        self.assertNotEqual(
            identity_property_name("Default"),
            identity_property_name("Profile 3"),
        )

    def test_invalid_identity_folder_is_rejected(self):
        for value in ("", None, "bad\x00folder"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    identity_property_name(value)

    def test_command_line_profile_directory_equals_form(self):
        self.assertEqual(
            profile_directory_from_command_line([
                "chrome.exe", "--profile-directory=Profile 7", "--new-window"
            ]),
            "Profile 7",
        )

    def test_command_line_profile_directory_separate_form(self):
        self.assertEqual(
            profile_directory_from_command_line([
                "chrome.exe", "--profile-directory", "Default"
            ]),
            "Default",
        )

    def test_command_line_missing_profile_returns_none(self):
        self.assertIsNone(profile_directory_from_command_line(["chrome.exe"]))

    def test_stable_identity_survives_profile_order_change(self):
        self.assertEqual(
            resolve_profile_identity("Profile 7", None,
                                     ["Default", "Profile 3", "Profile 7"]),
            "Profile 7",
        )

    def test_stable_identity_rejects_process_mismatch(self):
        self.assertIsNone(
            resolve_profile_identity("Profile 7", None,
                                     ["Profile 7"], actual_profile="Profile 3")
        )

    def test_legacy_index_is_accepted_when_process_confirms_folder(self):
        profiles = ["Default", "Profile 3", "Profile 7"]
        self.assertEqual(
            resolve_profile_identity(None, 2, profiles, actual_profile="Profile 7"),
            "Profile 7",
        )

    def test_legacy_index_is_rejected_when_order_changed(self):
        profiles = ["Default", "Profile 7", "Profile 3"]
        self.assertIsNone(
            resolve_profile_identity(None, 1, profiles, actual_profile="Profile 3")
        )

    def test_legacy_index_requires_process_confirmation(self):
        self.assertIsNone(
            resolve_profile_identity(None, 1, ["Default", "Profile 3"])
        )

    def test_legacy_index_out_of_range_is_rejected(self):
        self.assertIsNone(
            resolve_profile_identity(None, 4, ["Default"], actual_profile="Default")
        )

    def test_legacy_property_name_is_preserved(self):
        self.assertEqual(LEGACY_PROFILE_TAG_PROP, "ClaudeAutomationProfileIndex")


if __name__ == "__main__":
    unittest.main()
