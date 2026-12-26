import json
import tempfile
import unittest
from pathlib import Path
from state_recovery import StateValidationError, is_valid_state_file, read_state_with_backup, validate_state_document


class StateRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.primary = Path(self.tmp.name) / "profile_state.json"
        self.backup = Path(self.tmp.name) / "profile_state.json.bak"

    def write(self, path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    def test_primary_valid_is_preferred(self):
        primary = {"Default": {"reopen_at": "2026-12-18T15:30:00", "fail_count": 2}}
        self.write(self.primary, primary)
        self.write(self.backup, {"Default": {}})
        self.assertEqual(read_state_with_backup(self.primary, self.backup)[:2], (primary, "primary"))

    def test_corrupt_primary_recovers_from_backup(self):
        self.primary.write_text("{broken", encoding="utf-8")
        backup = {"Default": {"reopen_at": "2026-12-18T15:30:00", "fail_count": 3}}
        self.write(self.backup, backup)
        result = read_state_with_backup(self.primary, self.backup)
        self.assertEqual(result[:2], (backup, "backup"))
        self.assertIsNotNone(result[2])

    def test_missing_primary_recovers_from_backup(self):
        backup = {"Profile 2": {"backoff_until": "2026-12-18T16:00:00"}}
        self.write(self.backup, backup)
        result = read_state_with_backup(self.primary, self.backup)
        self.assertEqual(result[:2], (backup, "backup"))
        self.assertIsInstance(result[2], FileNotFoundError)

    def test_both_invalid_return_empty_and_preserve_files(self):
        self.primary.write_text("{bad primary", encoding="utf-8")
        self.backup.write_text("{bad backup", encoding="utf-8")
        before = (self.primary.read_bytes(), self.backup.read_bytes())
        result = read_state_with_backup(self.primary, self.backup)
        self.assertEqual(result[:2], ({}, None))
        self.assertEqual(before, (self.primary.read_bytes(), self.backup.read_bytes()))

    def test_invalid_datetime_rejects_entire_document(self):
        with self.assertRaises(StateValidationError):
            validate_state_document({"Default": {"reopen_at": "not-a-date"}})

    def test_invalid_fail_count_is_rejected(self):
        for value in (-1, True, 1.5, "2"):
            with self.subTest(value=value), self.assertRaises(StateValidationError):
                validate_state_document({"Default": {"fail_count": value}})

    def test_non_object_and_invalid_profile_records_are_rejected(self):
        for value in ([], None, {"": {}}, {"Default": []}):
            with self.subTest(value=value), self.assertRaises(StateValidationError):
                validate_state_document(value)

    def test_primary_validity_check(self):
        self.write(self.primary, {"Default": {"fail_count": 1}})
        self.assertTrue(is_valid_state_file(self.primary))
        self.primary.write_text("{invalid", encoding="utf-8")
        self.assertFalse(is_valid_state_file(self.primary))

    def test_batch_complete_must_be_boolean(self):
        for value in (0, 1, "true", None):
            with self.subTest(value=value), self.assertRaises(StateValidationError):
                validate_state_document({"Default": {"batch_complete": value}})

    def test_chat_scan_state_fields_are_validated(self):
        document = {
            "Default": {
                "next_chat_scan_at": "2026-12-18T21:00:00",
                "chat_scan_completed": False,
                "chat_scan_seen": ["Chat A", "Chat B"],
                "chat_action_clicked": ["Chat A"],
            }
        }
        self.assertEqual(validate_state_document(document), document)

    def test_invalid_chat_scan_state_is_rejected(self):
        invalid_records = [
            {"chat_scan_completed": "yes"},
            {"chat_scan_seen": "Chat A"},
            {"chat_scan_seen": ["Chat A", 3]},
            {"chat_action_clicked": ["Chat A", None]},
            {"next_chat_scan_at": "not-a-date"},
        ]
        for record in invalid_records:
            with self.subTest(record=record), self.assertRaises(StateValidationError):
                validate_state_document({"Default": record})

    def test_missing_fields_keep_legacy_defaults(self):
        self.assertEqual(validate_state_document({"Default": {}}), {"Default": {}})

    def test_pending_reset_at_is_validated_like_other_datetimes(self):
        validate_state_document({"Default": {"pending_reset_at": "2026-12-19T05:50:00"}})
        validate_state_document({"Default": {"pending_reset_at": None}})
        for value in ("tomorrow", 12345):
            with self.subTest(value=value), self.assertRaises(StateValidationError):
                validate_state_document({"Default": {"pending_reset_at": value}})

    def test_old_state_without_pending_reset_at_is_still_valid(self):
        old = {"Default": {"reopen_at": "2026-12-18T15:30:00", "backoff_until": None,
                           "fail_count": 0, "batch_complete": True}}
        self.assertEqual(validate_state_document(old), old)

    def test_health_issue_must_be_a_string_or_null(self):
        validate_state_document({"Default": {"health_issue": "login_required"}})
        validate_state_document({"Default": {"health_issue": None}})
        with self.assertRaises(StateValidationError):
            validate_state_document({"Default": {"health_issue": 5}})


if __name__ == "__main__":
    unittest.main()
