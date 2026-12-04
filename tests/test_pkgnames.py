import os, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "py"))
from pkgnames import package_name  # noqa: E402


class PackageNameTests(unittest.TestCase):
    def test_game_content(self):
        self.assertEqual(package_name("../../../End/Content/", "Character/Player/PC0002_00_Tifa_Standard/Material/Skin.uasset"),
                         "/Game/Character/Player/PC0002_00_Tifa_Standard/Material/Skin")

    def test_dresscode_plugin_content(self):
        self.assertEqual(package_name("../../../End/Mods/Outfit/Content/", "Assets/Materials/Body.uasset"),
                         "/Outfit/Assets/Materials/Body")

    def test_only_packages(self):
        self.assertIsNone(package_name("../../../End/Content/", "Character/X.ubulk"))
        self.assertIsNone(package_name("../../../Engine/", "Shaders/X.uasset"))


if __name__ == "__main__":
    unittest.main()
