import os, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "py"))
import texroles  # noqa: E402

MOD = "/Costume/Assets/Materials/"
GAME = "/Game/Character/Player/PC0003_00_Aerith_Standard/Texture/"


class ClassifyNameTests(unittest.TestCase):
    def test_game_suffixes(self):
        self.assertEqual(texroles.classify_name("PC0003_00_Skin_C"), ("pc0003_00_skin", "C"))
        self.assertEqual(texroles.classify_name("PC0003_00_Head_Mr"), ("pc0003_00_head", "Mr"))
        self.assertEqual(texroles.classify_name("PC0003_00_Hair_NB"), ("pc0003_00_hair", "NB"))

    def test_painting_tool_names(self):
        self.assertEqual(texroles.classify_name("Heels_BaseColor")[1], "C")
        self.assertEqual(texroles.classify_name("Heels_Normal_DX")[1], "N")
        self.assertEqual(texroles.classify_name("Coat_Roughness_4096px")[1], "Mg")
        self.assertEqual(texroles.classify_name("Coat_Metallic")[1], "Mr")

    def test_names_that_say_nothing(self):
        for leaf in ("body", "cow_fix", "aerith_tatto", "423414", "Doro"):
            self.assertIsNone(texroles.classify_name(leaf), leaf)


class FillUnnamedTests(unittest.TestCase):
    FMT = {MOD + "aerith_tatto": "PF_BC7", MOD + "cow_fix": "PF_DXT1", MOD + "nmr": "PF_BC5",
           MOD + "mask": "PF_BC4", MOD + "Body": None, GAME + "PC0003_00_Skin_N": "PF_BC5"}

    def fill(self, tex, unnamed, own=lambda n: n.startswith(MOD)):
        return texroles.fill_unnamed(tex, unnamed, self.FMT.get, own)

    def test_single_unnamed_colour_texture_becomes_the_colour_map(self):
        # the Aerith cow costume: body material whose only texture is "aerith_tatto"
        tex, notes = self.fill({}, [MOD + "aerith_tatto"])
        self.assertEqual(tex, {"C": MOD + "aerith_tatto"})
        self.assertTrue(notes)

    def test_bc5_becomes_the_normal_map(self):
        tex, _ = self.fill({}, [MOD + "nmr", MOD + "cow_fix"])
        self.assertEqual(tex, {"C": MOD + "cow_fix", "N": MOD + "nmr"})

    def test_grey_maps_and_non_textures_are_left_alone(self):
        tex, notes = self.fill({}, [MOD + "mask", MOD + "Body"])
        self.assertEqual(tex, {})
        self.assertEqual(notes, [])

    def test_named_maps_are_never_replaced(self):
        tex, _ = self.fill({"C": MOD + "Jacket_C", "N": MOD + "Jacket_N"}, [MOD + "cow_fix", MOD + "nmr"])
        self.assertEqual(tex, {"C": MOD + "Jacket_C", "N": MOD + "Jacket_N"})

    def test_borrowed_game_maps_are_dropped_for_a_mod_colour_map(self):
        tex, notes = self.fill({"N": GAME + "PC0003_00_Skin_N"}, [MOD + "cow_fix"])
        self.assertEqual(tex, {"C": MOD + "cow_fix"})
        self.assertTrue(any("dropped" in n for n in notes))

    def test_mod_texture_wins_over_a_borrowed_one(self):
        fmt = {GAME + "X": "PF_BC7", MOD + "cow_fix": "PF_DXT1"}
        tex, _ = texroles.fill_unnamed({}, [GAME + "X", MOD + "cow_fix"], fmt.get, lambda n: n.startswith(MOD))
        self.assertEqual(tex["C"], MOD + "cow_fix")


class RemakeMapTests(unittest.TestCase):
    def test_tool_names_map_to_remake_suffixes(self):
        self.assertEqual(texroles.remake_map("Jacket_BaseColor"), "C")
        self.assertEqual(texroles.remake_map("Jacket_Normal"), "N")
        self.assertEqual(texroles.remake_map("Jacket_Opacity"), "A")
        # Remake packs metallic and roughness into one M map, so they are not guessed
        self.assertIsNone(texroles.remake_map("Jacket_Roughness"))
        self.assertIsNone(texroles.remake_map("body"))


if __name__ == "__main__":
    unittest.main()
