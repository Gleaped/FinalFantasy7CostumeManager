import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py"))
import wardrobe
import bodypresets


class ClearBackupsTests(unittest.TestCase):
    def test_keeps_originals_of_patched_costumes_unless_asked(self):
        with tempfile.TemporaryDirectory() as tmp:
            backups = Path(tmp, "backups"); backups.mkdir()
            keep = backups / "Tifa_before_physics"; keep.mkdir(); (keep / "a.utoc").write_bytes(b"1234")
            model = backups / "Tifa_before_physics_model"; model.mkdir(); (model / "a.utoc").write_bytes(b"12")
            junk = backups / "Old_uninstalled"; junk.mkdir(); (junk / "x").write_bytes(b"123456")
            manifest = Path(tmp, "installed.json")
            manifest.write_text(json.dumps({
                "Tifa": dict(inplace=True, kind="dresscode", backup=str(keep), utoc="u", path="p"),
                "Tifa (physics model)": dict(kind="physics_model", backup=str(model), utoc="u", path="p"),
            }))
            with mock.patch.object(wardrobe, "BACKUPS", str(backups)), mock.patch.object(wardrobe, "MANIFEST", str(manifest)):
                self.assertEqual(wardrobe.backup_usage(), (12, 6))
                freed = wardrobe.clear_backups(log=lambda s: None)
                self.assertEqual(freed, 6)
                self.assertTrue(keep.exists() and model.exists())
                self.assertFalse(junk.exists())
                wardrobe.clear_backups(include_originals=True, log=lambda s: None)
                self.assertFalse(keep.exists())
                self.assertTrue(model.exists())
                self.assertNotIn("Tifa", wardrobe.manifest())
                self.assertIn("Tifa (physics model)", wardrobe.manifest())


class RecordsForTests(unittest.TestCase):
    def test_matches_install_patches_and_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp, "installed.json")
            utoc = os.path.join(tmp, "Mods", "X", "c.utoc")
            manifest.write_text(json.dumps({
                "X (added)": dict(kind="added", path=os.path.join(tmp, "Mods", "X")),
                "X": dict(inplace=True, kind="dresscode", utoc=utoc),
                "X (1.005 update)": dict(inplace=True, kind="format", utoc=utoc),
                "X (physics model)": dict(kind="physics_model", utoc=utoc),
            }))
            with mock.patch.object(wardrobe, "MANIFEST", str(manifest)):
                r = wardrobe.records_for(dict(kind="dresscode", path=os.path.join(tmp, "Mods", "X"), utoc=utoc))
            self.assertEqual(r["installed"], "X (added)")
            self.assertEqual(r["patches"], ["X", "X (1.005 update)"])
            self.assertEqual(r["model"], "X (physics model)")


class ArchiveTests(unittest.TestCase):
    def test_zip_extracts_without_7zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            z = Path(tmp, "mod.zip")
            with zipfile.ZipFile(z, "w") as f: f.writestr("Mod/a.pak", b"pak")
            with mock.patch.object(wardrobe, "SEVENZIP", os.path.join(tmp, "missing.exe")):
                out = wardrobe.extract_archive(str(z), os.path.join(tmp, "out"))
            self.assertTrue(Path(out, "Mod", "a.pak").is_file())

    def test_zip_slip_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            z = Path(tmp, "evil.zip")
            with zipfile.ZipFile(z, "w") as f: f.writestr("../escape.txt", b"x")
            with self.assertRaises(wardrobe.WardrobeError):
                wardrobe.extract_archive(str(z), os.path.join(tmp, "out"))
            self.assertFalse(Path(tmp, "escape.txt").exists())


class ComponentsTests(unittest.TestCase):
    def test_self_contained_reader_needs_no_dotnet(self):
        with tempfile.TemporaryDirectory() as tmp:
            reader = os.path.join(tmp, "WardrobeReader.exe")
            with mock.patch.object(wardrobe, "READER", reader):
                self.assertFalse(wardrobe.reader_needs_dotnet())
                Path(tmp, "WardrobeReader.runtimeconfig.json").write_text(json.dumps(
                    {"runtimeOptions": {"framework": {"name": "Microsoft.NETCore.App", "version": "10.0.0"}}}))
                self.assertTrue(wardrobe.reader_needs_dotnet())

    def test_no_component_asks_for_a_nexus_key(self):
        text = " ".join(str(v) for c in wardrobe.components() for v in c.values())
        self.assertNotIn("API key", text)
        self.assertNotIn("nexus_api_key", Path(wardrobe.__file__).read_text(encoding="utf-8"))


class BodyPresetTests(unittest.TestCase):
    def test_three_per_gender(self):
        names = list(bodypresets.bundled())
        self.assertEqual(len(names), 6)
        self.assertEqual(len(bodypresets.choices("Tifa")), 3)
        self.assertEqual(len(bodypresets.choices("Cloud")), 3)
        self.assertTrue(all(n.startswith("Female - ") for n in bodypresets.choices("Aerith")))
        self.assertTrue(all(n.startswith("Male - ") for n in bodypresets.choices("Barret")))

    def test_replace_moves_other_presets_to_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(bodypresets.presets_dir(tmp)); d.mkdir(parents=True)
            (d / "Someone - Old.json").write_text("{}")
            (d / "_characters").mkdir()
            written, moved = bodypresets.install(tmp, log=lambda s: None, replace_others=True, backups=os.path.join(tmp, "bk"))
            self.assertEqual(len(written), 6)
            self.assertEqual(len(moved), 1)
            self.assertFalse((d / "Someone - Old.json").exists())
            self.assertTrue((d / "_characters").is_dir())
            self.assertEqual(bodypresets.installed_others(tmp), [])


if __name__ == "__main__":
    unittest.main()
