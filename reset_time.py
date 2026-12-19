"""Phase 8: reset-time parsing and validation (pure; `now` is always passed in).

All times are naive LOCAL wall-clock times. Claude shows reset times in the
browser's local time zone, which is the Windows time zone the Toolkit runs in, so
no zone conversion is done. Every returned reopen time is validated:
  * it is in the future (never reopen early),
  * it is no more than MAX_RESET_HORIZON ahead (rejects absurd/misparsed values),
  * ambiguous or impossible values (a bare "5:30" with no AM/PM, "13:00 PM",
    "Feb 30", a duration of 0) are rejected, and a safe fallback is used and flagged.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

DEFAULT_REOPEN_WAIT_HOURS = 5     # fallback when no valid reset time can be read
RESET_BUFFER_MINUTES = 10         # the real reset can lag a few minutes behind the stated time
RETRY_BACKOFF_MINUTES = 5         # stated clock time passed just now: retry soon
STALE_THRESHOLD_MINUTES = 30      # how far in the past still counts as "just lagging"
STATED_DATE_PASSED_RETRY_MINUTES = 30   # an explicit date long past but the page still shows a limit
MAX_RESET_HORIZON = timedelta(days=8)   # longest believable reset (weekly limit is 7 days)

RESET_DATE_TIME_PATTERN = re.compile(
    r'\b(?:resets?|returns?|available)\b.*?'
    r'(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|'
    r'Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)'
    r'\s+(?P<day>\d{1,2})'
    r'(?:,?\s+(?P<year>20\d{2}))?'
    r'\s+at\s+(?P<clock>\d{1,2}:\d{2}\s*[AP]\.?\s*M\.?)',
    re.IGNORECASE,
)

_WORDS = (r'(?:resets?|resetting|will\s+reset|returns?|returning|will\s+return|'
          r'available|becomes?\s+available|try\s+again|come\s+back|until)')
RESET_TIME_PATTERNS = [
    re.compile(_WORDS + r'\s*(?:at|on)?\s*(\d{1,2}:\d{2}\s*(?:[AP]\.?\s*M\.?|[AP]M)?)', re.IGNORECASE),
    re.compile(_WORDS + r'\s*(?:at|on)?\s*(\d{1,2}\s*[AP]\.?\s*M\.?)', re.IGNORECASE),
    re.compile(
        r'\b(?:resets?|returns?|will\s+reset|will\s+return|available|be\s+available|'
        r'try\s+again|come\s+back)\s+(?:in|after)\s+'
        r'((?:\d+\s*(?:hours?|hrs?|minutes?|mins?))'
        r'(?:\s*(?:,|and)?\s*\d+\s*(?:hours?|hrs?|minutes?|mins?))?)',
        re.IGNORECASE),
]

KIND_DATE = "explicit_date"
KIND_CLOCK = "clock"
KIND_DURATION = "duration"


@dataclass(frozen=True)
class ParsedReset:
    candidate: object = None      # datetime or None
    matched: str = None
    kind: str = None
    problem: str = None           # why nothing usable was parsed, when something looked like a time


@dataclass(frozen=True)
class ResetDecision:
    reopen_at: datetime
    reason: str
    strategy: str
    valid: bool                   # False = a fallback was used instead of a trusted reset time
    details: dict = field(default_factory=dict)


def _parse_clock(raw):
    """Return (hour, minute) for an unambiguous clock string, else (None, problem)."""
    normalized = re.sub(r'[\s.]+', '', raw).upper()
    meridiem = re.search(r'([AP])M$', normalized)
    body = normalized[:-2] if meridiem else normalized
    try:
        if ":" in body:
            hour_text, minute_text = body.split(":", 1)
        else:
            hour_text, minute_text = body, "0"
        hour, minute = int(hour_text), int(minute_text)
    except ValueError:
        return None, "unparseable_clock"
    if not 0 <= minute <= 59:
        return None, "invalid_minute"
    if meridiem:
        if not 1 <= hour <= 12:
            return None, "invalid_12_hour_clock"
        hour = hour % 12 + (12 if meridiem.group(1) == "P" else 0)
        return (hour, minute), None
    if 1 <= hour <= 12:
        return None, "ambiguous_12_hour_clock_without_am_pm"
    if not 0 <= hour <= 23:
        return None, "invalid_24_hour_clock"
    return (hour, minute), None


def parse_reset_time(text, now):
    """Extract an explicit date+time, a clock time or a duration from limit text."""
    if not text:
        return ParsedReset()
    date_match = RESET_DATE_TIME_PATTERN.search(text)
    if date_match:
        clock, problem = _parse_clock(date_match.group("clock"))
        if clock is None:
            return ParsedReset(problem=problem)
        month_text = date_match.group("month")[:3].title()
        year_text = date_match.group("year")
        day = int(date_match.group("day"))
        try:
            month = datetime.strptime(month_text, "%b").month
            year = int(year_text) if year_text else now.year
            candidate = datetime(year, month, day, clock[0], clock[1])
            if not year_text and (now - candidate) > timedelta(days=180):
                candidate = datetime(year + 1, month, day, clock[0], clock[1])   # e.g. "Jan 2" read in December
        except ValueError:
            return ParsedReset(problem="invalid_calendar_date")
        return ParsedReset(candidate, date_match.group(0).strip(), KIND_DATE)

    for pattern in RESET_TIME_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        raw = match.group(1).strip()
        if re.search(r'(?:hours?|hrs?|minutes?|mins?)', raw, re.IGNORECASE):
            parts = re.findall(r'(\d+)\s*(hours?|hrs?|minutes?|mins?)', raw, re.IGNORECASE)
            total_seconds = sum(int(n) * (3600 if u.lower().startswith(("hour", "hr")) else 60)
                                for n, u in parts)
            if total_seconds <= 0:
                return ParsedReset(problem="zero_duration")
            return ParsedReset(now + timedelta(seconds=total_seconds), raw, KIND_DURATION)
        clock, problem = _parse_clock(raw)
        if clock is None:
            return ParsedReset(problem=problem)
        candidate = now.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
        return ParsedReset(candidate, raw, KIND_CLOCK)
    return ParsedReset()


def _text_flags(text):
    txt = text or ""
    return {"text_length": len(txt), "has_digit": bool(re.search(r"\d", txt)),
            "has_am_pm": bool(re.search(r"[AP]\.?\s*M", txt, re.IGNORECASE)),
            "has_colon_time": bool(re.search(r"\d{1,2}:\d{2}", txt))}


def _fallback(now, strategy, why, text, parsed):
    chosen = now + timedelta(hours=DEFAULT_REOPEN_WAIT_HOURS)
    details = {"parsed": False, "fallback_hours": DEFAULT_REOPEN_WAIT_HOURS,
               "problem": parsed.problem or why, **_text_flags(text)}
    return ResetDecision(chosen, f"no usable reset time ({why}), defaulted to {DEFAULT_REOPEN_WAIT_HOURS}h",
                         strategy, False, details)


def decide_reopen(hit_text, now):
    """Decide when this profile may be reopened. Always returns a validated time."""
    parsed = parse_reset_time(hit_text, now)
    if parsed.candidate is None:
        why = parsed.problem or "none_found"
        return _fallback(now, "fallback_no_valid_time", why, hit_text, parsed)

    candidate = parsed.candidate
    base = {"parsed": True, "matched_time": parsed.matched, "kind": parsed.kind}
    if candidate > now:
        chosen = candidate + timedelta(minutes=RESET_BUFFER_MINUTES)
        if chosen - now > MAX_RESET_HORIZON:
            return _fallback(now, "fallback_beyond_horizon", "reset_too_far_ahead", hit_text, parsed)
        return ResetDecision(chosen, f"message said {parsed.matched}", "future_clock_or_duration", True,
                             {**base, "buffer_minutes": RESET_BUFFER_MINUTES})

    age = now - candidate
    if age <= timedelta(minutes=STALE_THRESHOLD_MINUTES):
        chosen = now + timedelta(minutes=RETRY_BACKOFF_MINUTES)
        return ResetDecision(chosen, f"message said {parsed.matched}, already just passed -- retrying soon",
                             "just_passed_retry", True, {**base, "retry_minutes": RETRY_BACKOFF_MINUTES})

    if parsed.kind == KIND_DATE:
        # The stated calendar date is already past but the page still shows a limit.
        # Adding a day would be wrong for an explicit date: retry in a while instead.
        chosen = now + timedelta(minutes=STATED_DATE_PASSED_RETRY_MINUTES)
        return ResetDecision(chosen,
                             f"message said {parsed.matched}, that date has passed -- rechecking in "
                             f"{STATED_DATE_PASSED_RETRY_MINUTES} min",
                             "stated_date_passed_retry", True,
                             {**base, "retry_minutes": STATED_DATE_PASSED_RETRY_MINUTES})

    chosen = candidate + timedelta(days=1, minutes=RESET_BUFFER_MINUTES)
    if chosen - now > MAX_RESET_HORIZON:
        return _fallback(now, "fallback_beyond_horizon", "reset_too_far_ahead", hit_text, parsed)
    return ResetDecision(chosen, f"message said {parsed.matched}, treated as tomorrow", "tomorrow", True,
                         {**base, "buffer_minutes": RESET_BUFFER_MINUTES})


def clamp_persisted_time(value, now, max_ahead=MAX_RESET_HORIZON + timedelta(days=1)):
    """Guard a saved time against a changed system clock or a corrupt value.

    Returns (value, changed). A saved time further ahead than any real reset could
    be (e.g. after the clock was set back) is pulled in to now + the default wait, so
    the profile is not stranded for days."""
    if value is None:
        return None, False
    if value - now > max_ahead:
        return now + timedelta(hours=DEFAULT_REOPEN_WAIT_HOURS), True
    return value, False
