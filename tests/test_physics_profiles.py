import pathlib
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import inject


def _unavailable_patcher_call(*_args, **_kwargs):
    raise AssertionError("This test must not call the game-dependent Mesh Patcher library")


def _load_physics_module():
    converter = types.ModuleType("convert")
    for name in ("iostore", "rename", "cityhash", "modmesh", "build", "pakfile"):
        setattr(converter, name, types.ModuleType(name))
    converter.iostore.Toc = _unavailable_patcher_call
    converter.rename.read_packages = _unavailable_patcher_call
    converter.template_looks = _unavailable_patcher_call
    converter.export_payload = _unavailable_patcher_call
    converter.splice_export = _unavailable_patcher_call
    meshformat = types.ModuleType("meshformat")
    meshformat.OLD = "old"
    with mock.patch.dict(sys.modules, {
        "convert": converter,
        "meshformat": meshformat,
        "zen": types.ModuleType("zen"),
    }):
        import physics as physics_module
        import retrofit as retrofit_module
    sys.modules["physics"] = physics_module
    sys.modules["retrofit"] = retrofit_module
    return physics_module


physics = _load_physics_module()
import retrofit
import wardrobe


class PhysicsProfileTests(unittest.TestCase):
    @staticmethod
    def _tifa_bnm_fixture():
        raw = bytearray(2200)
        locations = (
            (32, 600, physics._TIFA_BREAST_BODIES[0]),
            (1000, 1600, physics._TIFA_BREAST_BODIES[1]),
        )
        for first, duplicate, marker in locations:
            raw[first:first + len(marker)] = marker
            raw[duplicate:duplicate + len(marker)] = marker
            struct.pack_into("<f", raw, first + physics._TIFA_BOUNCINESS_OFFSET, 0.65)
            struct.pack_into("<f", raw, duplicate + physics._TIFA_BOUNCINESS_OFFSET, 0.95)
        return bytes(raw)

    def test_tifa_bounciness_profiles_only_edit_the_active_breast_fields(self):
        source = self._tifa_bnm_fixture()
        edited = physics._edit_tifa_breast_bounciness(source, 0.75)

        self.assertEqual(physics._tifa_breast_bounciness(edited), (0.75, 0.75))
        for duplicate in (600, 1600):
            self.assertAlmostEqual(
                struct.unpack_from("<f", edited, duplicate + physics._TIFA_BOUNCINESS_OFFSET)[0],
                0.95,
            )
        with self.assertRaisesRegex(RuntimeError, "measured 0.65"):
            physics._edit_tifa_breast_bounciness(edited, 0.85)

    def test_disabled_improved_tifa_model_exposes_three_intensity_variants(self):
        with tempfile.TemporaryDirectory() as game:
            root = pathlib.Path(game) / "End" / "WardrobeVII_Disabled" / "~mods" / "ImprovedTifa"
            root.mkdir(parents=True)
            utoc = root / "Improved.utoc"
            utoc.write_bytes(b"test toc")
            utoc.with_suffix(".ucas").write_bytes(b"test data")
            packages = {
                i: {"name": target, "chunk": i}
                for i, target in enumerate(physics.TIFA_PROFILE_TARGETS, 1)
            }
            raw = self._tifa_bnm_fixture()
            package_data = {i: raw for i in packages}

            class Toc:
                def __init__(self, path):
                    self.path = path
                    self.raw = package_data
                def read(self, chunk): return self.raw[chunk]
                def close(self): pass

            with mock.patch.object(physics.iostore, "Toc", side_effect=Toc), \
                 mock.patch.object(physics.rename, "read_packages", return_value=packages):
                models = physics.model_candidates(game)

        self.assertEqual(len(models), 4)
        variants = [model for model in models if model.get("profile")]
        self.assertEqual([model["profile"]["bounciness"] for model in variants], [0.65, 0.75, 0.85])
        self.assertEqual([model["profile"]["id"] for model in variants], ["realistic", "medium", "high"])
        self.assertTrue(all(model["characters"] == ["Tifa"] and not model["enabled"] for model in variants))

    def test_physics_model_targets_are_matched_case_insensitively(self):
        names = [
            "/game/character/player/pc0002_00_tifa_standard/model/pc0002_00_bnm",
            "/Game/Character/Player/PC0099_00_Unknown/Model/PC0099_00_BNM",
        ]
        self.assertEqual(
            physics.supported_model_targets(names),
            ("/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM",),
        )

    def test_model_compatibility_requires_every_costume_rig_to_match(self):
        model = dict(
            characters=["Tifa"],
            targets=["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"],
        )
        self.assertTrue(physics.model_compatible_with_costume(model, {"characters": ["Tifa"]}))
        self.assertFalse(physics.model_compatible_with_costume(
            model, {"character": "Tifa", "characters": ["Tifa", "Cloud"]}))
        self.assertFalse(physics.model_compatible_with_costume(model, {"characters": []}))
        self.assertFalse(physics.model_compatible_with_costume(model, {"character": "Cloud"}))

    def test_model_retarget_inventory_finds_unlisted_costume_targets(self):
        reference = "/Game/Character/Player/PC0002_11_Tifa_NewOutfit/Model/PC0002_11_BNM"
        self.assertEqual(physics._model_bnm_refs(reference.encode()), {reference: "PC0002_11_BNM"})

    def test_costume_scan_records_every_detected_character_rig(self):
        raw = (
            b"/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM "
            b"/Game/Character/Player/PC0000_00_Cloud_Standard/Model/PC0000_00_BNM"
        )
        with mock.patch.object(retrofit, "_head", return_value=raw), \
             mock.patch.object(physics, "bnm_refs", return_value={}):
            status, _primary, _detail, characters = retrofit.mesh_status(object(), 1, {"chunk": 1})
        self.assertEqual(status, retrofit.UNSUPPORTED)
        self.assertEqual(characters, ["Cloud", "Tifa"])

    def test_alternate_outfit_uses_same_character_target_but_never_another_rig(self):
        model = {
            "id": "TifaModel_a1",
            "targets": [
                "/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM",
                "/Game/Character/Player/PC0002_08_Tifa_CostaClothing/Model/PC0002_08_BNM",
            ],
        }
        asset_paths = physics._model_asset_paths(model)
        exact = "/Game/Character/Player/PC0002_08_Tifa_CostaClothing/Model/PC0002_08_BNM"
        alternate = "/Game/Character/Player/PC0002_09_Tifa_AnotherOutfit/Model/PC0002_09_BNM"
        cloud = "/Game/Character/Player/PC0001_09_Cloud_AnotherOutfit/Model/PC0001_09_BNM"

        self.assertEqual(
            physics._model_asset_path_for_reference(model, exact, asset_paths),
            "/Game/WardrobeVII/PhysicsModels/TifaModel_a1/PC0002_08_BNM",
        )
        self.assertEqual(
            physics._model_asset_path_for_reference(model, alternate, asset_paths),
            "/Game/WardrobeVII/PhysicsModels/TifaModel_a1/PC0002_00_BNM",
        )
        self.assertIsNone(physics._model_asset_path_for_reference(model, cloud, asset_paths))

    def test_retarget_refuses_a_mixed_character_costume_even_if_other_refs_match(self):
        model = dict(
            id="TifaModel_a1",
            name="TifaModel",
            targets=["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"],
        )

        class Toc:
            def __init__(self, _path): pass
            def read(self, _chunk): return b"fixture"
            def close(self): pass

        refs = {
            "/Game/Character/Player/PC0001_00_Cloud_Standard/Model/PC0001_00_BNM": "PC0001_00_BNM",
        }
        with tempfile.TemporaryDirectory() as output, \
             mock.patch.object(physics.iostore, "Toc", Toc), \
             mock.patch.object(physics.rename, "read_packages",
                               return_value={1: {"name": "/Game/Costume/Mesh", "chunk": 1}}), \
             mock.patch.object(physics, "_model_bnm_refs", return_value=refs):
            with self.assertRaisesRegex(RuntimeError, "PC0001"):
                physics.retarget_container("costume.utoc", model, output)

    def test_model_inventory_reports_supported_targets_and_disabled_state(self):
        with tempfile.TemporaryDirectory() as game:
            active_root = pathlib.Path(game) / "End" / "Content" / "Paks" / "~mods" / "TifaModel"
            disabled_root = pathlib.Path(game) / "End" / "WardrobeVII_Disabled" / "~mods" / "OtherModel"
            active_root.mkdir(parents=True)
            disabled_root.mkdir(parents=True)
            active = active_root / "Tifa.utoc"
            disabled = disabled_root / "Other.utoc"
            active.touch()
            disabled.touch()
            active.with_suffix(".ucas").write_bytes(b"active model")
            disabled.with_suffix(".ucas").write_bytes(b"disabled model")
            active_packages = {1: {"name": "/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"},
                                2: {"name": "/Game/Character/Player/PC0002_08_Tifa_CostaClothing/Model/PC0002_08_BNM"}}
            other_packages = {1: {"name": "/Game/Character/Player/PC0002_09_Tifa_CostaClothing2/Model/PC0002_09_BNM"}}

            class Toc:
                def __init__(self, path): self.path = path
                def close(self): pass

            with mock.patch.object(physics.iostore, "Toc", side_effect=Toc), \
                 mock.patch.object(physics.rename, "read_packages",
                                   side_effect=lambda toc: active_packages if toc.path == str(active) else other_packages):
                models = physics.model_candidates(game)

        self.assertEqual(len(models), 2)
        self.assertEqual(models[0]["name"], "TifaModel")
        self.assertTrue(models[0]["enabled"])
        self.assertEqual(models[0]["characters"], ["Tifa"])
        self.assertEqual(len(models[0]["targets"]), 2)
        self.assertEqual(models[1]["name"], "OtherModel")
        self.assertFalse(models[1]["enabled"])

    def test_physics_model_assignment_replacement_and_reset_preserve_original_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            game, out, backups = root / "game", root / "out", root / "backups"
            costume = game / "End" / "Content" / "Paks" / "~mods" / "TifaCostume"
            costume.mkdir(parents=True)
            utoc = costume / "costume.utoc"
            ucas = costume / "costume.ucas"
            utoc.write_bytes(b"original toc")
            ucas.write_bytes(b"original data")
            c = dict(name="TifaCostume", label="Tifa costume", path=str(costume), utoc=str(utoc),
                     enabled=True, format="1.005", character="Tifa")
            models = [
                dict(name="ModelA", id="ModelA_a1", enabled=False, targets=["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"]),
                dict(name="ModelB", id="ModelB_b2", enabled=False, targets=["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"]),
            ]

            def stage_container(source, model, directory):
                result = pathlib.Path(directory) / pathlib.Path(source).name
                result.write_bytes((model["id"] + " toc").encode())
                result.with_suffix(".ucas").write_bytes((model["id"] + " data").encode())
                return str(result), model["targets"]

            def install_model(model, game_path, out_root, log):
                target = pathlib.Path(game_path) / "End" / "Content" / "Paks" / "~mods" / "ZZ-WardrobeVII Physics Models" / model["id"]
                target.mkdir(parents=True, exist_ok=True)
                (target / "installed").write_text("ok")
                return str(target)

            with mock.patch.multiple(wardrobe, GAME=str(game), OUT=str(out), BACKUPS=str(backups),
                                     MANIFEST=str(root / "installed.json")), \
                 mock.patch.object(physics, "model_candidates", return_value=models), \
                 mock.patch.object(physics, "retarget_container", side_effect=stage_container), \
                 mock.patch.object(physics, "ensure_model_container", side_effect=install_model):
                wardrobe.apply_physics_model("ModelA", c, log=lambda _: None, cands=[c], models=models)
                record = wardrobe.manifest()["TifaCostume (physics model)"]
                original_backup = pathlib.Path(record["backup"])
                self.assertEqual((original_backup / "costume.utoc").read_bytes(), b"original toc")
                self.assertEqual(utoc.read_bytes(), b"ModelA_a1 toc")

                wardrobe.apply_physics_model("ModelB", c, log=lambda _: None, cands=[c], models=models)
                record = wardrobe.manifest()["TifaCostume (physics model)"]
                self.assertEqual(record["backup"], str(original_backup))
                self.assertEqual(utoc.read_bytes(), b"ModelB_b2 toc")
                self.assertFalse((game / "End" / "Content" / "Paks" / "~mods" /
                                  "ZZ-WardrobeVII Physics Models" / "ModelA_a1").exists())

                wardrobe.apply_physics_model("default", c, log=lambda _: None, cands=[c], models=models)
                self.assertEqual(utoc.read_bytes(), b"original toc")
                self.assertEqual(ucas.read_bytes(), b"original data")
                self.assertEqual(wardrobe.manifest(), {})
                self.assertFalse((game / "End" / "Content" / "Paks" / "~mods" /
                                  "ZZ-WardrobeVII Physics Models" / "ModelB_b2").exists())

    def test_enabled_physics_model_is_refused_before_costume_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            game = root / "game"
            costume = game / "End" / "Content" / "Paks" / "~mods" / "TifaCostume"
            costume.mkdir(parents=True)
            utoc = costume / "costume.utoc"
            ucas = costume / "costume.ucas"
            utoc.write_bytes(b"original toc")
            ucas.write_bytes(b"original data")
            c = dict(name="TifaCostume", label="Tifa costume", path=str(costume), utoc=str(utoc),
                     enabled=True, format="1.005", character="Tifa")
            model = dict(name="ModelA", id="ModelA_a1", enabled=True,
                         targets=["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"])

            with mock.patch.multiple(wardrobe, GAME=str(game), OUT=str(root / "out"), BACKUPS=str(root / "backups"),
                                     MANIFEST=str(root / "installed.json")), \
                 mock.patch.object(physics, "model_candidates", return_value=[model]), \
                 mock.patch.object(physics, "retarget_container") as retarget:
                with self.assertRaisesRegex(wardrobe.WardrobeError, "globally enabled"):
                    wardrobe.apply_physics_model("ModelA", c, log=lambda _: None, cands=[c], models=[model])
                retarget.assert_not_called()
                self.assertEqual(utoc.read_bytes(), b"original toc")
                self.assertEqual(wardrobe.manifest(), {})

    def test_physics_model_assignment_refuses_unverified_character_rigs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            game = root / "game"
            costume = game / "End" / "Content" / "Paks" / "~mods" / "CloudCostume"
            costume.mkdir(parents=True)
            utoc = costume / "costume.utoc"
            ucas = costume / "costume.ucas"
            utoc.write_bytes(b"original toc")
            ucas.write_bytes(b"original data")
            c = dict(name="CloudCostume", label="Cloud costume", path=str(costume), utoc=str(utoc),
                     enabled=True, format="1.005", character="Cloud", characters=["Cloud"])
            model = dict(name="TifaModel", id="TifaModel_a1", enabled=False, characters=["Tifa"],
                         targets=["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"])

            with mock.patch.multiple(wardrobe, GAME=str(game), OUT=str(root / "out"), BACKUPS=str(root / "backups"),
                                     MANIFEST=str(root / "installed.json")), \
                 mock.patch.object(physics, "retarget_container") as retarget:
                with self.assertRaisesRegex(wardrobe.WardrobeError, "not verified"):
                    wardrobe.apply_physics_model("TifaModel", c, log=lambda _: None, cands=[c], models=[model])
                retarget.assert_not_called()
                self.assertEqual(utoc.read_bytes(), b"original toc")
                self.assertEqual(wardrobe.manifest(), {})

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

    def test_buttock_and_thigh_envelopes_overlap_smoothly(self):
        z = np.array([76.0, 84.0, 92.0, 98.0, 104.0, 116.0])
        butt, thigh = inject._hip_thigh_vertical_gates(z, 100.0)

        self.assertEqual(butt[0], 0.0)
        self.assertAlmostEqual(butt[1], 0.5)
        self.assertEqual(butt[2], 1.0)
        self.assertTrue(np.all(np.diff(butt[:4]) >= 0.0))
        self.assertTrue(np.all(np.diff(thigh) <= 0.0))
        self.assertTrue(np.all((butt[1:5] > 0.0) & (thigh[1:5] > 0.0)))
        self.assertEqual(butt[-1], 0.0)
        self.assertEqual(thigh[-1], 0.0)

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

    def test_existing_chain_overwrite_replaces_weights_idempotently(self):
        body = np.array([[-10.0 - i * 0.01, side * (8.5 + i * 0.05), 86.0]
                         for side in (-1, 1) for i in range(25)])
        names = ["C_Spine_d", "C_Hip_a", "Skin"]
        mesh = {
            "pos": body,
            "nBones": 2,
            "boneInfo": b"".join(struct.pack("<IIi", i, 0, -1) for i in range(2)),
            "bonePose": b"".join(struct.pack("<10f", 0, 0, 0, 1, *p, 1, 1, 1)
                                 for p in ([0, 0, 130], [0, 0, 100])),
            "boneMap": b"".join(struct.pack("<IIi", i, 0, i) for i in range(2)),
            "materials": [struct.pack("<iII", 0, 2, 0) + bytes(28)],
            "sections": [{"material": 0, "baseVertex": 0, "vertices": len(body),
                          "boneMap": [1], "maxInf": 1}],
            "required": [0, 1],
            "active": [0, 1],
            "swMaxInf": 4,
            "sw16": 0,
            "swVariable": 0,
            "swData": np.tile(np.array([0, 0, 0, 0, 255, 0, 0, 0], dtype=np.uint8),
                              (len(body), 1)).tobytes(),
        }

        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("hips",))
        bones = inject.bone_list(mesh, names)
        a_index = next(i for i, b in enumerate(bones) if b["name"] == "L_Butt_a_Phy")
        global_bones, weights = inject.skin(mesh)
        target_weights = (weights * (global_bones == a_index)).sum(1)
        vertex = int(np.argmax(target_weights))
        self.assertGreater(target_weights[vertex], 0.0)

        first_pose = mesh["bonePose"]
        spo_index = next(i for i, b in enumerate(bones) if b["name"] == "L_Butt_Spo")
        altered = list(struct.unpack_from("<10f", first_pose, spo_index * 40))
        altered[4] += 12.0
        changed_pose = bytearray(first_pose)
        struct.pack_into("<10f", changed_pose, spo_index * 40, *altered)
        mesh["bonePose"] = bytes(changed_pose)
        altered_pose = mesh["bonePose"]
        section = mesh["sections"][0]
        local_index = section["boneMap"].index(a_index)
        k = inject.influences(mesh)
        sw = np.frombuffer(mesh["swData"], np.uint8).reshape(-1, 2 * k).copy()
        sw[vertex] = 0
        sw[vertex, 0] = local_index
        sw[vertex, k] = 255
        mesh["swData"] = sw.tobytes()

        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("hips",), overwrite_regions=("hips",))
        after_first_replace = mesh["swData"]
        pose_after_replace = mesh["bonePose"]
        self.assertEqual(mesh["nBones"], len(bones))
        self.assertNotEqual(pose_after_replace, altered_pose)
        self.assertEqual(pose_after_replace, first_pose)
        global_bones, weights = inject.skin(mesh)
        replaced_weight = weights[vertex, global_bones[vertex] == a_index].sum()
        self.assertLessEqual(replaced_weight, inject.REGIONS[1]["fall"][0] + 1 / 255)
        self.assertGreater(replaced_weight, 0.0)

        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("hips",), overwrite_regions=("hips",))
        self.assertEqual(mesh["bonePose"], pose_after_replace)
        self.assertEqual(mesh["swData"], after_first_replace)

    def test_overwrite_scopes_and_bnm_provenance(self):
        self.assertEqual(inject.bnm_injected_regions(b"Bdy_Inj_L_Butt_a_Phy_0_1"), {"hips"})
        self.assertEqual(inject.bnm_injected_regions(b"L_Butt_a_Phy"), set())
        self.assertEqual(inject.overwrite_region_keys("all"), set(inject.REGION_KEYS))
        self.assertEqual(inject.overwrite_region_keys("body"), {"hips", "thighs", "belly"})
        self.assertEqual(inject.overwrite_region_keys("wardrobe", ("chest", "hips"), ("hips",)), {"hips"})
        self.assertEqual(inject.overwrite_region_keys("missing"), set())

    def test_body_overwrite_preserves_chest_bone_and_weight(self):
        body = np.array([[-10.0 - i * 0.01, side * (8.5 + i * 0.05), 86.0]
                         for side in (-1, 1) for i in range(25)])
        names = ["C_Spine_d", "C_Hip_a", "Skin"]
        mesh = {
            "pos": body,
            "nBones": 2,
            "boneInfo": b"".join(struct.pack("<IIi", i, 0, -1) for i in range(2)),
            "bonePose": b"".join(struct.pack("<10f", 0, 0, 0, 1, *p, 1, 1, 1)
                                 for p in ([0, 0, 130], [0, 0, 100])),
            "boneMap": b"".join(struct.pack("<IIi", i, 0, i) for i in range(2)),
            "materials": [struct.pack("<iII", 0, 2, 0) + bytes(28)],
            "sections": [{"material": 0, "baseVertex": 0, "vertices": len(body),
                          "boneMap": [1], "maxInf": 1}],
            "required": [0, 1],
            "active": [0, 1],
            "swMaxInf": 4,
            "sw16": 0,
            "swVariable": 0,
            "swData": np.tile(np.array([0, 0, 0, 0, 255, 0, 0, 0], dtype=np.uint8),
                              (len(body), 1)).tobytes(),
        }
        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("hips",))
        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("chest",))
        bones = inject.bone_list(mesh, names)
        chest = next(i for i, b in enumerate(bones) if b["name"] == "L_Breast_a_Phy")
        chest_spo = next(i for i, b in enumerate(bones) if b["name"] == "L_Breast_Spo")
        section = mesh["sections"][0]
        section["boneMap"].append(chest)
        local = section["boneMap"].index(chest)
        k = inject.influences(mesh)
        sw = np.frombuffer(mesh["swData"], np.uint8).reshape(-1, 2 * k).copy()
        sw[0] = 0
        sw[0, 0] = local
        sw[0, k] = 255
        mesh["swData"] = sw.tobytes()
        chest_pose = mesh["bonePose"][chest_spo * 40:(chest_spo + 1) * 40]

        inject.inject_mesh(mesh, names, log=lambda _: None, regions=("hips",),
                           overwrite_regions=("hips",), preserve_regions=("chest",))

        sw_after = np.frombuffer(mesh["swData"], np.uint8).reshape(-1, 2 * k)
        slot = next(i for i in range(k) if sw_after[0, i] == local)
        self.assertEqual(int(sw_after[0, k + slot]), 255)
        self.assertEqual(mesh["bonePose"][chest_spo * 40:(chest_spo + 1) * 40], chest_pose)

    def test_region_profiles_match_requested_balance(self):
        profiles = {r["key"]: r["fall"] for r in inject.REGIONS}
        self.assertLessEqual(profiles["chest"][0], 0.40)
        self.assertLessEqual(profiles["hips"][0], 0.45)
        self.assertGreater(profiles["hips"][2] - profiles["hips"][1], 15.0)
        self.assertLess(profiles["belly"][0], profiles["chest"][0])
        self.assertGreater(profiles["thighs"][0], 0.50)
        self.assertGreater(profiles["thighs"][2], 18.0)
        self.assertGreater(profiles["hips"][0], profiles["chest"][0])
        self.assertLessEqual(inject.W_TOTAL, 0.80)


if __name__ == "__main__":
    unittest.main()
