import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import wardrobe


class CostumeValidationTests(unittest.TestCase):
    def test_validate_reports_outdated_and_unreadable_costumes(self):
        outdated = {"label": "Old outfit", "format": wardrobe.OLD_FORMAT, "enabled": True}
        unreadable = {"label": "Unreadable outfit", "format": "?", "enabled": True}
        current = {"label": "Current outfit", "format": wardrobe.NEW_FORMAT, "enabled": True}
        log = []

        result = wardrobe.validate([outdated, unreadable, current], log.append)

        self.assertEqual(result["likely_crash"], [outdated])
        self.assertEqual(result["unreadable"], [unreadable])
        self.assertEqual(result["no_known_risk"], [current])
        self.assertTrue(any("LIKELY CRASH RISK" in line for line in log))
        self.assertTrue(any("UNVERIFIED" in line for line in log))

    def test_validate_requires_a_selection(self):
        with self.assertRaises(wardrobe.WardrobeError):
            wardrobe.validate([])

    def test_repair_updates_only_selected_enabled_outdated_costumes(self):
        outdated = {"label": "Old outfit", "format": wardrobe.OLD_FORMAT, "enabled": True, "utoc": "old.utoc"}
        disabled = {"label": "Disabled outfit", "format": wardrobe.OLD_FORMAT, "enabled": False, "utoc": "disabled.utoc"}
        current = {"label": "Current outfit", "format": wardrobe.NEW_FORMAT, "enabled": True, "utoc": "current.utoc"}
        selected = [outdated, disabled, current]

        def update(candidate, **kwargs):
            candidate["format"] = wardrobe.NEW_FORMAT

        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(wardrobe, "SCAN_CACHE", str(Path(temp_dir) / "missing-cache.json")), \
                 mock.patch.object(wardrobe, "update_format", side_effect=update) as update_mock, \
                 mock.patch.object(wardrobe, "retrofit_candidates", return_value=selected):
                result = wardrobe.repair_and_validate(selected, log=lambda _: None)

        update_mock.assert_called_once()
        self.assertIs(update_mock.call_args.args[0], outdated)
        self.assertEqual(result["updated"], [outdated])
        self.assertEqual(result["disabled"], [disabled])
        self.assertEqual(result["validation"]["likely_crash"], [disabled])
        self.assertFalse(result["validation"]["unreadable"])


if __name__ == "__main__":
    unittest.main()
