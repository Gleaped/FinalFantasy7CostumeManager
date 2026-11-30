"""Pure helpers for the costume list character multi-filter."""

def matches_character_filter(character, selected, available):
    """Match selected characters; selecting all preserves unclassified rows."""
    selected = set(selected)
    available = set(available)
    if available.issubset(selected):
        return True
    return character in selected


def update_character_selection(previous, old_available, new_available):
    """Retain user choices, drop removed characters and select newly found ones."""
    previous = set(previous)
    old_available = set(old_available)
    new_available = set(new_available)
    if not old_available:
        return set(new_available)
    return (previous & old_available) | (new_available - old_available)
