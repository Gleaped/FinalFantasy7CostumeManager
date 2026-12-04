import os, struct, sys, unittest
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "py"))
import bustphysics as bp  # noqa: E402
import remakebnm  # noqa: E402


class Lod: pass


def fake_mesh(names):
    """A parsed-mesh dict with only the parts add_bones touches: header, materials, skeleton, tail."""
    n = len(names)
    head = b"H" * 10
    mats = struct.pack("<I", 1) + b"M" * 36
    info = struct.pack("<I", n) + b"".join(struct.pack("<IIi", i, 0, i - 1) for i in range(n))
    pose = struct.pack("<I", n) + b"".join(struct.pack("<10f", 0, 0, 0, 1, 0, 1.0, 0, 1, 1, 1) for _ in range(n))
    nmap = struct.pack("<I", n) + b"".join(struct.pack("<IIi", i, 0, i) for i in range(n))
    tail = struct.pack("<I", 1) + b"LODS" + b"TAIL"
    d = head + mats + info + pose + nmap + tail
    L = Lod(); L.start = len(d) - 8
    return {"d": d, "mat_at": len(head), "nmat": 1, "lods": [L], "lod_count_at": len(d) - 12, "tail_at": len(d) - 4}


class BustPhysicsTests(unittest.TestCase):
    def test_add_bones_appends_six_bones_parents_first(self):
        names = ["Root", "C_Spine_d", "Head"]
        m = fake_mesh(names); rparents = [-1, 0, 1]
        idx = bp.add_bones(m, {n: 100 + k for k, n in enumerate(bp.bone_names())}, names, rparents)
        self.assertEqual(len(names), 9)
        self.assertEqual(rparents[idx["L_Breast_Spo"]], 1)
        self.assertEqual(rparents[idx["L_Breast_a_Phy"]], idx["L_Breast_Spo"])
        self.assertEqual(rparents[idx["R_Breast_b_Phy"]], idx["R_Breast_a_Phy"])
        d = m["d"]; o = m["mat_at"] + 4 + 36
        self.assertEqual(struct.unpack_from("<I", d, o)[0], 9)
        pose_at = o + 4 + 12 * 9
        self.assertEqual(struct.unpack_from("<I", d, pose_at)[0], 9)
        b = struct.unpack_from("<10f", d, pose_at + 4 + 40 * idx["L_Breast_b_Phy"])
        self.assertAlmostEqual(b[4], bp.TIP)
        self.assertEqual(d[m["lod_count_at"]:m["lod_count_at"] + 4], struct.pack("<I", 1))
        self.assertEqual(d[m["tail_at"]:], b"TAIL")
        with self.assertRaises(ValueError):
            bp.add_bones(m, {}, names, rparents)

    def test_weights_come_from_chest_bones_and_fall_off(self):
        pos = np.array([[0, 0, 0], [3, 0, 0], [20, 0, 0], [0.5, 0, 0]], float)
        B = np.array([[1, 0], [1, 0], [1, 0], [5, 0]]); W = np.array([[1.0, 0], [1.0, 0], [1.0, 0], [1.0, 0]])
        n = bp.add_weights(B, W, pos, {"L": np.zeros(3)}, {"L": 9}, chest={1})
        self.assertEqual(n, 2)                                   # far vertex and non-chest vertex untouched
        self.assertAlmostEqual(W[0, list(B[0]).index(9)], 0.70)
        self.assertAlmostEqual(W[1, list(B[1]).index(9)], 0.65)
        np.testing.assert_allclose(W.sum(1), 1.0)
        self.assertNotIn(9, B[2]); self.assertNotIn(9, B[3])

    def test_centre_sits_just_inside_the_front_surface(self):
        rng = np.random.default_rng(1)
        torso = rng.uniform([-10, -10, 0], [6, 10, 20], (4000, 3))        # front surface at x = 6
        c = bp.surface_center(torso, a=[-5, 0, 10], b=[17, 0, 10])
        self.assertAlmostEqual(c[0], 3.0, delta=0.5)
        self.assertAlmostEqual(c[1], 0.0); self.assertAlmostEqual(c[2], 10.0)

    def test_existing_bones_are_detected(self):
        self.assertTrue(bp.has_bones(["C_Spine_d"] + bp.bone_names()))
        self.assertFalse(bp.has_bones(["C_Spine_d"]))
        with self.assertRaises(ValueError):
            bp.has_bones(["L_Breast_Spo"])

    def test_solver_round_trips_through_the_bnm_writer(self):
        bnm = {"SceneManager": {"TotalGroup": 25, "TotalConesInBatch[0]": 88}, "Solvers": [{"GroupId": 0, "GroupName": "Hair"}],
               "Bodies": [{"Index": 0, "JointName": "X"}], "Links": [], "TotalKinematics": 113, "TotalCones": 157,
               "TotalLinks": 244, "TotalChainRootParticles": 58}
        bp.add_solver(bnm)
        self.assertEqual(bnm["SceneManager"]["TotalGroup"], 26)
        self.assertEqual(bnm["SceneManager"]["TotalConesInBatch[0]"], 90)
        self.assertEqual((bnm["TotalKinematics"], bnm["TotalCones"], bnm["TotalLinks"]), (115, 159, 246))
        self.assertEqual([b["JointName"] for b in bnm["Bodies"][1:]],
                         ["L_Breast_a_Phy", "L_Breast_b_Phy", "R_Breast_a_Phy", "R_Breast_b_Phy"])
        self.assertEqual(bnm["Bodies"][2]["ParentId"], 1)
        self.assertEqual(bnm["Links"][1]["ParentId"], 3)
        raw = remakebnm.write_struct("Asset", bnm)
        back, end = remakebnm.read_struct(raw, 0, "Asset")
        self.assertEqual(end, len(raw))
        self.assertEqual(back["Solvers"][1]["GroupName"], "Bust")
        self.assertAlmostEqual(back["Bodies"][2]["Damping"], 0.22, places=5)
        self.assertEqual(back["Links"][0]["ChildBodyName"], "L_Breast_b_Phy")
        with self.assertRaises(ValueError):
            bp.add_solver(bnm)


class RemakeLayerTests(unittest.TestCase):
    def setUp(self):
        self.rnames = ["Root", "C_Spine_d"] + bp.bone_names()
        self.bust = {n: self.rnames.index(n) for n in bp.bone_names()}
        rw = np.zeros((len(self.rnames), 3))
        rw[1] = (0, 0, 130)
        for sd, y in (("L", -9.0), ("R", 9.0)):
            rw[self.bust[f"{sd}_Breast_Spo"]] = (0, y, 128)
            rw[self.bust[f"{sd}_Breast_a_Phy"]] = (0, y, 128)
            rw[self.bust[f"{sd}_Breast_b_Phy"]] = (22, y, 125)
        self.rworld = rw
        # a front-of-chest patch around each breast, plus a far-away vertex (a hand)
        pts = [(x, y + dy, z) for sd, y in (("L", -9.0), ("R", 9.0))
               for x in (8.0, 10.0, 12.0) for dy in (-3, 0, 3) for z in (124.0, 127.0)]
        self.pos = np.array(pts + [(0.0, 40.0, 100.0)])

    def test_rebirth_tip_weights_go_back_to_the_chest_and_the_remake_layer_is_added(self):
        nv = len(self.pos)
        B = np.zeros((nv, 4), np.int64); W = np.zeros((nv, 4))
        spine = self.rnames.index("C_Spine_d")
        for v in range(nv - 1):              # Rebirth style: most of the breast on the simulated tip
            side = "L" if self.pos[v, 1] < 0 else "R"
            B[v, :2] = (self.bust[f"{side}_Breast_b_Phy"], spine); W[v, :2] = (0.8, 0.2)
        B[-1, 0] = 0; W[-1, 0] = 1.0
        moved, layered = bp.remake_layer(B, W, self.pos, self.bust, self.rnames, self.rworld,
                                         {spine})
        self.assertEqual(moved, nv - 1)
        self.assertGreater(layered, 0)
        tips = [self.bust["L_Breast_b_Phy"], self.bust["R_Breast_b_Phy"], self.bust["L_Breast_Spo"], self.bust["R_Breast_Spo"]]
        self.assertFalse(np.isin(B, tips).any(), "no weight stays on the tip or pivot-parent bones")
        on_a = (W * np.isin(B, [self.bust["L_Breast_a_Phy"], self.bust["R_Breast_a_Phy"]])).sum(1)
        self.assertLessEqual(on_a.max(), bp.FALLOFF_W.max() + 1e-9)
        np.testing.assert_allclose(W.sum(1), 1.0)
        self.assertEqual(on_a[-1], 0.0)
        self.assertEqual(B[-1, 0], 0)


if __name__ == "__main__":
    unittest.main()
