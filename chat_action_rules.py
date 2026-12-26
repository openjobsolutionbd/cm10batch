"""Pure, platform-independent rules for Continue / Try again UI controls."""

ACCEPTED_CONTROL_TYPES = {
    "ButtonControl", "HyperlinkControl", "TextControl", "CustomControl",
}
ACTION_LABELS = {"continue", "try again"}


def normalize_action_label(value):
    """Normalize only presentation whitespace/punctuation; do not fuzzy-match labels."""
    if not isinstance(value, str):
        return ""
    return value.casefold().strip().rstrip("….").strip()


def _vertical_distance(rect_a, rect_b):
    if not rect_a or not rect_b:
        return None
    center_a = (rect_a[1] + rect_a[3]) // 2
    center_b = (rect_b[1] + rect_b[3]) // 2
    return abs(center_a - center_b)


def classify_action_candidate(label, control_type, rect, pane_left, main_top,
                              index, contexts):
    """Return a sort key and canonical label, or None when context is unsafe.

    contexts contains (kind, tree_index, bounding_rect) tuples. Continue needs
    nearby paused-usage context; Try again needs an exact in-body control and,
    when an error context exists, must be near it.
    """
    normalized = normalize_action_label(label)
    if normalized not in ACTION_LABELS or control_type not in ACCEPTED_CONTROL_TYPES:
        return None
    if not rect or len(rect) != 4 or rect[0] < pane_left or rect[1] < main_top:
        return None

    if normalized == "continue":
        related = [item for item in contexts if item[0] == "continue"]
        if not related:
            return None
        distances = []
        for _kind, context_index, context_rect in related:
            distance = _vertical_distance(rect, context_rect)
            if distance is None:
                distance = abs(index - context_index) * 3
            distances.append(distance)
        distance = min(distances) if distances else 9999
        if distance > 140:
            return None
        return (0, distance, -rect[1]), "Continue"

    related = [item for item in contexts if item[0] == "error"]
    if related:
        distances = []
        for _kind, context_index, context_rect in related:
            distance = _vertical_distance(rect, context_rect)
            if distance is None:
                distance = abs(index - context_index) * 3
            distances.append(distance)
        distance = min(distances)
        if distance > 180:
            return None
    else:
        distance = 500
    return (1, distance, -rect[1]), "Try again"


def select_action_candidate(candidates, contexts, pane_left, main_top):
    """Choose the safest eligible action from (label,index,rect,type,control) rows."""
    choices = []
    for label, index, rect, control_type, control in candidates:
        result = classify_action_candidate(
            label, control_type, rect, pane_left, main_top, index, contexts
        )
        if result is None:
            continue
        sort_key, canonical_label = result
        choices.append((sort_key, control, canonical_label))
    if not choices:
        return None
    choices.sort(key=lambda item: item[0])
    _sort_key, control, canonical_label = choices[0]
    return canonical_label, control
