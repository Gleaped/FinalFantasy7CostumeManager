"""Blending a hard upper edge of a costume's own breast weights into the chest."""
import pathlib
import struct
import sys
import unittest

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import inject  # noqa: E402

K = 4
NAMES = ["C_Spine_d", "L_Breast_a_Phy", "R_Breast_a_Phy", "Skin"]


def _chest(weight_of_z):
    """A front chest surface with a breast bulge on each side at z 130. Every vertex is
    weighted to the spine plus `weight_of_z(z)` to its side's breast bone (|y| 2..10)."""
    ys = np.arange(-12.0, 12.01, 1.0)
    zs = np.arange(110.0, 165.01, 0.5)
    Y, Z = np.meshgrid(ys, zs)
    X = 4.0 + 10.0 * np.exp(-((Z - 130.0) ** 2 + (np.abs(Y) - 6.0) ** 2) / 30.0)
    pos = np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)
    sw = np.zeros((len(pos), 2 * K), np.uint8)
    for v, (_, y, z) in enumerate(pos):
        f = weight_of_z(z) if 2.0 <= abs(y) <= 10.0 else 0.0
        q = int(round(f * 255))
        sw[v, 0], sw[v, K] = 0, 255 - q                        # spine
        sw[v, 1], sw[v, K + 1] = (1 if y < 0 else 2), q         # own side's breast
    return {
        "pos": pos,
        "nBones": 3,
        "boneInfo": struct.pack("<IIi", 0, 0, -1) + struct.pack("<IIi", 1, 0, 0) + struct.pack("<IIi", 2, 0, 0),
        "bonePose": b"".join(struct.pack("<10f", 0, 0, 0, 1, *p, 1, 1, 1)
                             for p in ([0, 0, 130], [8, -6, 0], [8, 6, 0])),
        "materials": [struct.pack("<iII", 0, 3, 0) + bytes(28)],
        "sections": [{"material": 0, "baseVertex": 0, "vertices": len(pos), "boneMap": [0, 1, 2], "maxInf": 2}],
        "swMaxInf": K, "sw16": 0, "swVariable": 0,
        "swData": sw.tobytes(),
    }


def _hard(z):
    # full breast weight up to a line above the nipple, then none: the shelf
    return 0.6 if 115.0 <= z <= 138.0 else 0.0


def _soft(z):
    # the breast weight fades out over 20 cm above the nipple
    if z < 115.0: return 0.0
    if z <= 130.0: return 0.6
    t = min(1.0, (z - 130.0) / 20.0)
    return 0.6 * (1 - t * t * (3 - 2 * t))


def _breast(m):
    gb, w = inject.skin(m)
    return (w * np.isin(gb, (1, 2))).sum(1), (w * (gb == 0)).sum(1), w


class ChestEdgeTests(unittest.TestCase):
    def test_hard_edge_is_detected_and_soft_edge_is_not(self):
        hard = inject.chest_edge_hardness(_chest(_hard), NAMES)
        soft = inject.chest_edge_hardness(_chest(_soft), NAMES)
        self.assertEqual(set(hard), {"L", "R"})
        for side in "LR":
            self.assertGreater(hard[side], inject.EDGE_SLOPE)
            self.assertLess(soft[side], inject.EDGE_SLOPE)

    def test_hard_edge_is_blended_into_the_chest(self):
        m = _chest(_hard)
        before, _, _ = _breast(m)
        self.assertTrue(inject.soften_chest_edge(m, NAMES, log=lambda _: None))
        after, spine, w = _breast(m)
        z, y = m["pos"][:, 2], m["pos"][:, 1]
        own = (np.abs(y) >= 3) & (np.abs(y) <= 9)
        # the edge now fades: less just under the old line, some weight above it
        self.assertTrue((after[own & (z == 137.0)] < before[own & (z == 137.0)] - 0.05).all())
        self.assertTrue((after[own & (z == 140.0)] > 0.1).all())
        self.assertTrue((after[own & (z == 140.0)] < after[own & (z == 136.0)]).all())
        # nothing at or below the nipple line changes, and the peak weight does not grow
        self.assertTrue(np.array_equal(after[z <= 129.0], before[z <= 129.0]))
        self.assertLessEqual(after.max(), before.max() + 1 / 255)
        # the removed weight goes back to the chest bone: every vertex still sums to one
        np.testing.assert_allclose(w.sum(1), 1.0, atol=1e-9)
        np.testing.assert_allclose(after + spine, 1.0, atol=1e-9)
        # and the edge no longer counts as hard
        for v in inject.chest_edge_hardness(m, NAMES).values():
            self.assertLess(v, inject.EDGE_SLOPE)

    def test_soft_edge_is_left_alone(self):
        m = _chest(_soft)
        sw = m["swData"]
        self.assertFalse(inject.soften_chest_edge(m, NAMES, log=lambda _: None))
        self.assertEqual(m["swData"], sw)

    def test_softening_twice_changes_nothing_more(self):
        m = _chest(_hard)
        self.assertTrue(inject.soften_chest_edge(m, NAMES, log=lambda _: None))
        once = m["swData"]
        self.assertFalse(inject.soften_chest_edge(m, NAMES, log=lambda _: None))
        self.assertEqual(m["swData"], once)

    def test_back_of_the_chest_is_left_alone(self):
        m = _chest(_hard)
        m["pos"][:, 0] *= -1          # the surface is now behind the spine
        sw = m["swData"]
        self.assertFalse(inject.soften_chest_edge(m, NAMES, log=lambda _: None))
        self.assertEqual(m["swData"], sw)

    def test_mesh_without_breast_bones_is_left_alone(self):
        m = _chest(_hard)
        names = ["C_Spine_d", "L_Other", "R_Other", "Skin"]
        sw = m["swData"]
        self.assertEqual(inject.chest_edge_hardness(m, names), {})
        self.assertFalse(inject.soften_chest_edge(m, names, log=lambda _: None))
        self.assertEqual(m["swData"], sw)


if __name__ == "__main__":
    unittest.main()
