import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
from character_filter import matches_character_filter, update_character_selection


class CharacterFilterTests(unittest.TestCase):
    def test_all_selected_keeps_unknown_character_rows(self):
        available = {"Cloud", "Tifa"}
        self.assertTrue(matches_character_filter(None, available, available))

    def test_multiple_selected_characters_match_together(self):
        available = {"Cloud", "Tifa", "Aerith"}
        selected = {"Cloud", "Aerith"}
        self.assertTrue(matches_character_filter("Cloud", selected, available))
        self.assertTrue(matches_character_filter("Aerith", selected, available))
        self.assertFalse(matches_character_filter("Tifa", selected, available))

    def test_empty_selection_matches_nothing(self):
        self.assertFalse(matches_character_filter("Cloud", set(), {"Cloud", "Tifa"}))

    def test_repeated_selection_updates_do_not_stick_to_previous_filter(self):
        available = {"Cloud", "Tifa", "Aerith"}
        selected = {"Cloud", "Tifa"}
        self.assertTrue(matches_character_filter("Tifa", selected, available))
        selected.remove("Tifa")
        self.assertFalse(matches_character_filter("Tifa", selected, available))
        selected.add("Aerith")
        self.assertTrue(matches_character_filter("Aerith", selected, available))
        self.assertFalse(matches_character_filter("Cloud", {"Aerith"}, available))

    def test_rescan_preserves_choices_and_adds_new_characters(self):
        result = update_character_selection({"Cloud"}, {"Cloud", "Tifa"}, {"Cloud", "Aerith"})
        self.assertEqual(result, {"Cloud", "Aerith"})

    def test_first_scan_selects_every_character(self):
        self.assertEqual(update_character_selection(set(), set(), {"Cloud", "Tifa"}), {"Cloud", "Tifa"})


if __name__ == "__main__":
    unittest.main()
