import os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "py"))
import crashguard as cg  # noqa: E402


class CrashGuardLaunchTests(unittest.TestCase):
    def test_lua_starts_one_process_for_both_fixes(self):
        lua = cg._lua(["WardrobeVII.exe", "crashguard"], "x.log")
        self.assertEqual(lua.count("os.execute"), 1)
        self.assertEqual(lua.count("start \"\""), 1)

    def test_hand_edited_launcher_is_stale(self):
        with tempfile.TemporaryDirectory() as game:
            mods = cg._ue4ss(game)
            os.makedirs(os.path.join(mods, cg.MOD, "Scripts"))
            main = os.path.join(mods, cg.MOD, "Scripts", "main.lua")
            good = cg._lua(cg._command(), cg.logfile(game))
            open(main, "w", encoding="utf-8").write(good + "local cmd2 = [=[start \"\" /b pythonw.exe other.py]=]\n")
            self.assertIn(cg.status(game), ("stale", "game-updated"))
            open(main, "w", encoding="utf-8").write(good)
            self.assertIn(cg.status(game), ("ok", "game-updated"))
