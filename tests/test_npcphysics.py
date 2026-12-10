import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import npcphysics


def _has_iostore():
    try:
        import convert  # noqa: F401
        from convert import iostore  # noqa: F401
        from cityhash import package_id  # noqa: F401
        return True
    except Exception:
        return False


class NpcPhysicsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.game = base / "game"
        (self.game / "End" / "Content" / "Paks" / "~mods").mkdir(parents=True)
        self.backups = base / "backups"
        self.logs = []
        self.source_utoc = base / "pakchunk15-WindowsNoEditor.utoc"
        self.source_utoc.write_bytes(b"game source")
        self.source_ucas = self.source_utoc.with_suffix(".ucas")
        self.source_ucas.write_bytes(b"game chunks")
        patch = mock.patch.object(npcphysics, "_scarlet_source", return_value=str(self.source_utoc))
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(npcphysics, "_build_scarlet_overlay", side_effect=self._build_scarlet_overlay)
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def log(self, s):
        self.logs.append(s)

    def _build_scarlet_overlay(self, source, level, out_dir):
        base = npcphysics.scarlet_base_name(level)
        for extension in npcphysics.SCARLET_EXTS:
            (Path(out_dir) / (base + extension)).write_bytes((level + extension).encode())
        source_files = {}
        for extension in (".utoc", ".ucas"):
            stat = os.stat(str(source)[:-5] + extension)
            source_files[extension] = (stat.st_size, stat.st_mtime_ns)
        return {
            "source": os.path.abspath(source),
            "source_files": source_files,
            "outputs": {
                extension: npcphysics._sha(str(Path(out_dir) / (base + extension)))
                for extension in npcphysics.SCARLET_EXTS
            },
        }

    def dst(self):
        return Path(npcphysics._dst(str(self.game)))

    def test_bundle_has_every_strength(self):
        self.assertTrue(npcphysics.bundled())
        for lv in npcphysics.LEVELS:
            self.assertEqual(npcphysics.base_name(lv["id"]), f"z_WardrobeVII_NPCPhysics_{lv['label']}_P")

    def test_unknown_strength_is_rejected(self):
        with self.assertRaises(ValueError):
            npcphysics.install(str(self.game), "extreme", str(self.backups), self.log)

    def test_status_off_when_missing(self):
        self.assertEqual(npcphysics.status(str(self.game))["state"], "off")

    @mock.patch.object(npcphysics, "overridden", return_value=[])
    def test_install_switch_and_remove_make_no_backups(self, _):
        npcphysics.install(str(self.game), "natural", str(self.backups), self.log)
        st = npcphysics.status(str(self.game))
        self.assertEqual((st["state"], st["level"]), ("on", "natural"))

        npcphysics.install(str(self.game), "Full", str(self.backups), self.log)
        st = npcphysics.status(str(self.game))
        self.assertEqual((st["state"], st["level"]), ("on", "full"))
        self.assertEqual(sorted(os.listdir(self.dst())),
                         sorted(
                             [npcphysics.base_name("full") + e for e in npcphysics.EXTS]
                             + [npcphysics.scarlet_base_name("full") + e for e in npcphysics.SCARLET_EXTS]
                             + [npcphysics.SCARLET_MANIFEST]
                         ))

        npcphysics.remove(str(self.game), str(self.backups), self.log)
        self.assertFalse(self.dst().exists())
        self.assertEqual(npcphysics.status(str(self.game))["state"], "off")
        # the files are Wardrobe VII's own bundle, so nothing is backed up
        self.assertFalse(self.backups.exists() and os.listdir(self.backups))
        # nothing left behind from staging
        self.assertEqual([d for d in os.listdir(self.dst().parent) if d.startswith(".wardrobe-npcphysics")], [])

    @mock.patch.object(npcphysics, "overridden", return_value=[])
    def test_installing_same_strength_again_is_a_no_op(self, _):
        npcphysics.install(str(self.game), "heavy", str(self.backups), self.log)
        npcphysics.install(str(self.game), "heavy", str(self.backups), self.log)
        self.assertFalse(self.backups.exists() and os.listdir(self.backups))
        self.assertIn("already installed", self.logs[-1])

    def test_scarlet_overlay_changes_make_the_install_modified(self):
        with mock.patch.object(npcphysics, "overridden", return_value=[]):
            npcphysics.install(str(self.game), "natural", str(self.backups), self.log)
            scarlet = self.dst() / (npcphysics.scarlet_base_name("natural") + ".ucas")
            scarlet.write_bytes(b"edited")
            self.assertEqual(npcphysics.status(str(self.game))["state"], "modified")

            npcphysics.install(str(self.game), "natural", str(self.backups), self.log)
            self.source_utoc.write_bytes(b"updated game source")
            self.assertEqual(npcphysics.status(str(self.game))["state"], "modified")

    def test_edited_files_report_modified(self):
        with mock.patch.object(npcphysics, "overridden", return_value=[]):
            npcphysics.install(str(self.game), "full", str(self.backups), self.log)
        (self.dst() / (npcphysics.base_name("full") + ".pak")).write_bytes(b"edited")
        self.assertEqual(npcphysics.status(str(self.game))["state"], "modified")

    @mock.patch.object(npcphysics, "overridden", return_value=[])
    def test_failed_swap_puts_the_old_strength_back(self, _):
        npcphysics.install(str(self.game), "natural", str(self.backups), self.log)
        real = os.replace

        def flaky(a, b):
            if os.path.basename(a).startswith(".wardrobe-npcphysics-stage-"):
                raise OSError("disk full")
            return real(a, b)

        with mock.patch.object(npcphysics.os, "replace", side_effect=flaky):
            with self.assertRaises(OSError):
                npcphysics.install(str(self.game), "heavy", str(self.backups), self.log)
        st = npcphysics.status(str(self.game))
        self.assertEqual((st["state"], st["level"]), ("on", "natural"))

    def test_missing_game_is_an_error(self):
        with self.assertRaises(RuntimeError):
            npcphysics.install(str(Path(self.tmp.name) / "nowhere"), "full", str(self.backups), self.log)

    def test_remove_when_not_installed(self):
        self.assertIsNone(npcphysics.remove(str(self.game), str(self.backups), self.log))

    def test_describe_names_what_it_touches(self):
        d = npcphysics.describe()
        self.assertEqual(set(d), {"affects", "changes", "overrides", "not_covered"})
        self.assertIn("Kyrie_BMN_P", d["overrides"])
        self.assertIn("Scarlet", d["affects"])
        self.assertNotIn("Scarlet", d["not_covered"])
        for who in npcphysics.NOT_COVERED:
            self.assertIn(who, d["not_covered"])

    @unittest.skipUnless(_has_iostore(), "needs the FFVII Rebirth Mesh Patcher lib")
    def test_overridden_finds_other_mods_with_the_same_bodies_but_not_ours(self):
        other = self.game / "End" / "Content" / "Paks" / "~mods" / "Some Kyrie Mod"
        other.mkdir()
        src = Path(npcphysics.BUNDLE) / "full"
        for e in npcphysics.EXTS:
            shutil.copy(src / (npcphysics.base_name("full") + e), other / ("Kyrie_BMN_P" + e))
        npcphysics.install(str(self.game), "full", str(self.backups), self.log)
        found = npcphysics.overridden(str(self.game))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["mod"], "Some Kyrie Mod")
        self.assertEqual(found[0]["name"], "Kyrie_BMN_P")
        expected = [name for path, name in npcphysics.TARGETS.items() if path != npcphysics.SCARLET_TARGET]
        self.assertEqual(sorted(found[0]["bodies"]), sorted(expected))
        self.assertTrue(found[0]["physics_only"])
        self.assertTrue(any("takes priority over Kyrie_BMN_P" in s for s in self.logs))


if __name__ == "__main__":
    unittest.main()
