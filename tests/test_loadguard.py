import os, struct, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "py"))
import loadguard as lg  # noqa: E402


class LoadGuardTests(unittest.TestCase):
    base, cave = 0x7FF600000000, 0x7FF5FFFF0000

    def test_stub_jumps_back_to_the_call_and_past_it(self):
        s = lg.stub(self.cave, self.base)
        self.assertEqual(len(s), 23)
        self.assertEqual(s[:6], bytes.fromhex("488b0e4885c9"))
        self.assertEqual(s[6:8], bytes.fromhex("7408"))                     # je to the null path at +16
        call = self.cave + 16 + struct.unpack_from("<i", s, 12)[0]
        after = self.cave + 23 + struct.unpack_from("<i", s, 19)[0]
        self.assertEqual(call, self.base + lg.CALL)
        self.assertEqual(after, self.base + lg.AFTER)
        self.assertEqual(s[16:18], bytes.fromhex("31c0"))

    def test_site_jump_is_recognised_and_original_is_not(self):
        p = lg.patched_ctx(self.cave, self.base)
        self.assertEqual(len(p), len(lg.EXPECT))
        self.assertEqual(lg._cave_of(p, self.base), self.cave)
        self.assertIsNone(lg._cave_of(lg.EXPECT, self.base))
        self.assertEqual(lg.EXPECT[lg.SITE - lg.CTX:][:6], lg.ORIG_SITE)


if __name__ == "__main__":
    unittest.main()
