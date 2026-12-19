"""Phase 9: bounded, classified retry decisions (pure; no Windows code).

Every failure kind is classified as TEMPORARY (retry later with a growing delay)
or PERMANENT (retrying will not help until a person fixes something). Retries are
never infinite: after `park_after` consecutive failures of one kind the profile is
"parked" - it is skipped for a long pause and flagged as needing attention - while
the other profiles continue. After the pause it gets a fresh round of attempts.
A window that will not close is different: it is retried at a slowing pace but
never abandoned, because a limited profile must end up closed.
"""
from dataclasses import dataclass

TEMPORARY = "temporary"
PERMANENT = "permanent"


@dataclass(frozen=True)
class RetrySchedule:
    classification: str
    base_minutes: float
    cap_minutes: float
    park_after: int = 0            # 0 = never park
    park_minutes: float = 360
    attention_after: int = 0       # 0 = no separate attention flag


SCHEDULES = {
    # Chrome could not start the profile or its window never appeared.
    "launch_failed":        RetrySchedule(TEMPORARY, 5, 60, park_after=6, park_minutes=360),
    # The window vanished before its page could be verified.
    "window_disappeared":   RetrySchedule(TEMPORARY, 1, 30, park_after=8, park_minutes=360),
    # Another Toolkit instance holds the launch guard.
    "locked":               RetrySchedule(TEMPORARY, 0.5, 10, park_after=8, park_minutes=360),
    # Chrome says the profile runs but no window could be matched to it.
    "already_running":      RetrySchedule(TEMPORARY, 0.5, 10, park_after=8, park_minutes=360),
    # A limited window did not accept the normal close request (never parked).
    "close_failed":         RetrySchedule(TEMPORARY, 0.17, 5, attention_after=5),
    # The Chrome executable is missing or cannot be started: retrying cannot help.
    "chrome_not_found":     RetrySchedule(PERMANENT, 1440, 1440, park_after=1, park_minutes=1440),
}

UNVERIFIED_WARN_MINUTES = 5
UNVERIFIED_ATTENTION_MINUTES = 30


@dataclass(frozen=True)
class RetryDecision:
    kind: str
    classification: str
    attempt: int
    minutes: float
    parked: bool
    needs_attention: bool


def classify_failure(kind):
    """TEMPORARY or PERMANENT. Unknown kinds are treated as temporary (and bounded by a default schedule)."""
    schedule = SCHEDULES.get(kind)
    return schedule.classification if schedule else TEMPORARY


def decide_retry(kind, attempt):
    """`attempt` is the 1-based number of consecutive failures of this kind, including this one."""
    if attempt < 1:
        raise ValueError("attempt must be at least 1")
    schedule = SCHEDULES.get(kind) or RetrySchedule(TEMPORARY, 5, 60, park_after=6, park_minutes=360)
    minutes = min(schedule.base_minutes * (2 ** min(attempt - 1, 20)), schedule.cap_minutes)
    parked = bool(schedule.park_after) and attempt >= schedule.park_after
    if parked:
        minutes = schedule.park_minutes
    attention = parked or (bool(schedule.attention_after) and attempt >= schedule.attention_after)
    return RetryDecision(kind, schedule.classification, attempt, minutes, parked, attention)


def unverified_level(minutes_unverified):
    """0 = normal wait, 1 = warn, 2 = needs attention. The Toolkit never skips an
    unverified profile; this only controls how loudly it reports the wait."""
    if minutes_unverified >= UNVERIFIED_ATTENTION_MINUTES:
        return 2
    if minutes_unverified >= UNVERIFIED_WARN_MINUTES:
        return 1
    return 0
