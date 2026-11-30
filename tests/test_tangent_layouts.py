import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import modmesh


class TangentLayoutTests(unittest.TestCase):
    def test_accepts_4_byte_rebirth_tangents(self):
        data = bytes(range(16))
        out = modmesh.parse_tangent_data(4, 4, data, 4)
        self.assertEqual(out.nbytes, 16)

    def test_accepts_8_byte_packed_normal_pairs(self):
        data = bytes(range(32))
        out = modmesh.parse_tangent_data(8, 4, data, 4)
        self.assertEqual(out.nbytes, 32)

    def test_rejects_unknown_element_size(self):
        with self.assertRaisesRegex(ValueError, "unsupported tangent element size 16"):
            modmesh.parse_tangent_data(16, 4, bytes(64), 4)

    def test_rejects_vertex_count_mismatch(self):
        with self.assertRaisesRegex(ValueError, "invalid tangent buffer"):
            modmesh.parse_tangent_data(8, 3, bytes(24), 4)


if __name__ == "__main__":
    unittest.main()
