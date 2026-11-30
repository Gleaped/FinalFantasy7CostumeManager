import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import wardrobe


class BulkRepairScopeTests(unittest.TestCase):
    def test_character_list_is_read_from_bundled_targets(self):
        names = wardrobe.bulk_repair_characters()
        self.assertIn("Cloud", names)
        self.assertIn("Sephiroth", names)
        self.assertIn("Zack", names)
        self.assertEqual(names, sorted(names, key=str.casefold))

    def test_selection_is_case_and_punctuation_insensitive(self):
        names, keys = wardrobe._bulk_repair_scope(["red xiii", "tIfA"])
        self.assertEqual(names, ["RedXIII", "Tifa"])
        self.assertEqual(keys, {"redxiii", "tifa"})

    def test_empty_selection_is_rejected(self):
        with self.assertRaises(wardrobe.WardrobeError):
            wardrobe._bulk_repair_scope([])

    def test_other_and_unknown_characters_are_excluded(self):
        _, keys = wardrobe._bulk_repair_scope(["Cloud"])
        self.assertTrue(wardrobe._candidate_in_bulk_scope({"character": "Cloud"}, keys))
        self.assertFalse(wardrobe._candidate_in_bulk_scope({"character": "Tifa"}, keys))
        self.assertFalse(wardrobe._candidate_in_bulk_scope({"character": None}, keys))
        self.assertFalse(wardrobe._candidate_in_bulk_scope({}, keys))


if __name__ == "__main__":
    unittest.main()
