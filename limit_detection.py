"""Phase 7: deterministic usage-limit detection rules (no Windows code, no AI).

Three possible verdicts for a page where a limit-like phrase was found:
  LIMIT      - confirmed limit page; the caller saves the reset time and closes the window.
  NOT_LIMIT  - the wording is ordinary page/chat text (very large page, or a long
               paragraph instead of a short banner); the page is treated as having no limit.
  UNCERTAIN  - a generic phrase on a small page with no supporting wording (no
               reset/upgrade/try-again text). The page is NOT called clear and NOT
               called limited: it stays unverified and is re-read (the banner's reset
               text may simply not have rendered yet).
"""
import re
from dataclasses import dataclass

# Phrases that appear in Claude limit banners. Matching ignores case, non-breaking
# spaces and typographic apostrophes.
STRONG_PHRASES = [
    "Upgrade to keep chatting",
    "out of free",
    "free messages return",
    "your usage limit resets",
    "hit your limit",
    "reached your limit",
    "reached your usage limit",
]
WEAK_PHRASES = [          # generic wording that ordinary pages/chats can also contain
    "reached the limit",
    "out of messages",
    "message limit",
]
TARGET_PHRASES = STRONG_PHRASES + WEAK_PHRASES

# This exact banner is a high-confidence UI status message; it bypasses the size checks.
TRUSTED_LIMIT_PHRASES = ["your usage limit resets"]

# Wording that supports a weak phrase being a real banner.
CORROBORATION_MARKERS = [
    "reset", "return", "upgrade", "try again", "come back", "until", "wait",
    "subscribe", "available",
]

MAX_BANNER_NODE_CHARS = 200     # a banner heading/sentence is short; paragraphs are chat text
DEFAULT_MAX_PAGE_NODES = 100    # a real limit page is small (seen: 21-63 nodes)

LIMIT = "limit"
NOT_LIMIT = "not_limit"
UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class Detection:
    status: str
    reason: str
    phrase: str = ""


def normalize_text(text):
    """Lower-case and normalise whitespace/apostrophes so layout quirks do not hide a phrase."""
    if not text:
        return ""
    text = (text.replace("\u00a0", " ").replace("\u202f", " ").replace("\u2009", " ")
                .replace("\u2019", "'").replace("\u2018", "'"))
    return re.sub(r"\s+", " ", text).strip().casefold()


def find_limit_phrase(text):
    """Return the matching phrase from TARGET_PHRASES, or None."""
    normalized = normalize_text(text)
    if not normalized:
        return None
    for phrase in TARGET_PHRASES:
        if phrase.casefold() in normalized:
            return phrase
    return None


def has_limit_phrase(text):
    return find_limit_phrase(text) is not None


def is_trusted(text):
    normalized = normalize_text(text)
    return any(p.casefold() in normalized for p in TRUSTED_LIMIT_PHRASES)


def has_corroboration(text):
    normalized = normalize_text(text)
    return any(marker in normalized for marker in CORROBORATION_MARKERS)


def classify_hit(hit_text, matched_node="", page_nodes=0, max_page_nodes=DEFAULT_MAX_PAGE_NODES):
    """Decide what a phrase match means. `hit_text` is the matched node plus the
    following nodes; `matched_node` is just the node that matched."""
    phrase = find_limit_phrase(matched_node) or find_limit_phrase(hit_text)
    if phrase is None:
        return Detection(NOT_LIMIT, "no_limit_phrase")
    if is_trusted(hit_text):
        return Detection(LIMIT, "trusted_banner", phrase)
    if page_nodes > max_page_nodes:
        return Detection(NOT_LIMIT, "large_page", phrase)
    if matched_node and len(matched_node) > MAX_BANNER_NODE_CHARS:
        return Detection(NOT_LIMIT, "long_text_not_banner", phrase)
    if phrase in WEAK_PHRASES:
        # Look for supporting wording after (and including) the matched node.
        if has_corroboration(hit_text):
            return Detection(LIMIT, "weak_phrase_with_support", phrase)
        return Detection(UNCERTAIN, "weak_phrase_without_support", phrase)
    return Detection(LIMIT, "strong_phrase", phrase)
