"""Phase 12: consistent error classification and recovery policy (pure; no Windows code).

Every error is placed in exactly one category and gets one recovery action:

  BROWSER      Chrome itself: will not start, window gone/not closing/not responding, process info unavailable
  NETWORK      connectivity: offline page, timeouts, security challenge that is not resolving
  PAGE         the loaded page or its UI Automation tree: unreadable, unstable, error text
  PROFILE      a specific Chrome profile: locked, already running, identity mismatch, logged out
  APPLICATION  this Toolkit: state/log files, programming errors, resource exhaustion

Recovery actions: RETRY (try again soon, bounded), BACKOFF (wait longer, bounded), PARK (stop
retrying this profile for a long pause), WAIT_FOR_USER (a person must act), USE_BACKUP (fall back
to the saved backup), CONTINUE (harmless, keep going), STOP_SAFELY (save state and stop; never
swallow a bug). Nothing here ever terminates a process.
"""
import json
from dataclasses import dataclass

BROWSER = "browser"
NETWORK = "network"
PAGE = "page"
PROFILE = "profile"
APPLICATION = "application"
CATEGORIES = (BROWSER, NETWORK, PAGE, PROFILE, APPLICATION)

RETRY = "retry"
BACKOFF = "backoff"
PARK = "park"
WAIT_FOR_USER = "wait_for_user"
USE_BACKUP = "use_backup"
CONTINUE = "continue"
STOP_SAFELY = "stop_safely"
RECOVERIES = (RETRY, BACKOFF, PARK, WAIT_FOR_USER, USE_BACKUP, CONTINUE, STOP_SAFELY)

# Recovery actions after which the main loop may keep running.
RECOVERABLE = {RETRY, BACKOFF, PARK, WAIT_FOR_USER, USE_BACKUP, CONTINUE}


@dataclass(frozen=True)
class ErrorInfo:
    category: str
    code: str
    recovery: str
    summary: str

    @property
    def recoverable(self):
        return self.recovery in RECOVERABLE


# code -> (category, recovery, summary). Codes are the same strings used by retry_policy,
# page_health and the diagnostic events, so every report is classified the same way.
EVENT_TABLE = {
    # browser
    "launch_failed":          (BROWSER, BACKOFF, "Chrome did not start the profile or its window never appeared"),
    "chrome_not_found":       (BROWSER, PARK, "the Chrome executable is missing or cannot be started"),
    "window_disappeared":     (BROWSER, BACKOFF, "the browser window vanished before its page was verified"),
    "close_failed":           (BROWSER, RETRY, "the window did not accept the normal close request"),
    "window_not_responding":  (BROWSER, RETRY, "Windows reports the browser window as not responding"),
    "browser_error":          (BROWSER, RETRY, "Chrome is showing an error page"),
    "process_unavailable":    (BROWSER, CONTINUE, "process information was unavailable (process ended or access denied)"),
    # network
    "network_error":          (NETWORK, RETRY, "Chrome is showing a connectivity error page"),
    "security_challenge":     (NETWORK, RETRY, "a security/verification page is showing instead of Claude"),
    "network_unreachable":    (NETWORK, RETRY, "a network operation failed or timed out"),
    # page
    "page_not_readable":      (PAGE, RETRY, "the page could not be read through UI Automation"),
    "page_not_stable":        (PAGE, RETRY, "the page content kept changing"),
    "page_still_changing_at_wait_limit": (PAGE, RETRY, "the page was still loading at the wait limit"),
    "empty_or_unreadable":    (PAGE, RETRY, "the page has almost no readable content"),
    "ui_automation_failed":   (PAGE, RETRY, "UI Automation could not read the window"),
    "limit_uncertain":        (PAGE, RETRY, "possible limit wording without supporting text"),
    # profile
    "locked":                 (PROFILE, BACKOFF, "another Toolkit instance holds this profile's launch guard"),
    "already_running":        (PROFILE, BACKOFF, "Chrome runs this profile but no window could be matched"),
    "login_required":         (PROFILE, WAIT_FOR_USER, "the profile is logged out of Claude"),
    "limit_visible":          (PROFILE, WAIT_FOR_USER, "a usage-limit message is visible on an open window"),
    "profile_identity_mismatch": (PROFILE, RETRY, "a window could not be matched to the expected profile"),
    # application
    "state_corrupt":          (APPLICATION, USE_BACKUP, "the saved state file is invalid"),
    "state_write_failed":     (APPLICATION, RETRY, "the state file could not be written"),
    "file_io_failed":         (APPLICATION, RETRY, "a file operation failed"),
    "programming_error":      (APPLICATION, STOP_SAFELY, "an internal error (bug); state is saved and the Toolkit stops"),
    "out_of_memory":          (APPLICATION, STOP_SAFELY, "the Toolkit ran out of memory"),
    "unexpected_error":       (APPLICATION, STOP_SAFELY, "an unexpected error"),
}


def classify_event(code):
    """Classify a known event/failure code. Unknown codes are APPLICATION / STOP_SAFELY."""
    category, recovery, summary = EVENT_TABLE.get(code, EVENT_TABLE["unexpected_error"])
    return ErrorInfo(category, code if code in EVENT_TABLE else "unexpected_error", recovery, summary)


def _mro_names(exc):
    return {cls.__name__ for cls in type(exc).__mro__}


def classify_exception(exc, context=None):
    """Classify an exception. `context` narrows ambiguous types:
    'launch' (starting Chrome), 'state' (state file), 'log' (log/diagnostics files), 'ui' (UI Automation)."""
    names = _mro_names(exc)
    if "COMError" in names or context == "ui":
        return classify_event("ui_automation_failed")
    if names & {"NoSuchProcess", "AccessDenied", "ZombieProcess"}:
        return classify_event("process_unavailable")
    if isinstance(exc, MemoryError):
        return classify_event("out_of_memory")
    if isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)) or (
            context == "state" and isinstance(exc, ValueError)):
        return classify_event("state_corrupt")
    if isinstance(exc, (FileNotFoundError, NotADirectoryError)) and context == "launch":
        return classify_event("chrome_not_found")
    if isinstance(exc, (ConnectionError, TimeoutError)) or "gaierror" in names:
        return classify_event("network_unreachable")
    if isinstance(exc, OSError):
        if context == "launch":
            return classify_event("launch_failed")
        if context == "state":
            return classify_event("state_write_failed")
        return classify_event("file_io_failed")
    if isinstance(exc, (KeyError, TypeError, AttributeError, IndexError, NameError, AssertionError,
                        ZeroDivisionError)):
        return classify_event("programming_error")
    return classify_event("unexpected_error")


def classify(error, context=None):
    """Accept an exception instance or an event-code string."""
    if isinstance(error, BaseException):
        return classify_exception(error, context)
    return classify_event(str(error))


class ErrorBudget:
    """Bounds recovery: a run of consecutive recoverable errors without one successful
    cycle in between ends in a safe stop instead of looping forever."""

    def __init__(self, max_consecutive=5):
        self.max_consecutive = max_consecutive
        self.consecutive = 0

    def record(self, info):
        """True if the loop may continue after this error."""
        if not info.recoverable:
            return False
        self.consecutive += 1
        return self.consecutive <= self.max_consecutive

    def success(self):
        self.consecutive = 0
