"""Lustful bodies: their own rig, their own physics model and their own default."""
import json
import os
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

import test_physics_profiles as base   # loads physics without the game's Mesh Patcher

inject, physics, wardrobe = base.inject, base.physics, base.wardrobe
import costume_menu


def hips_mesh():
    body = np.array([[-10.0 - i * 0.01, side * (8.5 + i * 0.03), 86.0]
                     for side in (-1, 1) for i in range(25)])
    pos = np.concatenate((body, [[-9.5, -14.5, 101.0]]))
    names = ["C_Spine_d", "C_Hip_a", "Skin"]
    mesh = {
        "pos": pos, "nBones": 2,
        "boneInfo": b"".join(struct.pack("<IIi", i, 0, -1) for i in range(2)),
        "bonePose": b"".join(struct.pack("<10f", 0, 0, 0, 1, *p, 1, 1, 1) for p in ([0, 0, 130], [0, 0, 100])),
        "boneMap": b"".join(struct.pack("<IIi", i, 0, i) for i in range(2)),
        "materials": [struct.pack("<iII", 0, 2, 0) + bytes(28)],
        "sections": [{"material": 0, "baseVertex": 0, "vertices": len(pos), "boneMap": [1], "maxInf": 1}],
        "required": [0, 1], "active": [0, 1], "swMaxInf": 4, "sw16": 0, "swVariable": 0,
        "swData": np.tile(np.array([0, 0, 0, 0, 255, 0, 0, 0], dtype=np.uint8), (len(pos), 1)).tobytes(),
    }
    return mesh, names


def chain_weight(rig):
    mesh, names = hips_mesh()
    inject.inject_mesh(mesh, names, log=lambda _: None, regions=("hips",), rig=rig)
    bones = inject.bone_list(mesh, names)
    ids = {i for i, b in enumerate(bones) if b["name"].endswith("_Butt_a_Phy")}
    gb, w = inject.skin(mesh)
    return (w * np.isin(gb, tuple(ids))).sum(1)


class LustfulRigTests(unittest.TestCase):
    def test_standard_rig_is_unchanged(self):
        p = inject.RIGS["standard"]
        self.assertEqual(p["chest_w"], inject.CHEST_W)
        self.assertEqual(p["chest_cap"], inject.W_TOTAL_CHEST)
        self.assertEqual(inject.body_weight_gain(1.0), (1.0, 1.0, inject.W_TOTAL))

    def test_lustful_rig_moves_more_of_the_body(self):
        std, lus = inject.RIGS["standard"], inject.RIGS["lustful"]
        self.assertGreater(lus["chest_w"], std["chest_w"]); self.assertLess(lus["chest_w"], 1.0)
        self.assertGreater(lus["chest_reach"], 1.0)
        self.assertGreater(lus["chest_cap"], std["chest_cap"]); self.assertLess(lus["chest_cap"], 1.0)
        for scale in (1.0, inject.CHEST_SCALE_MAX):
            g0, r0, c0 = inject.body_weight_gain(scale)
            g1, r1, c1 = inject.body_weight_gain(scale, "lustful")
            self.assertGreater(g1, g0); self.assertGreater(r1, r0); self.assertGreater(c1, c0)
            self.assertLess(c1, 1.0)
        # the belly is the softest region on a Lustful body
        self.assertGreater(lus["belly_w"], dict((r["key"], r["fall"][0]) for r in inject.REGIONS)["belly"])

    def test_lustful_weights_are_fuller_on_a_mesh(self):
        std, lus = chain_weight("standard"), chain_weight("lustful")
        self.assertGreater(lus.max(), std.max())
        self.assertGreater(lus.sum(), std.sum())
        self.assertGreaterEqual((lus > 0).sum(), (std > 0).sum())
        self.assertLessEqual(lus.max(), 1.0)

    def test_lustful_lower_body_leaves_an_existing_chest_weight_alone(self):
        mesh, names = hips_mesh()
        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("chest",))
        bones = inject.bone_list(mesh, names)
        chest = next(i for i, b in enumerate(bones) if b["name"] == "L_Breast_a_Phy")
        section = mesh["sections"][0]
        if chest not in section["boneMap"]: section["boneMap"].append(chest)
        local = section["boneMap"].index(chest)
        k = inject.influences(mesh)
        sw = np.frombuffer(mesh["swData"], np.uint8).reshape(-1, 2 * k).copy()
        sw[0] = 0; sw[0, 0] = local; sw[0, k] = 255          # vertex 0 is all chest
        mesh["swData"] = sw.tobytes()
        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("hips", "belly"), rig="lustful")
        after = np.frombuffer(mesh["swData"], np.uint8).reshape(-1, 2 * k)
        slot = next(i for i in range(k) if after[0, i] == local)
        self.assertEqual(int(after[0, k + slot]), 255)

    def test_overlapping_regions_keep_the_stronger_ones_weight(self):
        mesh, names = hips_mesh()
        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("hips", "belly"), rig="lustful")
        gb, w = inject.skin(mesh)
        self.assertTrue(np.all(w.sum(1) <= 1.0 + 1e-6))
        bones = inject.bone_list(mesh, names)
        for part in ("Butt", "Belly"):
            ids = tuple(i for i, b in enumerate(bones) if b["name"].endswith(f"_{part}_a_Phy"))
            if ids: self.assertLessEqual((w * np.isin(gb, ids)).sum(1).max(), 0.95 + 1 / 255)

    def test_unknown_rig_is_refused(self):
        with self.assertRaises(ValueError): inject.rig_profile("jelly")


class LustfulModelTests(unittest.TestCase):
    def meta(self):
        return physics._load_model_metadata(os.path.join(base.ROOT, "physics", "models", "lustful_quiver"))

    def test_quiver_only_changes_motion(self):
        meta = self.meta()
        self.assertEqual(meta["id"], "Builtin_LustfulQuiver")
        self.assertEqual(physics.motion_only_problems(meta["tuning"]), [])
        for group in physics.tuning_groups(meta["tuning"]):
            b = group["fields"].get("m_Bounciness")
            if b: self.assertLessEqual(b["max"], 0.6)
            park = group["fields"].get("m_ParkRate")
            if park: self.assertGreaterEqual(park["scale"], 1.0)

    def test_quiver_rings_faster_and_longer_than_heavy_bounce(self):
        """Pudding: a stiffer spring (more m_ParkRate) with less damping, so it shakes fast and keeps shaking."""
        q = self.meta()["tuning"]
        heavy = physics._load_model_metadata(os.path.join(base.ROOT, "physics", "models", "bust_strong"))["tuning"]
        self.assertGreater(q["fields"]["m_ParkRate"]["scale"], heavy["fields"].get("m_ParkRate", {"scale": 1.0})["scale"])
        self.assertLess(q["fields"]["m_Damping"]["scale"], heavy["fields"]["m_Damping"]["scale"])
        self.assertGreater(q["fields"]["mActorFictitiousForce"]["scale"], heavy["fields"]["mActorFictitiousForce"]["scale"])
        lower = q["more"]
        self.assertTrue(all(g.get("lower_body") for g in lower))
        # regions ring at different rates, so the motion ripples across the body instead of moving as one
        rates = {g["bodies"]: g["fields"]["m_ParkRate"]["scale"] for g in lower}
        rates["chest"] = q["fields"]["m_ParkRate"]["scale"]
        self.assertEqual(len(set(rates.values())), len(rates))


class LustfulAssignmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(wardrobe, "PHYSICS_ASSIGNMENTS", os.path.join(self.tmp.name, "physics_assignments.json"))
        p.start(); self.addCleanup(p.stop)
        self.c = dict(name="TifaCowGGG", label="TifaCowGGG", character="Tifa", utoc="cow.utoc", path="cow", status="retrofitted")

    def test_marking_rebuilds_with_the_lustful_model(self):
        with mock.patch.object(wardrobe, "physics_supported", return_value=True), \
             mock.patch.object(wardrobe, "_physics_model_record", return_value=dict(model_id="Builtin_BustStrong",
                                                                                     assignment_scope="costume_override")), \
             mock.patch.object(wardrobe, "_prev", return_value=dict(body_physics=True)), \
             mock.patch.object(wardrobe, "retrofit") as rf, \
             mock.patch.object(wardrobe, "apply_physics_model") as apply:
            wardrobe.set_lustful_body(self.c, True, log=lambda _: None, cands=[self.c])
        rf.assert_not_called()
        self.assertEqual(apply.call_args.args[0], "Builtin_LustfulQuiver")
        self.assertEqual(apply.call_args.kwargs["assignment_scope"], wardrobe.LUSTFUL_SCOPE)
        self.assertTrue(apply.call_args.kwargs["rebuild"])
        self.assertTrue(wardrobe.is_lustful(self.c))
        self.assertEqual(wardrobe.body_rig(self.c), "lustful")
        self.assertEqual(wardrobe.body_rig(dict(name="Other")), "standard")

    def test_a_failed_build_leaves_the_costume_unmarked(self):
        with mock.patch.object(wardrobe, "physics_supported", return_value=True), \
             mock.patch.object(wardrobe, "_physics_model_record", return_value=None), \
             mock.patch.object(wardrobe, "_prev", return_value=dict(body_physics=True)), \
             mock.patch.object(wardrobe, "apply_physics_model", side_effect=wardrobe.WardrobeError("boom")):
            with self.assertRaises(wardrobe.WardrobeError):
                wardrobe.set_lustful_body(self.c, True, log=lambda _: None, cands=[self.c])
        self.assertFalse(wardrobe.is_lustful(self.c))

    def test_unmarking_goes_back_to_the_character_default(self):
        wardrobe._save_lustful("TifaCowGGG", dict(label="TifaCowGGG"))
        with mock.patch.object(wardrobe, "_physics_model_record",
                               return_value=dict(model_id="Builtin_LustfulQuiver", assignment_scope=wardrobe.LUSTFUL_SCOPE)), \
             mock.patch.object(wardrobe, "_prev", return_value=dict(body_physics=True)), \
             mock.patch.object(wardrobe, "inherit_character_physics_model") as inherit:
            wardrobe.set_lustful_body(self.c, False, log=lambda _: None, cands=[self.c])
        inherit.assert_called_once()
        self.assertFalse(wardrobe.is_lustful(self.c))

    def test_unmarking_without_a_model_rebuilds_the_standard_rig(self):
        wardrobe._save_lustful("TifaCowGGG", dict(label="TifaCowGGG"))
        with mock.patch.object(wardrobe, "_physics_model_record", return_value=None), \
             mock.patch.object(wardrobe, "_prev", return_value=dict(body_physics=True, regions=["chest"])), \
             mock.patch.object(wardrobe, "retrofit") as rf:
            wardrobe.set_lustful_body(self.c, False, log=lambda _: None, cands=[self.c])
        self.assertTrue(rf.call_args.kwargs["redo"])
        self.assertEqual(rf.call_args.kwargs["regions"], ["chest"])

    def test_lustful_bodies_follow_their_own_default_not_the_characters(self):
        wardrobe._save_lustful("TifaCowGGG", dict(label="TifaCowGGG"))
        self.assertFalse(wardrobe._is_costume_physics_override(dict(assignment_scope=wardrobe.LUSTFUL_SCOPE)))
        with mock.patch.object(wardrobe, "apply_physics_model") as apply:
            wardrobe.inherit_character_physics_model(self.c, log=lambda _: None, cands=[self.c], models=[])
        self.assertEqual(apply.call_args.args[0], "Builtin_LustfulQuiver")
        self.assertEqual(apply.call_args.kwargs["assignment_scope"], wardrobe.LUSTFUL_SCOPE)
        data = wardrobe.physics_assignments()
        data["character_defaults"] = {"PC0002": dict(model_id="Builtin_BustMedium")}
        wardrobe._save_physics_assignments(data)
        physics_stub = types.ModuleType("physics")
        physics_stub.model_candidates = lambda *a, **k: [dict(id="Builtin_BustMedium", name="Springy Bounce")]
        with mock.patch.dict(sys.modules, {"physics": physics_stub}), \
             mock.patch.object(wardrobe, "retrofit_candidates", return_value=[self.c]), \
             mock.patch.object(wardrobe, "_character_id", return_value="PC0002"), \
             mock.patch.object(wardrobe, "apply_physics_model") as apply:
            wardrobe.apply_character_physics_defaults(log=lambda _: None)
        apply.assert_not_called()

    def test_lustful_bodies_replace_their_own_chest_chain(self):
        wardrobe._save_lustful("TifaCowGGG", dict(label="TifaCowGGG"))
        self.assertEqual(wardrobe.rig_overwrite(self.c, "wardrobe"), "all")
        self.assertEqual(wardrobe.rig_overwrite(self.c, "missing"), "all")
        self.assertEqual(wardrobe.rig_overwrite(self.c, "body"), "body")
        self.assertEqual(wardrobe.rig_overwrite(dict(name="Other"), "wardrobe"), "wardrobe")

    def test_lustful_default_can_be_changed(self):
        data = wardrobe.physics_assignments()
        data["lustful_default"] = dict(model_id="Builtin_HeavyBustHuge")
        wardrobe._save_physics_assignments(data)
        self.assertEqual(wardrobe.lustful_default_model(), "Builtin_BustStrong")


class LustfulMenuTests(unittest.TestCase):
    def flat(self, entries):
        out = {}
        for e in entries:
            if e[0] == "action": out[e[1]] = e[3]
            elif e[0] == "submenu": out.update(self.flat(e[2]))
        return out

    def c(self, **kw):
        d = dict(name="Cow", kind="dresscode", utoc="a.utoc", path="a", label="Cow", character="Tifa",
                 status="retrofitted", format="1.005", enabled=True, models=["/Game/x"])
        d.update(kw); return d

    def test_menu_offers_the_right_direction(self):
        models = [dict(id="Builtin_LustfulQuiver", label="Lustful Quiver")]
        keys = self.flat(costume_menu.menu([self.c()], ctx=dict(models=models)))
        self.assertTrue(keys["lustful:on"]); self.assertFalse(keys["lustful:off"])
        self.assertTrue(keys["lustdefault:Builtin_LustfulQuiver"])
        keys = self.flat(costume_menu.menu([self.c()], ctx=dict(models=models, lustful={"Cow"})))
        self.assertFalse(keys["lustful:on"]); self.assertTrue(keys["lustful:off"])

    def test_costumes_without_body_physics_support_cannot_be_marked(self):
        keys = self.flat(costume_menu.menu([self.c(status="unsupported")]))
        self.assertFalse(keys["lustful:on"])


if __name__ == "__main__":
    unittest.main()
