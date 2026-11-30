"""Classify Wardrobe VII activity recorded on installed costumes."""

ANY_ACTIVITY = "Any activity"
STANDARD_INSTALL = "Standard install"
CONVERTED = "Converted"
UPDATED_FORMAT = "Updated to 1.005"
PHYSICS_APPLIED = "Physics applied"

ACTIVITY_FILTERS = (ANY_ACTIVITY, STANDARD_INSTALL, CONVERTED, UPDATED_FORMAT, PHYSICS_APPLIED)


def installed_activities(record, marker):
    activities = []
    if marker.get("tool") == "WardrobeVII" and marker.get("source"):
        activities.append(CONVERTED)
    if record.get("inplace") and record.get("kind") == "format":
        activities.append(UPDATED_FORMAT)
    if (marker.get("body_physics") or record.get("body_physics") or
            (record.get("inplace") and record.get("kind") != "format")):
        activities.append(PHYSICS_APPLIED)
    return tuple(activities or (STANDARD_INSTALL,))
