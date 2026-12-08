import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py"))
import costume_menu


def flat(entries, prefix=""):
    out = {}
    for e in entries:
        if e[0] == "action":
            out[prefix + e[1]] = e[3]
        elif e[0] == "submenu":
            out.update(flat(e[2], prefix))
    return out


def costume(**kw):
    base = dict(kind="dresscode", utoc="a.utoc", path="a", label="A", character="Tifa", status="ready",
                format="1.005", enabled=True, models=["/Game/x"])
    base.update(kw)
    return base


class CostumeMenuTests(unittest.TestCase):
    def test_empty_selection_has_no_menu(self):
        self.assertEqual(costume_menu.menu([]), [])

    def test_rebirth_menu_holds_every_costume_action(self):
        keys = flat(costume_menu.menu([costume()], ctx=dict(models=[dict(id="m1", label="M")], presets=["Female - Natural"])))
        for key in ("turn_off", "check", "physics:all", "rebuild:wardrobe", "model:m1", "default:m1",
                    "preset:Female - Natural", "to_remake", "open", "remove", "import_model"):
            self.assertIn(key, keys)
        self.assertNotIn("update", keys)
        self.assertNotIn("restore", keys)

    def test_old_format_offers_update_and_blocks_conversion(self):
        keys = flat(costume_menu.menu([costume(format="1.004")]))
        self.assertTrue(keys["update"])
        self.assertFalse(keys["to_remake"])

    def test_patched_costume_offers_restore(self):
        ctx = dict(records={"a.utoc": dict(installed=None, patches=["A"], model=None)})
        self.assertTrue(flat(costume_menu.menu([costume()], ctx=ctx))["restore"])

    def test_mixed_on_and_off_selection_cannot_toggle(self):
        keys = flat(costume_menu.menu([costume(), costume(utoc="b", enabled=False)]))
        self.assertFalse(keys["turn_off"])

    def test_turned_off_selection_offers_turn_on_only(self):
        keys = flat(costume_menu.menu([costume(enabled=False)]))
        self.assertTrue(keys["turn_on"])
        self.assertFalse(keys["physics:all"])

    def test_busy_disables_writes_but_not_open(self):
        keys = flat(costume_menu.menu([costume()], ctx=dict(busy=True)))
        self.assertFalse(keys["turn_off"])
        self.assertFalse(keys["remove"])
        self.assertTrue(keys["open"])
        self.assertTrue(keys["check"])

    def test_remake_menu_converts_to_rebirth(self):
        keys = flat(costume_menu.menu([costume(kind="remake", game="Remake")], game="Remake"))
        self.assertTrue(keys["to_rebirth"])
        self.assertNotIn("physics:all", keys)

    def test_separators_are_tidy(self):
        entries = costume_menu.menu([costume()], game="Remake")
        self.assertNotEqual(entries[0][0], "separator")
        self.assertNotEqual(entries[-1][0], "separator")
        for a, b in zip(entries, entries[1:]):
            self.assertFalse(a[0] == b[0] == "separator")


if __name__ == "__main__":
    unittest.main()


class OwnPhysicsMenuTests(unittest.TestCase):
    def test_costume_with_its_own_physics_can_take_the_regions_it_lacks(self):
        keys = flat(costume_menu.menu([costume(status="has physics")]))
        self.assertTrue(keys["physics:all"])
        self.assertTrue(keys["physics:lower"])
        self.assertTrue(keys["rebuild:all"])

    def test_built_in_physics_still_cannot_be_patched(self):
        keys = flat(costume_menu.menu([costume(status="native")]))
        self.assertFalse(keys["physics:all"])

    def test_yuffie_uses_the_standard_physics_menu(self):
        entries = costume_menu.menu(
            [costume(character="Yuffie")],
            ctx=dict(models=[dict(id="tifa-model", label="Tifa model")]),
        )
        submenu_labels = [entry[1] for entry in entries if entry[0] == "submenu"]
        keys = flat(entries)
        self.assertIn("Body physics", submenu_labels)
        self.assertIn("Physics model", submenu_labels)
        self.assertTrue(keys["physics:all"])
        self.assertTrue(keys["model:tifa-model"])
