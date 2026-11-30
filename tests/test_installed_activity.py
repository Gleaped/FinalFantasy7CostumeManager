import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
from installed_activity import (
    CONVERTED,
    PHYSICS_APPLIED,
    STANDARD_INSTALL,
    UPDATED_FORMAT,
    installed_activities,
)


class InstalledActivityTests(unittest.TestCase):
    def test_classifies_converted_costume_and_physics(self):
        activities = installed_activities(
            {"body_physics": True},
            {"tool": "WardrobeVII", "game": "Remake", "source": "download.pak", "body_physics": True},
        )

        self.assertEqual(activities, (CONVERTED, PHYSICS_APPLIED))

    def test_classifies_in_place_format_update_without_physics(self):
        activities = installed_activities(
            {"inplace": True, "kind": "format"},
            {"body_physics": False},
        )

        self.assertEqual(activities, (UPDATED_FORMAT,))

    def test_classifies_in_place_physics_retrofit(self):
        activities = installed_activities(
            {"inplace": True, "kind": "dresscode", "body_physics": True},
            {},
        )

        self.assertEqual(activities, (PHYSICS_APPLIED,))

    def test_source_alone_does_not_mark_a_mod_as_converted(self):
        activities = installed_activities(
            {"source": "download.pak"},
            {},
        )

        self.assertEqual(activities, (STANDARD_INSTALL,))


if __name__ == "__main__":
    unittest.main()
