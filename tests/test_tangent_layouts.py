import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import modmesh
import build
import numpy as np


class TangentLayoutTests(unittest.TestCase):
    def test_accepts_4_byte_rebirth_tangents(self):
        data = bytes(range(16))
        out = modmesh.parse_tangent_data(4, 4, data, 4)
        self.assertEqual(out.nbytes, 16)

    def test_accepts_8_byte_packed_normal_pairs(self):
        data = bytes(range(32))
        out = modmesh.parse_tangent_data(8, 4, data, 4)
        self.assertEqual(out.nbytes, 32)

    def test_build_disables_high_precision_flag_when_replacing_tangents(self):
        template = {
            "pos": np.zeros((1, 3), dtype=np.float32),
            "sections": [{"material": 0, "baseVertex": 0, "vertices": 1}],
            "slotNames": ["Skin"],
            "color": np.full((1, 4), 255, dtype=np.uint8),
            "indexSize": 2,
            "nTex": 1,
            "highTan": 1,
        }
        source = {
            "bones": [{"name": "root", "parent": -1}],
            "vertices": 1,
            "influences": 1,
            "bone": np.zeros((1, 1), dtype=np.uint16),
            "weight": np.ones((1, 1), dtype=np.uint16),
            "weight16": False,
            "sections": [{"material": 0, "baseVertex": 0, "vertices": 1,
                          "baseIndex": 0, "triangles": 1, "boneMap": [0]}],
            "materials": [{"slot": "Skin"}],
            "pos": np.zeros((1, 3), dtype=np.float32),
            "index": np.zeros(1, dtype=np.uint32),
            "tangent": np.zeros((1, 2), dtype=np.uint32),
            "uv": np.zeros((1, 1, 2), dtype=np.float32),
        }
        with mock.patch.object(build, "tangents_from_packed", return_value=np.zeros(1, dtype=np.uint32)):
            result = build.build(template, [{"name": "root", "parent": -1}], source, log=lambda _: None)
        self.assertEqual(result["tangentElem"], 4)
        self.assertEqual(result["highTan"], 0)

    def test_rejects_unknown_element_size(self):
        with self.assertRaisesRegex(ValueError, "unsupported tangent element size 16"):
            modmesh.parse_tangent_data(16, 4, bytes(64), 4)

    def test_rejects_vertex_count_mismatch(self):
        with self.assertRaisesRegex(ValueError, "invalid tangent buffer"):
            modmesh.parse_tangent_data(8, 3, bytes(24), 4)


if __name__ == "__main__":
    unittest.main()
