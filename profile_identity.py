"""Stable identity helpers for Chrome profile windows.

This module is intentionally independent of Win32 so its identity rules can
be unit-tested on non-Windows systems.
"""

LEGACY_PROFILE_TAG_PROP = "ClaudeAutomationProfileIndex"
PROFILE_IDENTITY_TAG_PREFIX = "ClaudeAutomationProfileIdentity:"


def identity_property_name(profile):
    """Return the Win32 property name for a Chrome profile folder."""
    if not isinstance(profile, str) or not profile or "\x00" in profile:
        raise ValueError("profile folder must be a non-empty string without NUL")
    return PROFILE_IDENTITY_TAG_PREFIX + profile


def profile_directory_from_command_line(command_line):
    """Extract Chrome's --profile-directory value from process arguments."""
    if not command_line:
        return None
    for index, argument in enumerate(command_line):
        if not isinstance(argument, str):
            continue
        prefix = "--profile-directory="
        if argument.startswith(prefix):
            value = argument[len(prefix):].strip()
            return value or None
        if argument == "--profile-directory" and index + 1 < len(command_line):
            value = command_line[index + 1]
            return value.strip() if isinstance(value, str) and value.strip() else None
    return None


def resolve_profile_identity(identity, legacy_index, profiles, actual_profile=None):
    """Resolve a stable tag or a legacy index without trusting stale ordering.

    Stable tags are authoritative when they match the current profile list;
    if Chrome's process command line is readable, it must agree. Legacy index
    tags are accepted only when the process confirms the indexed folder.
    """
    if identity in profiles:
        if actual_profile is None or actual_profile == identity:
            return identity
        return None

    if isinstance(legacy_index, bool) or not isinstance(legacy_index, int):
        return None
    if not 0 <= legacy_index < len(profiles):
        return None
    candidate = profiles[legacy_index]
    if actual_profile == candidate:
        return candidate
    return None
