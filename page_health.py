"""Phase 11: page-health classification (pure; no Windows code, no AI).

A usage limit is NOT a health problem and a health problem is NEVER "clear".
This module only looks at the visible text of a page that has no usage-limit
message and decides whether the page is healthy:

  blocking problems  - the profile stays unverified and is re-read (the page may
                       recover): network error page, browser error page, security
                       challenge, not-responding window, empty/unreadable page.
  attention problems - the page is readable but the profile cannot be used until a
                       person acts (login required). The queue moves on; the profile is
                       flagged `health_issue` and is NOT reported as clear.
"""
from dataclasses import dataclass

from limit_detection import normalize_text

HEALTHY = "healthy"
NETWORK_ERROR = "network_error"
BROWSER_ERROR = "browser_error"
CHALLENGE = "security_challenge"
UNRESPONSIVE = "window_not_responding"
EMPTY = "empty_or_unreadable"
LOGIN_REQUIRED = "login_required"
LIMIT_VISIBLE = "limit_visible"       # used only for open windows (report-only)

BLOCKING = {NETWORK_ERROR, BROWSER_ERROR, CHALLENGE, UNRESPONSIVE, EMPTY}
ATTENTION = {LOGIN_REQUIRED, LIMIT_VISIBLE}

MIN_PAGE_NODES = 3
LOGIN_MAX_PAGE_NODES = 60

NETWORK_PHRASES = [
    "this site can't be reached", "err_internet_disconnected", "err_name_not_resolved",
    "err_connection", "err_timed_out", "err_network_changed", "dns_probe",
    "no internet", "you are offline", "your connection was interrupted",
    "check your internet connection",
]
BROWSER_PHRASES = [
    "aw, snap", "something went wrong while displaying this webpage", "page unresponsive",
    "this page isn't working", "err_failed", "err_too_many_redirects",
]
CHALLENGE_PHRASES = [
    "just a moment", "verify you are human", "checking your browser",
    "performing security verification", "checking if the site connection is secure",
]
LOGIN_PHRASES = ["continue with google", "continue with email", "log in to claude", "sign in to claude"]


@dataclass(frozen=True)
class Health:
    status: str
    reason: str = ""

    @property
    def healthy(self):
        return self.status == HEALTHY

    @property
    def blocking(self):
        return self.status in BLOCKING

    @property
    def attention(self):
        return self.status in ATTENTION


def _joined(texts):
    return normalize_text(" \n ".join(t for t in (texts or ()) if isinstance(t, str)))


def classify_page(texts, page_nodes, window_hung=False):
    """Classify a page that has NO usage-limit message."""
    if window_hung:
        return Health(UNRESPONSIVE, "windows_reports_not_responding")
    joined = _joined(texts)
    for phrase in NETWORK_PHRASES:
        if phrase in joined:
            return Health(NETWORK_ERROR, phrase)
    for phrase in BROWSER_PHRASES:
        if phrase in joined:
            return Health(BROWSER_ERROR, phrase)
    for phrase in CHALLENGE_PHRASES:
        if phrase in joined:
            return Health(CHALLENGE, phrase)
    if page_nodes < MIN_PAGE_NODES:
        return Health(EMPTY, f"only_{page_nodes}_page_nodes")
    if page_nodes <= LOGIN_MAX_PAGE_NODES:
        for phrase in LOGIN_PHRASES:
            if phrase in joined:
                return Health(LOGIN_REQUIRED, phrase)
    return Health(HEALTHY)


class HealthConfirmer:
    """Avoids false alarms on open windows: a problem is only reported after it was
    seen on two consecutive checks of the same window; recovery is reported at once."""

    def __init__(self):
        self._suspect = {}

    def confirm(self, key, issue):
        """Return the issue to report now (a status, or None for healthy), or the
        sentinel UNCONFIRMED when a new problem has been seen only once."""
        if issue is None:
            self._suspect.pop(key, None)
            return None
        if self._suspect.get(key) == issue:
            return issue
        self._suspect[key] = issue
        return UNCONFIRMED


UNCONFIRMED = object()
