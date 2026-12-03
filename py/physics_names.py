"""Display names for physics models, including models assigned under an earlier name.

Kept free of heavy imports so the window can label costumes before the physics library loads.
"""

# Earlier bundled model names -> the name the model has now. Costumes assigned before a rename keep
# working (their generated copy is still installed); they are only shown under the new name.
RENAMED = {
    "Heavy Bust - Tifa": "All Characters - Natural",
    "Heavy Bust - Big": "All Characters - Full",
    "Heavy Bust - Huge": "All Characters - Heavy",
    "Builtin_HeavyBustTifa": "All Characters - Natural",
    "Builtin_HeavyBustBig": "All Characters - Full",
    "Builtin_HeavyBustHuge": "All Characters - Heavy",
}


def physics_label(name):
    """The current display name for a physics model name, label or ID."""
    if not name: return name
    for old, new in RENAMED.items():
        if name == old or name.startswith(old + " "): return new + name[len(old):]
    return name
