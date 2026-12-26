"""Validation and fallback recovery for persisted profile state."""
import json
from datetime import datetime
from pathlib import Path


class StateValidationError(ValueError):
    """Raised when a parsed state document does not match the supported schema."""


def validate_state_document(document):
    """Validate every record before trusting any part of a state file."""
    if not isinstance(document, dict):
        raise StateValidationError("top-level state must be a JSON object")
    for profile, info in document.items():
        if not isinstance(profile, str) or not profile.strip():
            raise StateValidationError("profile keys must be non-empty strings")
        if not isinstance(info, dict):
            raise StateValidationError(f"state for {profile!r} must be an object")
        batch_complete = info.get("batch_complete", False)
        if not isinstance(batch_complete, bool):
            raise StateValidationError(f"{profile!r}.batch_complete must be a boolean")
        health_issue = info.get("health_issue")
        if health_issue is not None and not isinstance(health_issue, str):
            raise StateValidationError(f"{profile!r}.health_issue must be a string or null")
        chat_scan_completed = info.get("chat_scan_completed", False)
        if not isinstance(chat_scan_completed, bool):
            raise StateValidationError(f"{profile!r}.chat_scan_completed must be a boolean")
        for field in ("chat_scan_seen", "chat_action_clicked"):
            value = info.get(field, [])
            if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
                raise StateValidationError(f"{profile!r}.{field} must be a list of strings")
        for field in ("reopen_at", "backoff_until", "pending_reset_at", "next_chat_scan_at"):
            value = info.get(field)
            if value is not None:
                if not isinstance(value, str):
                    raise StateValidationError(f"{profile!r}.{field} must be a datetime string or null")
                try:
                    datetime.fromisoformat(value)
                except ValueError as exc:
                    raise StateValidationError(f"{profile!r}.{field} is not a valid ISO datetime") from exc
        fail_count = info.get("fail_count", 0)
        if isinstance(fail_count, bool) or not isinstance(fail_count, int) or fail_count < 0:
            raise StateValidationError(f"{profile!r}.fail_count must be a non-negative integer")
    return document


def read_state_file(path):
    with Path(path).open("r", encoding="utf-8") as stream:
        return validate_state_document(json.load(stream))


def read_state_with_backup(primary_path, backup_path):
    """Return (document, source, primary_error, backup_error); never mutate files."""
    primary_error = backup_error = None
    try:
        return read_state_file(primary_path), "primary", None, None
    except (OSError, UnicodeError, json.JSONDecodeError, StateValidationError) as exc:
        primary_error = exc
    try:
        return read_state_file(backup_path), "backup", primary_error, None
    except (OSError, UnicodeError, json.JSONDecodeError, StateValidationError) as exc:
        backup_error = exc
    return {}, None, primary_error, backup_error


def is_valid_state_file(path):
    try:
        read_state_file(path)
        return True
    except (OSError, UnicodeError, json.JSONDecodeError, StateValidationError):
        return False
