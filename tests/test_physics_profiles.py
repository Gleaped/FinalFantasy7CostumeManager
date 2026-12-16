import json
import os
import pathlib
import struct
import sys
import tempfile
import time
import types
import unittest
import zipfile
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
    meshformat.NEW = "1.005"
    meshformat.ERR = "?"
    meshformat.utoc_format = lambda _path: "1.005"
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
import manage


class PhysicsProfileTests(unittest.TestCase):
    def test_cutscene_overlay_accepts_nested_bundle_input_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            bundle = root / "bundle"
            input_path = bundle / "models" / "bust_subtle" / "model.json"
            input_path.parent.mkdir(parents=True)
            input_path.write_text("{}", encoding="utf-8")
            directory = root / "overlay"
            directory.mkdir()
            base = "physics_overlay"
            (directory / (base + ".utoc")).write_bytes(b"toc")
            (directory / (base + ".ucas")).write_bytes(b"container")
            stamp = physics._file_stamp(str(input_path))
            stamp["name"] = os.path.relpath(input_path, bundle)
            manifest = {
                "revision": physics.CUTSCENE_REVISION,
                "inputs": [{"scope": "bundle", **stamp}],
                "outputs": [{
                    "base": base,
                    "utoc_sha256": physics._sha(str(directory / (base + ".utoc"))),
                    "ucas_sha256": physics._sha(str(directory / (base + ".ucas"))),
                }],
            }
            (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

            with mock.patch.object(physics, "BUNDLE", str(bundle)):
                self.assertTrue(physics._cutscene_overlay_current(str(root / "game"), str(directory)))

    @staticmethod
    def _tagged_bnm_fixture(values):
        names = {
            0: "mBodies", 1: "ArrayProperty", 2: "StructProperty", 3: "None",
            4: "BonamikBody", 5: "m_Bounciness", 6: "FloatProperty",
        }

        def fname(index):
            return struct.pack("<II", index, 0)

        bodies = []
        for value in values:
            bodies.append(
                fname(5) + fname(6) + struct.pack("<iiBf", 4, 0, 0, value) + fname(3)
            )
        array = (
            struct.pack("<i", len(values)) + fname(3) + fname(2) + struct.pack("<ii", 0, 0)
            + fname(4) + b"\0" * 17 + b"".join(bodies)
        )
        raw = fname(0) + fname(1) + struct.pack("<ii", len(array), 0) + fname(2) + b"\0" + array + fname(3)

        class FixtureZen:
            def __init__(self, _raw):
                self.names = names
                self.exports = [{"size": len(raw)}]
            def name_at(self, index, number=0):
                name = self.names[index & 0x3fffffff]
                return name if not number else f"{name}_{number - 1}"
            def export_data_start(self):
                return 0

        return raw, FixtureZen

    def test_generic_profiles_raise_dynamic_bodies_and_preserve_static_bodies(self):
        source, fixture_zen = self._tagged_bnm_fixture([0.65, 0.95, 0.0])
        with mock.patch.object(physics.zen, "ZenPackage", fixture_zen, create=True):
            fields = physics._body_bounciness_fields(source)
            realistic = physics._edit_body_bounciness(source, 0.0)
            medium = physics._edit_body_bounciness(source, 0.10)
            high = physics._edit_body_bounciness(source, 0.20)

        self.assertEqual(realistic, source)
        np.testing.assert_allclose([value for _, value in fields], [0.65, 0.95, 0.0], atol=1e-6)
        with mock.patch.object(physics.zen, "ZenPackage", fixture_zen, create=True):
            medium_values = [value for _, value in physics._body_bounciness_fields(medium)]
            high_values = [value for _, value in physics._body_bounciness_fields(high)]
        np.testing.assert_allclose(medium_values, [0.75, 1.0, 0.0], atol=1e-6)
        np.testing.assert_allclose(high_values, [0.85, 1.0, 0.0], atol=1e-6)

    def test_disabled_models_for_any_character_expose_three_intensity_variants(self):
        with tempfile.TemporaryDirectory() as game:
            root = pathlib.Path(game) / "End" / "WardrobeVII_Disabled" / "~mods" / "CommunityPhysics"
            root.mkdir(parents=True)
            utoc = root / "Improved.utoc"
            utoc.write_bytes(b"test toc")
            utoc.with_suffix(".ucas").write_bytes(b"test data")
            targets = (
                "/Game/Character/Player/PC0000_00_Cloud_Standard/Model/PC0000_00_BNM",
                "/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM",
            )
            packages = {i: {"name": target, "chunk": i} for i, target in enumerate(targets, 1)}
            package_data = {1: b"cloud", 2: b"tifa"}

            class Toc:
                def __init__(self, path):
                    self.path = path
                    self.raw = package_data
                def read(self, chunk): return self.raw[chunk]
                def close(self): pass

            with mock.patch.object(physics.iostore, "Toc", side_effect=Toc), \
                 mock.patch.object(physics.rename, "read_packages", return_value=packages), \
                 mock.patch.object(physics, "BUILTIN_MODEL_DIR", str(pathlib.Path(game) / "builtins")), \
                 mock.patch.object(physics, "MODEL_LIBRARY_DIR", str(pathlib.Path(game) / "library")), \
                 mock.patch.object(physics, "_body_bounciness_fields",
                                   side_effect=lambda raw: [(0, 0.0)] if raw == b"cloud"
                                   else [(0, 0.65)] if raw == b"tifa" else []):
                models = physics.model_candidates(game)

        self.assertEqual(len(models), 3)
        variants = [model for model in models if model.get("profile")]
        self.assertEqual(len(variants), 3)
        self.assertEqual([model["profile"]["increment"] for model in variants], [0.0, 0.10, 0.20])
        self.assertEqual([model["profile"]["id"] for model in variants], ["realistic", "medium", "high"])
        self.assertTrue(all(model["characters"] == ["Cloud", "Tifa"] and not model["enabled"] for model in variants))

    def test_physics_model_targets_are_matched_case_insensitively(self):
        names = [
            "/game/character/player/pc0002_00_tifa_standard/model/pc0002_00_bnm",
            "/Game/Character/Player/PC0099_00_Unknown/Model/PC0099_00_BNM",
        ]
        self.assertEqual(
            physics.supported_model_targets(names),
            (
                "/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM",
                "/Game/Character/Player/PC0099_00_Unknown/Model/PC0099_00_BNM",
            ),
        )

    def test_tifa_physics_is_shared_by_all_detected_character_rigs(self):
        model = dict(
            characters=["Tifa"],
            targets=["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"],
        )
        self.assertTrue(physics.model_available_for_costume(model, {"characters": ["Tifa"]}))
        self.assertTrue(physics.model_available_for_costume(
            model, {"character": "Tifa", "characters": ["Tifa", "Cloud"]}))
        self.assertTrue(physics.model_available_for_costume(model, {"character": "Cloud"}))
        self.assertTrue(physics.model_available_for_costume(model, {"character": "Aerith"}))
        self.assertTrue(physics.model_available_for_costume(model, {"characters": []}))
        self.assertTrue(physics.model_available_for_costume(model, {}))

    def test_non_tifa_models_still_require_matching_character_targets(self):
        model = dict(
            targets=["/Game/Character/Player/PC0003_00_Aerith_Standard/Model/PC0003_00_BNM"],
        )
        self.assertTrue(physics.model_available_for_costume(model, {"character": "Aerith"}))
        self.assertFalse(physics.model_available_for_costume(model, {"character": "Cloud"}))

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

    def test_scan_cache_migrates_rig_metadata_without_invalidating_entries(self):
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "scan_cache.json"
            original = {
                "v": 9,
                "mods": {
                    "tifa": {"sig": [12, 34], "c": {"character": "Tifa", "status": "ready"}},
                    "unknown": {"sig": [56, 78], "c": {"character": None, "status": "unsupported"}},
                },
            }
            path.write_text(json.dumps(original), encoding="utf-8")

            migrated = retrofit._load_cache(str(path))

            self.assertEqual(migrated["tifa"]["sig"], [12, 34])
            self.assertEqual(migrated["tifa"]["c"]["characters"], ["Tifa"])
            self.assertEqual(migrated["unknown"]["c"]["characters"], [])
            original["v"] = 8
            path.write_text(json.dumps(original), encoding="utf-8")
            self.assertEqual(retrofit._load_cache(str(path)), {})

    def test_scan_reuses_unchanged_v9_entries_after_cache_migration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            game = root / "game"
            mod = game / "End" / "Mods" / "TifaCostume"
            containers = mod / "Content" / "Paks" / "WindowsNoEditor"
            containers.mkdir(parents=True)
            utoc = containers / "costume.utoc"
            utoc.write_bytes(b"unchanged")
            candidate = {
                "kind": "dresscode", "name": "TifaCostume", "label": "TifaCostume",
                "path": str(mod), "utoc": str(utoc), "status": "ready", "character": "Tifa",
                "detail": "", "meshes": [], "models": [], "format": "1.005", "made": False,
            }
            cache_path = root / "scan_cache.json"
            cache_path.write_text(json.dumps({
                "v": 9,
                "mods": {
                    os.path.normcase(str(utoc)): {"sig": retrofit._sig(str(utoc)), "c": candidate},
                },
            }), encoding="utf-8")
            messages = []

            candidates = retrofit.candidates(str(game), log=messages.append, cache=str(cache_path))

            self.assertEqual(len(candidates), 1)
            self.assertEqual(candidates[0]["characters"], ["Tifa"])
            self.assertNotIn("Reading new or changed mods...", messages)
            self.assertEqual(json.loads(cache_path.read_text(encoding="utf-8"))["v"], retrofit.SCAN_VERSION)

    def test_alternate_outfit_uses_exact_same_character_then_shared_tifa_target(self):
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
        self.assertEqual(
            physics._model_asset_path_for_reference(model, cloud, asset_paths),
            "/Game/WardrobeVII/PhysicsModels/TifaModel_a1/PC0002_00_BNM",
        )

    def test_non_tifa_references_fall_back_to_shared_tifa_physics(self):
        model = dict(
            id="TifaModel_a1",
            name="TifaModel",
            targets=["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"],
        )
        reference = "/Game/Character/Player/PC0003_08_Aerith_CostaClothing2/Model/PC0003_08_BNM"
        self.assertEqual(
            physics._model_asset_path_for_reference(model, reference, physics._model_asset_paths(model)),
            "/Game/WardrobeVII/PhysicsModels/TifaModel_a1/PC0002_00_BNM",
        )

    def test_non_tifa_model_does_not_fall_back_across_characters(self):
        model = dict(
            id="AerithModel_a1",
            targets=["/Game/Character/Player/PC0003_00_Aerith_Standard/Model/PC0003_00_BNM"],
        )
        reference = "/Game/Character/Player/PC0000_08_Cloud_CostaClothing/Model/PC0000_08_BNM"
        self.assertIsNone(
            physics._model_asset_path_for_reference(model, reference, physics._model_asset_paths(model)),
        )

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
                                   side_effect=lambda toc: active_packages if toc.path == str(active) else other_packages), \
                 mock.patch.object(physics, "BUILTIN_MODEL_DIR", str(pathlib.Path(game) / "builtins")), \
                 mock.patch.object(physics, "MODEL_LIBRARY_DIR", str(pathlib.Path(game) / "library")):
                models = physics.model_candidates(game)

        self.assertEqual(len(models), 2)
        self.assertEqual(models[0]["name"], "TifaModel")
        self.assertTrue(models[0]["enabled"])
        self.assertEqual(models[0]["characters"], ["Tifa"])
        self.assertEqual(len(models[0]["targets"]), 2)
        self.assertEqual(models[1]["name"], "OtherModel")
        self.assertFalse(models[1]["enabled"])

    def test_external_zz_physics_models_are_discoverable_but_wardrobe_outputs_are_excluded(self):
        with tempfile.TemporaryDirectory() as game:
            root = pathlib.Path(game) / "End" / "Content" / "Paks" / "~mods"
            source = root / "ZZ-Heavy Bust Physics Tifa (Claude)"
            source.mkdir(parents=True)
            targets_by_path = {}
            for name in ("Tifa", "Big", "Huge"):
                utoc = source / f"z_HeavyBust{name}_P.utoc"
                utoc.write_bytes(b"test toc")
                utoc.with_suffix(".ucas").write_bytes(b"test data")
                targets_by_path[str(utoc)] = {
                    index: {"name": f"/Game/HeavyBust/{name}/PC0002_{outfit:02d}_BNM"}
                    for index, outfit in enumerate((0, 8, 9), 1)
                }

            for own_name in (physics.CONTAINER_DIR, physics.MODEL_CONTAINER_DIR):
                own = root / own_name
                own.mkdir()
                utoc = own / "wardrobe.utoc"
                utoc.write_bytes(b"wardrobe toc")
                utoc.with_suffix(".ucas").write_bytes(b"wardrobe data")
                targets_by_path[str(utoc)] = {
                    1: {"name": "/Game/WardrobeVII/Physics/PC0002_00_BNM"}
                }

            class Toc:
                def __init__(self, path): self.path = path
                def close(self): pass

            with mock.patch.object(physics.iostore, "Toc", side_effect=Toc), \
                 mock.patch.object(physics.rename, "read_packages",
                                   side_effect=lambda toc: targets_by_path[toc.path]), \
                 mock.patch.object(physics, "BUILTIN_MODEL_DIR", str(pathlib.Path(game) / "builtins")), \
                 mock.patch.object(physics, "MODEL_LIBRARY_DIR", str(pathlib.Path(game) / "library")):
                models = physics.model_candidates(game)

        self.assertEqual(len(models), 3)
        self.assertEqual(
            {model["container"] for model in models},
            {"z_HeavyBustTifa_P.utoc", "z_HeavyBustBig_P.utoc", "z_HeavyBustHuge_P.utoc"},
        )
        self.assertTrue(all(model["characters"] == ["Tifa"] for model in models))
        self.assertTrue(all(physics.model_available_for_costume(
            model, {"character": "Tifa", "characters": ["Tifa"]}) for model in models))
        self.assertTrue(all(physics.model_available_for_costume(
            model, {"character": "Cloud", "characters": ["Cloud"]}) for model in models))
        self.assertTrue(all(physics.model_available_for_costume(
            model, {"character": "Aerith", "characters": ["Aerith"]}) for model in models))

    def test_bundled_models_tune_the_body_physics_container(self):
        shared = os.path.join(physics.BUNDLE, physics.BASE + ".utoc")
        names = sorted(physics.TARGETS.values())

        class Toc:
            def __init__(self, path): self.path = path
            def close(self): pass

        with mock.patch.object(physics.iostore, "Toc", side_effect=Toc), \
             mock.patch.object(physics.rename, "read_packages", side_effect=lambda toc: {
                 index: {"name": name} for index, name in enumerate(names)
             } if os.path.normcase(toc.path) == os.path.normcase(shared) else {}), \
             mock.patch.object(physics, "_read_profile_baselines", return_value=None), \
             mock.patch.object(physics, "MODEL_LIBRARY_DIR", os.path.join(ROOT, "missing-model-library")):
            models = physics.model_candidates("unused-game", include_profiles=False)

        bundled = [model for model in models if model["source_kind"] == "bundled"]
        self.assertEqual([model["name"] for model in bundled],
                         ["Natural Bounce", "Springy Bounce", "Heavy Bounce", "Lustful Quiver"])
        self.assertEqual([model["id"] for model in bundled],
                         ["Builtin_BustSubtle", "Builtin_BustMedium", "Builtin_BustStrong", "Builtin_LustfulQuiver"])
        for model in bundled:
            self.assertTrue(physics.tunes_body_physics(model))
            self.assertFalse(model["enabled"]); self.assertTrue(model["managed"])
            # every character and outfit keeps its own physics asset
            self.assertEqual(set(model["targets"]), set(names))
            paths = physics._model_asset_paths(model)
            for ref, leaf in (("/Game/Character/Player/PC0003_00_Aerith_Standard/Model/PC0003_00_BNM", "PC0003_00_BNM"),
                              ("/Game/WardrobeVII/Physics/PC0002_09_BNM", "PC0002_09_BNM")):
                self.assertTrue(physics._model_asset_path_for_reference(model, ref, paths).endswith("/" + leaf))
            for character in ("Tifa", "Aerith", "Cloud"):
                self.assertTrue(physics.model_available_for_costume(model, {"character": character}))

    def test_model_metadata_rejects_non_string_ids_and_names(self):
        with tempfile.TemporaryDirectory() as temp:
            metadata = pathlib.Path(temp) / "model.json"
            for value in ({"schema": 1, "id": 123}, {"schema": 1, "name": ["Custom"]}):
                metadata.write_text(json.dumps(value), encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "invalid physics model"):
                    physics._load_model_metadata(temp)

    def test_import_physics_model_from_utoc_and_zip_into_managed_library(self):
        target = "/Game/Character/Player/PC0002_00_BNM"

        class Toc:
            def __init__(self, path): self.path = path
            def close(self): pass

        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            source = root / "source"; source.mkdir()
            utoc = source / "z_Custom_P.utoc"; utoc.write_bytes(b"utoc")
            ucas = source / "z_Custom_P.ucas"; ucas.write_bytes(b"ucas")
            library = root / "library"
            with mock.patch.object(physics.iostore, "Toc", side_effect=Toc), \
                 mock.patch.object(physics.rename, "read_packages", return_value={1: {"name": target}}):
                imported = physics.import_physics_models(str(utoc), str(library), log=lambda _: None)

                self.assertEqual(imported[0]["name"], "Custom")
                self.assertEqual((pathlib.Path(imported[0]["source_dir"]) / utoc.name).read_bytes(), b"utoc")
                self.assertEqual((pathlib.Path(imported[0]["source_dir"]) / ucas.name).read_bytes(), b"ucas")
                self.assertEqual(
                    json.loads((pathlib.Path(imported[0]["source_dir"]) / "model.json").read_text())["id"],
                    imported[0]["id"],
                )

                archive = root / "another-model.zip"
                with zipfile.ZipFile(archive, "w") as stream:
                    stream.write(utoc, "Nested/z_Second_P.utoc")
                    stream.write(ucas, "Nested/z_Second_P.ucas")
                zipped = physics.import_physics_models(str(archive), str(library), log=lambda _: None)

        self.assertEqual(len(zipped), 1)
        self.assertEqual(zipped[0]["name"], "Second")
        self.assertNotEqual(imported[0]["id"], zipped[0]["id"])

    def test_import_rejects_mixed_content_and_missing_sidecars(self):
        class Toc:
            def __init__(self, path): self.path = path
            def close(self): pass

        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            utoc = root / "mixed.utoc"; utoc.write_bytes(b"toc")
            (root / "mixed.ucas").write_bytes(b"ucas")
            with mock.patch.object(physics.iostore, "Toc", side_effect=Toc), \
                 mock.patch.object(physics.rename, "read_packages", return_value={
                     1: {"name": "/Game/Character/Player/PC0002_00_BNM"},
                     2: {"name": "/Game/Unrelated/Asset"},
                 }):
                with self.assertRaisesRegex(RuntimeError, "physics-only"):
                    physics.import_physics_models(str(utoc), str(root / "library"), log=lambda _: None)

            (root / "mixed.ucas").unlink()
            with self.assertRaisesRegex(RuntimeError, "matching .ucas"):
                physics.import_physics_models(str(utoc), str(root / "library"), log=lambda _: None)

    def test_physics_model_manager_toggles_global_source_containers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            active = root / "game" / "End" / "Content" / "Paks" / "~mods" / "Physics"
            disabled = root / "game" / "End" / "WardrobeVII_Disabled" / "~mods"
            active.mkdir(parents=True)
            utoc = active / "source.utoc"; utoc.write_bytes(b"toc")
            for extension in (".ucas", ".pak"):
                utoc.with_suffix(extension).write_bytes(extension.encode())
            model = dict(source_kind="installed", enabled=True, utoc=str(utoc), label="Global Tifa source")

            with mock.patch.multiple(manage, PAKS_MODS=str(active.parent), DIS_PAKS=str(disabled),
                                     DISABLED=str(disabled.parent)), \
                 mock.patch.object(manage, "vortex_of", return_value=None):
                moved = wardrobe.toggle_physics_model_source(model, False, log=lambda _: None)

            self.assertFalse(utoc.exists())
            self.assertTrue(pathlib.Path(moved).exists())
            self.assertTrue(pathlib.Path(moved[:-5] + ".ucas").exists())
            self.assertTrue(pathlib.Path(moved[:-5] + ".pak").exists())

    def test_unused_model_cleanup_and_import_removal_respect_assignments(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            library = root / "library"
            imported_dir = library / "Imported_Custom"
            imported_dir.mkdir(parents=True)
            source = imported_dir / "model.utoc"; source.write_bytes(b"source")
            generated_root = root / "game" / "End" / "Content" / "Paks" / "~mods" / physics.MODEL_CONTAINER_DIR
            used_copy = generated_root / "Imported_Custom"; used_copy.mkdir(parents=True)
            orphan_copy = generated_root / "Orphan_Model"; orphan_copy.mkdir(parents=True)
            model = dict(id="Imported_Custom", source_model_id="Imported_Custom", source_kind="imported",
                         source_dir=str(imported_dir), label="Custom")
            manifest_path = root / "installed.json"
            with mock.patch.multiple(wardrobe, GAME=str(root / "game"), MANIFEST=str(manifest_path)), \
                 mock.patch.object(physics, "MODEL_LIBRARY_DIR", str(library)), \
                 mock.patch.object(physics, "model_candidates", return_value=[model]):
                wardrobe.record_install("Costume (physics model)", {
                    "kind": "physics_model", "model_id": "Imported_Custom", "source_model_id": "Imported_Custom",
                })
                with self.assertRaisesRegex(wardrobe.WardrobeError, "restore every costume"):
                    wardrobe.remove_imported_physics_model("Imported_Custom", log=lambda _: None)

                wardrobe._save_manifest({})
                removed = wardrobe.remove_imported_physics_model(
                    "Imported_Custom", log=lambda _: None, models=[model]
                )

            self.assertEqual(removed["id"], "Imported_Custom")
            self.assertFalse(imported_dir.exists())
            self.assertFalse(used_copy.exists())
            self.assertFalse(orphan_copy.exists())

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

    def test_physics_model_assignment_allows_shared_tifa_model_for_other_character(self):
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

            def stage_container(source, _model, directory):
                result = pathlib.Path(directory) / pathlib.Path(source).name
                result.write_bytes(b"cross-character toc")
                result.with_suffix(".ucas").write_bytes(b"cross-character data")
                return str(result), [_model["targets"][0]]

            def install_model(_model, game_path, _out_root, _log):
                target = pathlib.Path(game_path) / "End" / "Content" / "Paks" / "~mods" / "ZZ-WardrobeVII Physics Models" / _model["id"]
                target.mkdir(parents=True, exist_ok=True)
                return str(target)

            with mock.patch.multiple(wardrobe, GAME=str(game), OUT=str(root / "out"), BACKUPS=str(root / "backups"),
                                     MANIFEST=str(root / "installed.json")), \
                 mock.patch.object(physics, "retarget_container", side_effect=stage_container) as retarget, \
                 mock.patch.object(physics, "ensure_model_container", side_effect=install_model):
                wardrobe.apply_physics_model("TifaModel", c, log=lambda _: None, cands=[c], models=[model])

                retarget.assert_called_once()
                self.assertEqual(utoc.read_bytes(), b"cross-character toc")
                self.assertIn("CloudCostume (physics model)", wardrobe.manifest())

    def test_profile_labels_keep_legacy_aliases(self):
        self.assertEqual(
            [(p["id"], p["label"], p["legacy_label"]) for p in physics.PHYSICS_INTENSITY_PROFILES],
            [
                ("realistic", "Natural", "Realistic (low)"),
                ("medium", "Enhanced", "Medium"),
                ("high", "Advanced", "High"),
            ],
        )

    def test_character_physics_defaults_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "physics_assignments.json"
            with mock.patch.object(wardrobe, "PHYSICS_ASSIGNMENTS", str(path)):
                wardrobe._save_physics_assignments({
                    "schema_version": 1,
                    "character_defaults": {
                        "PC0002": {"model_id": "TifaModel_123", "label": "TifaModel - Enhanced"}
                    },
                })
                self.assertEqual(
                    wardrobe.character_physics_defaults()["PC0002"]["model_id"],
                    "TifaModel_123",
                )
                self.assertTrue(path.is_file())
                self.assertFalse(list(path.parent.glob(".physics_assignments_*.json")))

    def test_character_default_preserves_explicit_and_legacy_overrides(self):
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "physics_assignments.json"
            costumes = [
                {"name": "TifaDefault", "label": "Tifa default", "character": "Tifa", "characters": ["Tifa"]},
                {"name": "TifaOverride", "label": "Tifa override", "character": "Tifa", "characters": ["Tifa"]},
                {"name": "TifaLegacyOverride", "label": "Tifa legacy override",
                 "character": "Tifa", "characters": ["Tifa"]},
            ]
            model = {
                "name": "TifaModel", "label": "TifaModel - Enhanced", "id": "TifaModel_123",
                "enabled": False, "characters": ["Tifa"],
                "profile": {"label": "Enhanced", "legacy_label": "Medium"},
                "targets": ["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"],
            }
            applied = []

            def existing(c):
                if c["name"] == "TifaOverride":
                    return {"assignment_scope": "costume_override"}
                if c["name"] == "TifaLegacyOverride":
                    return {"model_id": "OldModel"}
                return None

            def apply(model_id, costume, *args, **kwargs):
                applied.append((model_id, costume["name"], kwargs.get("assignment_scope")))

            with mock.patch.object(wardrobe, "PHYSICS_ASSIGNMENTS", str(path)), \
                 mock.patch.object(wardrobe, "retrofit_candidates", return_value=costumes), \
                 mock.patch.object(physics, "model_candidates", return_value=[model]), \
                 mock.patch.object(wardrobe, "_physics_model_record", side_effect=existing), \
                 mock.patch.object(wardrobe, "apply_physics_model", side_effect=apply):
                done, failed, skipped = wardrobe.set_character_physics_default(
                     "Tifa", "Enhanced", log=lambda _msg: None)

            self.assertEqual([c["name"] for c in done], ["TifaDefault"])
            self.assertEqual(failed, [])
            self.assertEqual(
                [c["name"] for c in skipped],
                ["TifaOverride", "TifaLegacyOverride"],
            )
            self.assertEqual(applied, [("TifaModel_123", "TifaDefault", "character_default")])
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["character_defaults"]["PC0002"]["model_id"], "TifaModel_123")

    def test_apply_saved_defaults_preserves_legacy_assignments(self):
        costume = {"name": "TifaLegacy", "label": "Tifa legacy", "character": "Tifa",
                   "characters": ["Tifa"]}
        model = {
            "id": "TifaModel_123", "enabled": False,
            "targets": ["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"],
        }
        with mock.patch.object(wardrobe, "character_physics_defaults",
                               return_value={"PC0002": {"model_id": "TifaModel_123"}}), \
             mock.patch.object(wardrobe, "retrofit_candidates", return_value=[costume]), \
             mock.patch.object(physics, "model_candidates", return_value=[model]), \
             mock.patch.object(wardrobe, "_physics_model_record", return_value={"model_id": "OldModel"}), \
             mock.patch.object(wardrobe, "apply_physics_model") as apply:
            done, failed = wardrobe.apply_character_physics_defaults(log=lambda _msg: None)
        self.assertEqual((done, failed), ([], []))
        apply.assert_not_called()

    def test_inherit_uses_saved_character_default(self):
        costume = {"name": "TifaCostume", "label": "Tifa costume", "character": "Tifa",
                   "characters": ["Tifa"]}
        models = [{"id": "TifaModel_123"}]
        with mock.patch.object(wardrobe, "character_physics_defaults",
                               return_value={"PC0002": {"model_id": "TifaModel_123"}}), \
             mock.patch.object(physics, "model_candidates", return_value=models), \
             mock.patch.object(wardrobe, "apply_physics_model", return_value=costume) as apply:
            result = wardrobe.inherit_character_physics_model(
                costume, log=lambda _msg: None, cands=[costume], models=models)
        self.assertIs(result, costume)
        apply.assert_called_once_with("TifaModel_123", costume, mock.ANY, [costume], models,
                                      assignment_scope="character_default")

    def test_inherit_without_saved_default_restores_original(self):
        costume = {"name": "TifaCostume", "label": "Tifa costume", "character": "Tifa",
                   "characters": ["Tifa"]}
        with mock.patch.object(wardrobe, "character_physics_defaults", return_value={}), \
             mock.patch.object(wardrobe, "apply_physics_model", return_value=costume) as apply:
            wardrobe.inherit_character_physics_model(
                costume, log=lambda _msg: None, cands=[costume])
        apply.assert_called_once_with("default", costume, mock.ANY, [costume], None,
                                      assignment_scope="character_default")

    def test_character_name_resolves_to_stable_player_id(self):
        self.assertEqual(wardrobe._character_id("Tifa"), "PC0002")
        self.assertEqual(wardrobe._character_id("PC0002"), "PC0002")
        self.assertEqual(wardrobe._character_id("Red XIII"), "PC0004")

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
        z = np.array([68.0, 78.0, 88.0, 98.0, 104.0, 116.0])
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
        # the chest follows its chain like the game's fuller Tifa bodies (about 0.9)
        self.assertGreaterEqual(profiles["chest"][0], 0.85)
        self.assertLessEqual(profiles["chest"][0], inject.W_TOTAL_CHEST)
        self.assertLessEqual(profiles["hips"][0], 0.45)
        self.assertGreater(profiles["hips"][2] - profiles["hips"][1], 15.0)
        self.assertLess(profiles["belly"][0], profiles["chest"][0])
        self.assertGreater(profiles["thighs"][0], 0.50)
        self.assertGreater(profiles["thighs"][2], 18.0)
        self.assertLessEqual(inject.W_TOTAL, 0.80)
        self.assertLess(inject.W_TOTAL_CHEST, 1.0)

    def test_large_bodies_get_fuller_hips_thigh_and_belly_weights(self):
        self.assertEqual(inject.body_weight_gain(1.0), (1.0, 1.0, inject.W_TOTAL))
        self.assertEqual(inject.body_weight_gain(0.8), (1.0, 1.0, inject.W_TOTAL))
        gain, reach, cap = inject.body_weight_gain(inject.CHEST_SCALE_MAX)
        self.assertGreater(gain, 1.4); self.assertGreater(reach, 1.2)
        self.assertGreater(cap, inject.W_TOTAL); self.assertLessEqual(cap, inject.BODY_W_MAX)

    def test_chest_falloff_grows_with_the_chest(self):
        self.assertEqual(inject.chest_falloff_scale(inject.TIFA_DEPTH), 1.0)
        self.assertEqual(inject.chest_falloff_scale(5.0), 1.0)
        self.assertAlmostEqual(inject.chest_falloff_scale(23.0), inject.CHEST_SCALE_MAX)
        self.assertGreater(inject.chest_falloff_scale(16.0), 1.0)


class StaleBundledModelTests(unittest.TestCase):
    def test_folders_left_under_a_renamed_id_are_hidden(self):
        with tempfile.TemporaryDirectory() as d:
            for folder, mid in (("bust_medium", "Builtin_BustMedium"), ("all_characters_full", "Builtin_AllCharactersFull"),
                                ("heavy_bust_big", "Builtin_HeavyBustBig")):
                os.makedirs(os.path.join(d, folder))
                with open(os.path.join(d, folder, "model.json"), "w") as f: json.dump({"schema": 1, "id": mid}, f)
            self.assertTrue(physics.stale_bundled_model({"id": "Builtin_HeavyBustBig"}, d))
            self.assertTrue(physics.stale_bundled_model({"id": "Builtin_AllCharactersFull"}, d))
            self.assertFalse(physics.stale_bundled_model({"id": "Builtin_BustMedium"}, d))
            self.assertFalse(physics.stale_bundled_model({"id": "Builtin_HeavyBustHuge"}, d))

    def test_bundled_models_are_listed_subtle_to_strong(self):
        order = {}
        for name in ("subtle", "medium", "strong"):
            with open(ROOT / "physics" / "models" / f"bust_{name}" / "model.json", encoding="utf-8") as f:
                m = json.load(f)
            order[m["order"]] = m["name"]
        self.assertEqual([order[k] for k in sorted(order)], ["Natural Bounce", "Springy Bounce", "Heavy Bounce"])


class ModelContainerUpdateTests(unittest.TestCase):
    def test_a_model_copy_from_other_settings_is_built_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = os.path.join(tmp, "game")
            src = os.path.join(tmp, "src.utoc"); open(src, "wb").write(b"toc"); open(src[:-5] + ".ucas", "wb").write(b"cas")
            model = dict(id="Builtin_BustStrong", name="Heavy Bounce", utoc=src, targets=["/Game/X/PC0002_00_BNM"],
                         tuning={"fields": {"m_Bounciness": {"scale": 2.0}}})
            dst = os.path.join(game, "End", "Content", "Paks", "~mods", physics.MODEL_CONTAINER_DIR, model["id"])
            os.makedirs(dst); open(os.path.join(dst, "old.utoc"), "wb").write(b"old")

            def clone(m, out):
                open(os.path.join(out, "new.utoc"), "wb").write(b"new")
            with mock.patch.object(physics, "_clone_model_container", side_effect=clone):
                self.assertFalse(physics.model_container_current(model, game))
                physics.ensure_model_container(model, game, os.path.join(tmp, "out"), log=lambda _: None)
            self.assertEqual(sorted(os.listdir(dst)), ["new.utoc", physics.MODEL_STAMP])
            self.assertTrue(physics.model_container_current(model, game))
            # changing the tuning makes the installed copy out of date again
            model["tuning"] = {"fields": {"m_Bounciness": {"scale": 1.5}}}
            self.assertFalse(physics.model_container_current(model, game))

    def test_costume_check_flags_an_out_of_date_model(self):
        import stability
        c = dict(physics_refs=["/Game/WardrobeVII/PhysicsModels/Builtin_BustStrong/PC0002_00_BNM"], models=["Tifa"])
        with tempfile.TemporaryDirectory() as models_dir:
            os.makedirs(os.path.join(models_dir, "Builtin_BustStrong"))
            ctx = dict(container_status="ok", models_dir=models_dir, stale_models={"Builtin_BustStrong"})
            codes = [f["code"] for f in stability._physics_findings(c, ctx)]
            self.assertIn("physics-model-stale", codes)
            ctx["stale_models"] = set()
            self.assertNotIn("physics-model-stale", [f["code"] for f in stability._physics_findings(c, ctx)])


class LegacyModelNameTests(unittest.TestCase):
    def test_saved_ids_and_names_map_to_renamed_models(self):
        from physics_names import canonical_id, physics_label
        self.assertEqual(canonical_id("Builtin_HeavyBustTifa"), "Builtin_BustSubtle")
        self.assertEqual(canonical_id("Builtin_HeavyBustHuge"), "Builtin_BustStrong")
        self.assertEqual(canonical_id("Builtin_AllCharactersFull"), "Builtin_BustMedium")
        self.assertEqual(physics_label("Builtin_AllCharactersHeavy"), "Heavy Bounce")
        self.assertEqual(canonical_id("Heavy Bust - Big"), "Springy Bounce")
        self.assertEqual(canonical_id("All Characters - Heavy"), "Heavy Bounce")
        self.assertEqual(canonical_id("Imported_Something"), "Imported_Something")
        self.assertEqual(physics_label("Builtin_HeavyBustBig"), "Springy Bounce")
        self.assertEqual(physics_label("All Characters - Natural - Advanced"), "Natural Bounce - Advanced")
        self.assertEqual(physics_label("Strong Bounce"), "Heavy Bounce")
        self.assertEqual(canonical_id("Subtle Bounce"), "Natural Bounce")


class BundledTuningTests(unittest.TestCase):
    ALL = ("subtle", "medium", "strong")

    def meta(self, name):
        folder = "bust_" + name
        return physics._load_model_metadata(os.path.join(ROOT, "physics", "models", folder))

    def test_bundled_models_never_change_the_chest_shape(self):
        for name in self.ALL:
            meta = self.meta(name)
            self.assertEqual(meta["source"], "body_physics")
            self.assertEqual(physics.motion_only_problems(meta["tuning"]), [])
            for group in physics.tuning_groups(meta["tuning"]):
                self.assertFalse(group.get("lower_body"))
                for field in ("mGravityScale", "m_Mass", "m_LocalTransform", "m_LocalRotation"):
                    self.assertNotIn(field, group["fields"])
                park = group["fields"].get("m_ParkRate")
                if park: self.assertGreaterEqual(park["scale"], 1.0); self.assertNotIn("max", park)

    def test_body_region_groups_only_touch_added_hips_thighs_and_belly(self):
        import re
        for name in self.ALL:
            more = self.meta(name)["tuning"]["more"]
            rx = re.compile(more[0]["bodies"])
            for body in ("Bdy_Inj_L_Butt_b_0_1", "Bdy_Inj_R_Thigh_b_0_1", "Bdy_Inj_C_Belly_b_0_1"):
                self.assertTrue(rx.search(body), body)
            for body in ("Bdy_Inj_L_Butt_a_0_1", "Bdy_Inj_L_Breast_b_Phy_0_1", "Tifa_C_Hip_a_0_1", "Bdy_Hair_a_0_1"):
                self.assertFalse(rx.search(body), body)

    def test_later_groups_skip_assets_without_those_bodies(self):
        bonamik = types.ModuleType("bonamik")
        calls = []
        def tune(raw, fields, select=None, cones=None):
            calls.append(select)
            if "Inj" in (select or ""): raise RuntimeError("no physics field matched the tuning rules")
            return raw + b"!"
        bonamik.tune = tune
        tuning = {"bodies": "Breast", "fields": {"m_Bounciness": {"scale": 1.2}},
                  "more": [{"bodies": "Bdy_Inj_", "fields": {"m_Damping": {"scale": 0.5}}}]}
        with mock.patch.dict(sys.modules, {"bonamik": bonamik}):
            self.assertEqual(physics._tune_package(b"x", tuning), b"x!")
        self.assertEqual(calls, ["Breast", "Bdy_Inj_"])

    def test_bundled_models_match_every_bust_body(self):
        import re
        for name in self.ALL:
            rx = re.compile(self.meta(name)["tuning"]["bodies"])
            for body in ("Bdy_Tifa_L_Breast_b_Phy_0_1", "Bdy_Tifa_Bdy_Tifa_R_Breast_b_Phy_0_1_0_1",
                         "Bdy_Inj_L_Breast_b_Phy_0_1", "L_Breast_b_Phy"):
                self.assertTrue(rx.search(body), body)
            self.assertFalse(rx.search("Bdy_Hair_a_0_1"))

    def test_bundled_models_fit_their_targets(self):
        f = {n: self.meta(n)["tuning"]["fields"] for n in self.ALL}
        get = lambda n, k: f[n].get(k, {}).get("scale", 1.0)
        order = ("subtle", "medium", "strong")
        # every model is weighty: bounce stays below an elastic slap, damping and velocity damping
        # keep it from rippling on forever, and the chest settles off its limits instead of bouncing
        for n in self.ALL:
            self.assertLessEqual(f[n]["m_Bounciness"]["max"], 0.6)
            self.assertGreaterEqual(get(n, "m_Damping"), 0.75)
            self.assertGreaterEqual(get(n, "mVelocityDamping"), 1.0)
            self.assertGreater(get(n, "mConstraintDamping"), 1.0)
            self.assertEqual(get(n, "mActorTransDrag"), 1.0)        # preserve directional response
        # natural to heavy: more inertia and less damping; natural bounces least
        self.assertEqual(sorted(order, key=lambda n: get(n, "mActorFictitiousForce")), list(order))
        self.assertEqual(min(self.ALL, key=lambda n: get(n, "m_Bounciness")), "subtle")
        self.assertEqual(min(self.ALL, key=lambda n: get(n, "m_Damping")), "strong")
        # springy keeps returning to its shape; heavy adds no extra pull back
        self.assertEqual(max(self.ALL, key=lambda n: get(n, "m_ParkRate")), "medium")
        self.assertEqual(get("strong", "m_ParkRate"), 1.0)
        cone = lambda n, k: self.meta(n)["tuning"]["cones"].get(k, {}).get("scale", 1.0)
        vertical = lambda n: cone(n, "mLimitZ")
        lateral = lambda n: cone(n, "mLimitY")
        # springy is the tight bounce: the chest's full vertical range, a third of its sway
        self.assertEqual(vertical("medium"), 1.0)
        self.assertLess(lateral("medium"), min(lateral("subtle"), lateral("strong")))
        # Local Y is down, so rotating about Y swings the chain side-to-side;
        # rotating about Z lets it move up and down.
        for n in self.ALL:
            self.assertLessEqual(get(n, "mActorCentrifugal"), 0.3)
            self.assertLess(lateral(n), 1.0)
            self.assertLessEqual(vertical(n), 1.0)
            self.assertGreater(get(n, "mActorRotDrag"), 1.0)
        # every model also moves the hips, thighs and belly when the costume has them
        for n in self.ALL:
            self.assertEqual(len(self.meta(n)["tuning"]["more"]), 1)

    def test_shape_changing_rules_are_refused(self):
        for fields, cones in (({"mGravityScale": {"scale": 1.1}}, {}), ({"m_Mass": {"scale": 2}}, {}),
                              ({"m_ParkRate": {"scale": 0.85}}, {}), ({"m_LocalTransform": {"scale": 1.0}}, {}),
                              ({"m_Bounciness": {"scale": 1.2}}, {"mLimitY": {"scale": 1.15}}),
                              ({"m_Bounciness": {"scale": 1.2}}, {"mOuterOffset": {"scale": 1.0}}),
                              ({"m_Bounciness": {"scale": 1.2}}, {"mInnerConeStr": {"scale": 0.5}})):
            tuning = {"bodies": "Breast", "fields": fields, "cones": cones}
            self.assertTrue(physics.motion_only_problems(tuning), (fields, cones))
            with self.assertRaisesRegex(RuntimeError, "resting shape"):
                physics._check_tuning(tuning, "model.json")
        ok = {"fields": {"m_Bounciness": {"scale": 1.2}, "m_ParkRate": {"scale": 1.1}},
              "cones": {"mLimitY": {"scale": 0.7}, "mLimitZ": {"scale": 0.8},
                        "mInnerConeStr": {"add": 0.1}}}
        self.assertEqual(physics.motion_only_problems(ok), [])
        for cones in (
            {"mLimitZ": {"scale": 1.01}},
            {"mLimitZ": {"scale": 2.0}},
            {"mLimitZ": {"add": 0.1}},
            {"mLimitY": {"scale": 1.1}},
        ):
            self.assertTrue(physics.motion_only_problems(
                {"fields": {"m_Bounciness": {"scale": 1.2}}, "cones": cones}), cones)

    def test_lower_body_groups_cannot_change_resting_weight_or_pose(self):
        heavy = {"fields": {"m_Bounciness": {"scale": 1.2}},
                 "more": [{"bodies": "Bdy_Inj_[LRC]_(Butt|Thigh|Belly)_b", "lower_body": True,
                           "fields": {"m_Mass": {"scale": 5}, "mGravityScale": {"scale": 2}, "m_ParkRate": {"scale": 0.5}}}]}
        self.assertEqual(physics.motion_only_problems(heavy), ["m_Mass", "mGravityScale", "m_ParkRate"])
        with self.assertRaisesRegex(RuntimeError, "resting shape"):
            physics._check_tuning(heavy, "model.json")
        for bodies in ("Breast", "Bdy_Inj_", ""):
            bad = {"fields": {"m_Bounciness": {"scale": 1.2}},
                   "more": [{"bodies": bodies, "lower_body": True, "fields": {"m_Mass": {"scale": 5}}}]}
            self.assertTrue(physics.motion_only_problems(bad), bodies)
        top = {"lower_body": True, "bodies": "Butt", "fields": {"m_Mass": {"scale": 5}}}
        with self.assertRaises(RuntimeError):
            physics._check_tuning(top, "model.json")
        unmarked = {"fields": {"m_Bounciness": {"scale": 1.2}}, "more": [{"bodies": "Butt", "fields": {"m_Mass": {"scale": 5}}}]}
        self.assertTrue(physics.motion_only_problems(unmarked))

    def test_invalid_tuning_is_refused(self):
        for bad in ({}, {"fields": {}}, {"fields": {"m_Bounciness": {"scale": "x"}}},
                    {"fields": {"m_Bounciness": {"bogus": 1}}}, {"bodies": "(", "fields": {"m_Bounciness": {"scale": 1}}},
                    {"fields": {"m_Bounciness": {"scale": 1}}, "cones": {"mLimitZ": {"scale": "x"}}},
                    {"fields": {"m_Bounciness": {"scale": 1}}, "more": [{"fields": {"m_Mass": "x"}}]},
                    {"fields": {"m_Bounciness": {"scale": 1}}, "more": [{"fields": {}, "more": []}]}):
            with self.assertRaises(RuntimeError):
                physics._check_tuning(bad, "model.json")

    def test_springy_is_the_tight_bounce(self):
        """Springy Bounce uses the tuning first made for Red Velvet Tifa: a firm up-and-down
        bounce, no swing on turns and little side-to-side sway."""
        t = self.meta("medium")["tuning"]
        scale = {k: v["scale"] for k, v in t["fields"].items()}
        self.assertEqual(scale, {
            "m_Bounciness": 2.2, "m_Damping": 0.8, "m_ParkRate": 1.5, "mVelocityDamping": 1.5,
            "mConstraintDamping": 1.4, "mActorFictitiousForce": 2.4, "mChainRootFictitiousForce": 1.8,
            "mActorCentrifugal": 0.0, "mChainRootCentrifugal": 0.0, "mActorRotDrag": 3.0, "mChainRootRotDrag": 3.0})
        self.assertEqual(t["fields"]["m_Bounciness"]["max"], 0.6)
        self.assertEqual(t["cones"], {"mLimitY": {"scale": 0.3}})
        physics._check_tuning(t, "bust_medium")


class CutsceneOverlayHeaderTests(unittest.TestCase):
    def test_asset_path_index_normalizes_game_mount_names(self):
        class FakeToc:
            paths = {
                1: "Character/Player/PC7005_00_Yuffie_StandardCFEnd2/Model/PC7005_00.uasset",
                2: "/Game/Character/Player/PC0000_00_Cloud_Standard/Model/PC0000_00.uasset",
            }

        assets = physics._asset_chunks_by_name(FakeToc())

        self.assertEqual(
            assets["/game/character/player/pc7005_00_yuffie_standardcfend2/model/pc7005_00"],
            1,
        )
        self.assertEqual(
            assets["/game/character/player/pc0000_00_cloud_standard/model/pc0000_00"],
            2,
        )

    def test_overlay_header_keeps_dependencies_and_pads_to_a_game_block(self):
            template = bytearray(0x20)
            entries = [
                {"pid": 0x1122334455667788, "store": bytes(32),
                 "dependencies": [0x8877665544332211, 0x1020304050607080]},
                {"pid": 0xAABBCCDDEEFF0011, "store": bytes(32), "dependencies": []},
            ]

            header = physics._cutscene_header(
                bytes(template), 0x1234567890ABCDEF, entries, 65536)

            self.assertEqual(len(header), 65536)
            self.assertEqual(struct.unpack_from("<Q", header, 0)[0], 0x1234567890ABCDEF)
            self.assertEqual(struct.unpack_from("<I", header, 8)[0], 2)
            self.assertEqual(struct.unpack_from("<I", header, 0x20)[0], 2)
            self.assertEqual(
                struct.unpack_from("<2Q", header, 0x24),
                (entries[0]["pid"], entries[1]["pid"]),
            )
            store_size = struct.unpack_from("<I", header, 0x34)[0]
            store_offset = 0x38
            self.assertEqual(store_size, 64 + 16)
            count, offset = struct.unpack_from("<II", header, store_offset + 24)
            self.assertEqual(count, 2)
            self.assertEqual(
                struct.unpack_from("<2Q", header, store_offset + 24 + offset),
                tuple(entries[0]["dependencies"]),
            )
            self.assertEqual(
                struct.unpack_from("<II", header, store_offset + 32 + 24), (0, 0))


class OriginalBackupTests(unittest.TestCase):
    """One backup per costume, of its original files; restoring puts it back."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.game, self.backups = root / "game", root / "backups"
        self.costume = self.game / "End" / "Mods" / "Cow" / "Content" / "Paks" / "WindowsNoEditor"
        self.costume.mkdir(parents=True)
        self.utoc = self.costume / "CowEnd.utoc"
        self.utoc.write_bytes(b"original toc"); self.utoc.with_suffix(".ucas").write_bytes(b"original data")
        self.c = dict(name="Cow", label="Cow", path=str(self.game / "End" / "Mods" / "Cow"), utoc=str(self.utoc),
                      enabled=True, format="1.005", character="Aerith")
        self.patch = mock.patch.multiple(wardrobe, GAME=str(self.game), OUT=str(root / "out"),
                                         BACKUPS=str(self.backups), MANIFEST=str(root / "installed.json"))
        self.patch.start()

    def tearDown(self):
        self.patch.stop(); self.tmp.cleanup()

    def change(self, key, data, **rec):
        self.utoc.write_bytes(data)
        wardrobe.record_install(key, dict(dict(path=self.c["path"], utoc=self.c["utoc"], inplace=True,
                                               time=time.strftime("%Y-%m-%d %H:%M:%S")), **rec))

    def test_backup_is_taken_once_and_restore_goes_back_to_it(self):
        import originals
        bk = wardrobe.original_backup(self.c, log=lambda _: None)
        self.change("Cow", b"body physics toc", kind="dresscode", body_physics=True, backup=bk)
        self.assertEqual(wardrobe.original_backup(self.c, log=lambda _: None), bk)
        self.change("Cow (physics model)", b"model toc", kind="physics_model", backup=bk)
        self.assertEqual(wardrobe.original_backup(self.c, log=lambda _: None), bk)
        self.assertEqual(len(os.listdir(self.backups / originals.DIRNAME)), 1)
        self.assertEqual((pathlib.Path(bk) / "Content/Paks/WindowsNoEditor/CowEnd.utoc").read_bytes(), b"original toc")

        wardrobe.restore_costume(self.c, log=lambda _: None)
        self.assertEqual(self.utoc.read_bytes(), b"original toc")
        self.assertEqual(wardrobe.costume_records(self.c["utoc"]), {})

    def test_reapply_keeps_each_costumes_choice_and_maps_old_ids(self):
        self.change("Cow (physics model)", b"model toc", kind="physics_model", costume="Cow",
                    model_id="Builtin_AllCharactersHeavy", assignment_scope="character_default")
        physics = types.ModuleType("physics"); physics.model_candidates = lambda *a, **k: []
        with mock.patch.dict(sys.modules, {"physics": physics}), \
             mock.patch.object(wardrobe, "retrofit_candidates", return_value=[self.c]), \
             mock.patch.object(wardrobe, "apply_physics_model") as apply:
            done, failed = wardrobe.reapply_physics_models(log=lambda _: None)
        self.assertEqual((len(done), failed), (1, []))
        args, kwargs = apply.call_args
        self.assertEqual(args[0], "Builtin_BustStrong")
        self.assertEqual(kwargs["assignment_scope"], "character_default")
        self.assertTrue(kwargs["rebuild"])

    def test_body_physics_on_a_costume_with_a_model_puts_the_model_back(self):
        rec = dict(model_id="Builtin_BustStrong", model="Strong Bounce", assignment_scope="character_default")
        records = iter([rec, None])
        rf = types.ModuleType("retrofit"); rf.READY, rf.DONE = "ready", "done"; rf.retrofit = mock.Mock()
        c = dict(self.c, status="ready")
        with mock.patch.dict(sys.modules, {"retrofit": rf}), \
             mock.patch.object(wardrobe, "_physics_model_record", side_effect=lambda _c: next(records)), \
             mock.patch.object(wardrobe, "apply_physics_model") as apply, \
             mock.patch.object(wardrobe, "original_backup", return_value="bk"):
            wardrobe.retrofit(c, log=lambda _: None, cands=[c], regions=("hips",))
        self.assertEqual(rf.retrofit.call_count, 1)
        self.assertEqual([call.args[0] for call in apply.call_args_list], ["default", "Builtin_BustStrong"])
        self.assertEqual(apply.call_args.kwargs["assignment_scope"], "character_default")
        self.assertTrue(apply.call_args.kwargs["rebuild"])

    def test_physics_model_command_without_a_character(self):
        with mock.patch.object(wardrobe, "retrofit_candidates", return_value=[]):
            with self.assertRaises(wardrobe.WardrobeError):
                wardrobe.apply_physics_model_many("Builtin_BustStrong", (), None, False, log=lambda _: None)

    def test_backups_from_earlier_versions_fold_into_one(self):
        legacy = []
        for n, tag in enumerate(("before_physics_1", "before_physics_model_2")):
            d = self.backups / f"Cow_{tag}" / "Content" / "Paks" / "WindowsNoEditor"
            d.mkdir(parents=True)
            (d / "CowEnd.utoc").write_bytes(b"original toc" if n == 0 else b"body physics toc")
            (d / "CowEnd.ucas").write_bytes(b"original data")
            legacy.append(str(self.backups / f"Cow_{tag}"))
        self.change("Cow", b"body physics toc", kind="dresscode", body_physics=True, backup=legacy[0])
        time.sleep(1.1)
        self.change("Cow (physics model)", b"model toc", kind="physics_model", backup=legacy[1])

        wardrobe.clear_backups(log=lambda _: None)
        left = sorted(os.listdir(self.backups))
        self.assertEqual(left, ["Originals"])
        recs = wardrobe.costume_records(self.c["utoc"])
        self.assertEqual(len({r["backup"] for r in recs.values()}), 1)
        wardrobe.restore_costume(self.c, log=lambda _: None)
        self.assertEqual(self.utoc.read_bytes(), b"original toc")

    def test_an_updated_costume_with_no_changes_gets_a_fresh_backup(self):
        bk = wardrobe.original_backup(self.c, log=lambda _: None)
        self.utoc.write_bytes(b"new version of the mod")          # reinstalled by the mod manager
        bk2 = wardrobe.original_backup(self.c, log=lambda _: None)
        self.assertEqual(bk, bk2)
        self.assertEqual((pathlib.Path(bk2) / "Content/Paks/WindowsNoEditor/CowEnd.utoc").read_bytes(),
                         b"new version of the mod")

    def test_uninstalling_one_change_restores_the_original(self):
        bk = wardrobe.original_backup(self.c, log=lambda _: None)
        self.change("Cow", b"body physics toc", kind="dresscode", body_physics=True, backup=bk, label="Cow")
        wardrobe.uninstall("Cow", log=lambda _: None)
        self.assertEqual(self.utoc.read_bytes(), b"original toc")
        self.assertEqual(wardrobe.manifest(), {})


if __name__ == "__main__":
    unittest.main()


class YuffieRigTests(unittest.TestCase):
    def test_yuffie_is_eligible_for_its_own_physics(self):
        tifa_model = {"targets": ["/Game/Character/Player/PC0002_00_Tifa_Standard/Model/PC0002_00_BNM"]}
        self.assertIn("Yuffie", physics.CHARACTERS)
        self.assertTrue(wardrobe.physics_default("Yuffie"))
        self.assertTrue(wardrobe.physics_supported("Yuffie"))
        self.assertIn("Yuffie", wardrobe.bulk_repair_characters())
        self.assertTrue(physics.model_available_for_costume(tifa_model, {"character": "Yuffie"}))
        self.assertTrue(physics.model_available_for_costume(tifa_model, {"characters": ["Tifa", "Yuffie"]}))
        yuffie_model = {"targets": [
            "/Game/Character/Player/PC0005_00_Yuffie_Standard/Model/PC0005_00_BNM",
        ]}
        self.assertTrue(physics.model_available_for_costume(yuffie_model, {"character": "Yuffie"}))

    def test_yuffie_game_identifiers_remain_mappable(self):
        self.assertEqual(physics._character_id_from_name("Yuffie"), "PC0005")
        self.assertEqual(physics._character_id_from_name("Tifa"), "PC0002")

    def test_retrofit_recognizes_dedicated_yuffie_asset(self):
        head = b"..../Game/Character/Player/PC0005_00_Yuffie_Standard/Model/PC0005_00_BNM...."
        with mock.patch.object(retrofit, "_head", return_value=head), \
             mock.patch.object(retrofit, "_has_bulk", return_value=False):
            status, character, detail, _ = retrofit.mesh_status(None, 1, {"chunk": 0})
        self.assertEqual(status, retrofit.READY)
        self.assertEqual(character, "Yuffie")
        self.assertIn("physics can be added", detail)

    def test_yuffie_physics_reference_uses_its_dedicated_asset(self):
        yuffie = b"/Game/Character/Player/PC0005_00_Yuffie_Standard/Model/PC0005_00_BNM"
        self.assertEqual(physics.bnm_refs(yuffie), {
            yuffie.decode(): "PC0005_00_BNM",
        })

    def test_dropping_packages_keeps_the_checksum_table_aligned(self):
        writer = types.ModuleType("writer")
        class Toc:
            n = 4
            chunk_ids = [bytes([i]) + bytes(11) for i in range(4)]
        rows = b"".join(bytes([i]) * 33 for i in range(4))
        packages = {2: {"name": "/Game/Gone", "chunk": 2}}
        writer.build_metas_from = lambda toc, modified: rows
        with mock.patch.dict(sys.modules, {"writer": writer}):
            with physics._AlignedMetas(Toc(), packages, ["/Game/Gone"]):
                out = writer.build_metas_from(Toc(), {})
            self.assertEqual(writer.build_metas_from(Toc(), {}), rows)
        self.assertEqual(out, bytes([0]) * 33 + bytes([1]) * 33 + bytes([3]) * 33)

