"""Pure helpers for ordered, completion-gated profile batches."""


def split_profile_batches(profiles, batch_size=7):
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
        raise ValueError("batch_size must be a positive integer")
    return tuple(tuple(profiles[i:i + batch_size]) for i in range(0, len(profiles), batch_size))


def active_batch_index(profiles, completed_profiles, batch_size=7):
    """Return the first batch that is not fully complete, or len(batches)."""
    batches = split_profile_batches(profiles, batch_size)
    completed = set(completed_profiles)
    for index, batch in enumerate(batches):
        if not all(profile in completed for profile in batch):
            return index
    return len(batches)


def eligible_profiles(profiles, completed_profiles, batch_size=7):
    """Earlier completed batches may reopen; only the current batch may start."""
    batches = split_profile_batches(profiles, batch_size)
    completed = set(completed_profiles)
    active_index = active_batch_index(profiles, completed, batch_size)
    allowed = set()
    for batch in batches[:active_index]:
        allowed.update(batch)
    if active_index < len(batches):
        allowed.update(batches[active_index])
    return tuple(profile for profile in profiles if profile in allowed)
