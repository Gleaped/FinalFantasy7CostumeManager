import pathlib
import struct
import sys
import unittest
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import inject


class PhysicsProfileTests(unittest.TestCase):
    def test_smooth_radial_falloff_is_bounded_and_monotonic(self):
        d = np.array([0.0, 6.0, 10.0, 17.0, 30.0])
        w = inject._smooth(d, 6.0, 17.0)
        self.assertTrue(np.all(w >= 0.0))
        self.assertTrue(np.all(w <= 1.0))
        self.assertTrue(np.all(np.diff(w) <= 0.0))
        self.assertEqual(w[0], 1.0)
        self.assertEqual(w[-1], 0.0)

    def test_directional_gates_have_smooth_endpoints(self):
        v = np.array([-5.0, 0.0, 5.0, 10.0, 15.0])
        above = inject._gate_above(v, 0.0, 10.0)
        below = inject._gate_below(v, 0.0, 10.0)
        self.assertEqual(above[0], 0.0)
        self.assertEqual(above[3], 1.0)
        self.assertEqual(below[0], 1.0)
        self.assertEqual(below[3], 0.0)
        self.assertTrue(np.all(np.diff(above) >= 0.0))
        self.assertTrue(np.all(np.diff(below) <= 0.0))

    def test_hip_region_gate_blends_across_wide_boundaries(self):
        hip = np.array([0.0, 0.0, 100.0])
        x = np.array([[-2.0, 6.0, 101.0], [4.0, 6.0, 101.0], [10.0, 6.0, 101.0]])
        z = np.array([[-2.0, 6.0, 101.0], [-2.0, 6.0, 108.5], [-2.0, 6.0, 116.0]])
        side = np.array([[-2.0, -5.0, 101.0], [-2.0, 0.0, 101.0], [-2.0, 5.0, 101.0]])

        x_gate = inject._hips_region_gate(x, hip, "R")
        z_gate = inject._hips_region_gate(z, hip, "R")
        side_gate = inject._hips_region_gate(side, hip, "R")
        np.testing.assert_allclose(x_gate, [1.0, 0.5, 0.0])
        np.testing.assert_allclose(z_gate, [1.0, 0.5, 0.0])
        np.testing.assert_allclose(side_gate, [0.0, 0.5, 1.0])

    def test_non_body_bone_influence_fades_smoothly(self):
        arm = np.array([0.0, 0.125, 0.25])
        hair = np.array([0.0, 0.025, 0.05])
        gate = inject._body_influence_gate(arm, np.zeros(3))
        hair_gate = inject._body_influence_gate(np.zeros(3), hair)
        np.testing.assert_allclose(gate, [1.0, 0.5, 0.0])
        np.testing.assert_allclose(hair_gate, [1.0, 0.5, 0.0])
        self.assertTrue(np.all(np.diff(gate) <= 0.0))
        self.assertTrue(np.all(np.diff(hair_gate) <= 0.0))

    def test_anatomical_anchors_ignore_costume_geometry(self):
        body = np.array([[-10.0 - i * 0.01, side * (8.0 + i * 0.05), 86.0] for side in (-1, 1) for i in range(25)])
        dress = np.array([[-20.0 - i * 0.01, side * (4.0 + i * 0.04), 78.0] for side in (-1, 1) for i in range(25)])
        pos = np.concatenate((body, dress))
        mesh = {
            "pos": pos,
            "sections": [
                {"material": 0, "baseVertex": 0, "vertices": len(body)},
                {"material": 1, "baseVertex": len(body), "vertices": len(dress)},
            ],
        }
        slots = ["Tifa_skin_nude", "Velvet_Dress"]
        allowed = np.ones(len(pos), dtype=bool)
        anchors = inject.anatomical_mask(mesh, slots, allowed)
        hip = np.array([0.0, 0.0, 98.0])

        outfit_tips = inject.hips_tips(pos, allowed, hip)
        body_tips = inject.hips_tips(pos, anchors, hip)
        self.assertLess(outfit_tips["L"][0], body_tips["L"][0])
        self.assertLess(outfit_tips["L"][2], body_tips["L"][2])
        self.assertEqual(body_tips["L"][2], 86.0)
        self.assertGreater(abs(body_tips["L"][1]), abs(outfit_tips["L"][1]))

    def test_hair_material_is_excluded_case_insensitively(self):
        mesh = {
            "pos": np.zeros((4, 3)),
            "sections": [
                {"material": 0, "baseVertex": 0, "vertices": 2},
                {"material": 1, "baseVertex": 2, "vertices": 2},
            ],
        }
        keep = inject.body_mask(mesh, ["custom_hair", "skin"])
        np.testing.assert_array_equal(keep, [False, False, True, True])

    def test_sub_two_percent_falloff_is_retained(self):
        body = np.array([[-10.0 - i * 0.01, side * (8.5 + i * 0.03), 86.0]
                         for side in (-1, 1) for i in range(25)])
        pos = np.concatenate((body, [[-9.5, -14.5, 101.0]]))
        names = ["C_Spine_d", "C_Hip_a", "Skin"]
        mesh = {
            "pos": pos,
            "nBones": 2,
            "boneInfo": b"".join(struct.pack("<IIi", i, 0, -1) for i in range(2)),
            "bonePose": b"".join(struct.pack("<10f", 0, 0, 0, 1, *p, 1, 1, 1)
                                 for p in ([0, 0, 130], [0, 0, 100])),
            "boneMap": b"".join(struct.pack("<IIi", i, 0, i) for i in range(2)),
            "materials": [struct.pack("<iII", 0, 2, 0) + bytes(28)],
            "sections": [{"material": 0, "baseVertex": 0, "vertices": len(pos),
                          "boneMap": [1], "maxInf": 1}],
            "required": [0, 1],
            "active": [0, 1],
            "swMaxInf": 4,
            "sw16": 0,
            "swVariable": 0,
            "swData": np.tile(np.array([0, 0, 0, 0, 255, 0, 0, 0], dtype=np.uint8),
                              (len(pos), 1)).tobytes(),
        }

        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("hips",))
        bones = inject.bone_list(mesh, names)
        bone_index = next(i for i, b in enumerate(bones) if b["name"] == "L_Butt_a_Phy")
        global_bones, weights = inject.skin(mesh)
        tail_weight = weights[-1, global_bones[-1] == bone_index].sum()
        self.assertGreater(tail_weight, 0.0)

    def test_region_profiles_match_requested_balance(self):
        profiles = {r["key"]: r["fall"] for r in inject.REGIONS}
        self.assertLessEqual(profiles["chest"][0], 0.40)
        self.assertLessEqual(profiles["hips"][0], 0.45)
        self.assertGreater(profiles["hips"][2] - profiles["hips"][1], 15.0)
        self.assertLess(profiles["belly"][0], profiles["chest"][0])
        self.assertGreater(profiles["thighs"][0], 0.55)
        self.assertGreater(profiles["hips"][0], profiles["chest"][0])
        self.assertLessEqual(inject.W_TOTAL, 0.80)


if __name__ == "__main__":
    unittest.main()
