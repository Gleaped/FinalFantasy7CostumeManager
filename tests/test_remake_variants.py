import os, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "py"))
import pakv4, manage  # noqa: E402


class RemakeVariantTests(unittest.TestCase):
    def _pak(self, d, name, files):
        return pakv4.write(os.path.join(d, name), "../../../End/Content/", {f: b"x" for f in files})

    def test_shared_pak_plus_alternatives_gives_one_version_each(self):
        with tempfile.TemporaryDirectory() as d:
            common = self._pak(d, "Outfit_Common_P.pak", ["Character/Player/PC0002/Tex/Skin_C.uasset"])
            alts = [self._pak(d, f"Outfit_{v}_P.pak", ["Character/Player/PC0002/Model/PC0002_00_Mesh.uasset"])
                    for v in ("White", "Black", "Plain")]
            versions = manage.remake_variants([common] + alts)
            self.assertEqual(set(versions), {"White", "Black", "Plain"})
            for name, paks in versions.items():
                self.assertEqual(paks[0], common)
                self.assertEqual(len(paks), 2)
                self.assertIn(name, os.path.basename(paks[1]))

    def test_paks_that_do_not_overlap_are_one_mod(self):
        with tempfile.TemporaryDirectory() as d:
            a = self._pak(d, "Mod_A_P.pak", ["Character/A.uasset"])
            b = self._pak(d, "Mod_B_P.pak", ["Character/B.uasset"])
            self.assertEqual(manage.remake_variants([a, b]), {})

    def test_unreadable_paks_fall_back_to_the_shared_name(self):
        with tempfile.TemporaryDirectory() as d:
            paks = []
            for n in ("Outfit_Common.pak", "Outfit_Red.pak", "Outfit_Blue.pak"):
                p = os.path.join(d, n); open(p, "wb").write(b"not a pak"); paks.append(p)
            self.assertEqual(set(manage.remake_variants(paks)), {"Red", "Blue"})


if __name__ == "__main__":
    unittest.main()
