import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import wardrobe
import wardrobe_gui
import manage


class TemplateUpdateTests(unittest.TestCase):
    def test_template_character_includes_outfit_variants(self):
        self.assertEqual(wardrobe._template_character("Yuffie_Integrade"), "Yuffie")
        self.assertEqual(wardrobe._template_character("Tifa_Integrade_Beach"), "Tifa")
        self.assertIsNone(wardrobe._template_character("Tifa_Beach"))

    def test_update_templates_repairs_old_variants_only(self):
        with tempfile.TemporaryDirectory() as mods:
            for name in ("Yuffie_Integrade", "Tifa_Integrade_Beach", "Cloud_Integrade"):
                pak_dir = pathlib.Path(mods, name, "Content", "Paks", "WindowsNoEditor")
                pak_dir.mkdir(parents=True)
                utoc = pak_dir / f"{name}.utoc"
                utoc.touch()

            old = "1.004"
            new = "1.005"
            mf = types.SimpleNamespace(OLD=old, NEW=new, ERR="?")
            mf.utoc_format = lambda path: old if "Integrade_Beach" in path or "Yuffie" in path else new
            updater = mock.Mock()
            updater.side_effect = lambda candidate, *args, **kwargs: candidate.update(format=new)
            retrofit = types.ModuleType("retrofit")
            retrofit.mf = mf
            retrofit.update_format = updater
            logs = []

            with mock.patch.object(wardrobe, "MODS", mods), \
                 mock.patch.object(wardrobe, "original_backup", return_value="original") as original, \
                 mock.patch.dict(sys.modules, {"retrofit": retrofit}):
                updated, failed = wardrobe.update_templates(logs.append)

        self.assertEqual([item["name"] for item in updated], ["Tifa_Integrade_Beach", "Yuffie_Integrade"])
        self.assertEqual(failed, [])
        self.assertEqual(updater.call_count, 2)
        self.assertEqual(original.call_count, 2)
        self.assertTrue(all(c.kwargs["original"] == "original" for c in updater.call_args_list))

    def test_setup_help_urls_are_separate_clickable_segments(self):
        parts = wardrobe_gui._url_parts(
            "Install the mods: https://example.test/one  https://example.test/two."
        )
        self.assertEqual([url for _, url in parts if url], [
            "https://example.test/one", "https://example.test/two",
        ])
        self.assertEqual("".join(text for text, _ in parts),
                         "Install the mods: https://example.test/one  https://example.test/two.")

    def test_convert_folder_can_rebuild_previously_converted_source(self):
        with mock.patch.object(manage, "batch_items", return_value=["original.pak"]), \
             mock.patch.object(manage, "_already", return_value="installed costume"), \
             mock.patch.object(wardrobe, "run", return_value={
                 "mod": "rebuilt costume", "installed": "installed costume",
             }) as run:
            done, skipped, failed = manage.convert_folder(
                "downloads", install=True, skip_existing=False, log=lambda _: None, out="rebuilt output")

        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], "original.pak")
        self.assertTrue(run.call_args.kwargs["install"])
        self.assertEqual(run.call_args.kwargs["out"], "rebuilt output")
        self.assertEqual(done, [("original.pak", "installed costume")])
        self.assertEqual(skipped, [])
        self.assertEqual(failed, [])


if __name__ == "__main__":
    unittest.main()
