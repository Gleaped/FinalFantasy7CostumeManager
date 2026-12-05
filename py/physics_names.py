"""Display names for physics models, including models assigned under an earlier name.

Kept free of heavy imports so the window can label costumes before the physics library loads.
"""

# Earlier bundled model names -> the name the model has now. Costumes assigned before a rename keep
# working (their generated copy is still installed); they are only shown under the new name.
RENAMED = {
    "Heavy Bust - Tifa": "Natural Bounce",
    "Heavy Bust - Big": "Springy Bounce",
    "Heavy Bust - Huge": "Heavy Bounce",
    "Builtin_HeavyBustTifa": "Natural Bounce",
    "Builtin_HeavyBustBig": "Springy Bounce",
    "Builtin_HeavyBustHuge": "Heavy Bounce",
    "All Characters - Natural": "Natural Bounce",
    "All Characters - Full": "Springy Bounce",
    "All Characters - Heavy": "Heavy Bounce",
    "Builtin_AllCharactersNatural": "Natural Bounce",
    "Builtin_AllCharactersFull": "Springy Bounce",
    "Builtin_AllCharactersHeavy": "Heavy Bounce",
    "Subtle Bounce": "Natural Bounce",
    "Medium Bounce": "Springy Bounce",
    "Strong Bounce": "Heavy Bounce",
}


# Earlier bundled model IDs -> the ID the model has now, so saved defaults and assignments still resolve.
LEGACY_IDS = {
    "Builtin_HeavyBustTifa": "Builtin_BustSubtle",
    "Builtin_HeavyBustBig": "Builtin_BustMedium",
    "Builtin_HeavyBustHuge": "Builtin_BustStrong",
    "Builtin_AllCharactersNatural": "Builtin_BustSubtle",
    "Builtin_AllCharactersFull": "Builtin_BustMedium",
    "Builtin_AllCharactersHeavy": "Builtin_BustStrong",
}


def canonical_id(model_id):
    """The current ID for a model ID or name saved before a rename (anything else unchanged)."""
    if not isinstance(model_id, str): return model_id
    for old, new in LEGACY_IDS.items():
        if model_id.casefold() == old.casefold(): return new
    label = physics_label(model_id)
    return label if label != model_id else model_id


def physics_label(name):
    """The current display name for a physics model name, label or ID."""
    if not name: return name
    for old, new in RENAMED.items():
        if name == old or name.startswith(old + " "): return new + name[len(old):]
    return name
