import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py"))
import stability


def costume(tmp, **kw):
    utoc = Path(tmp) / "mod.utoc"
    for ext, size in ((".utoc", 128), (".ucas", 64), (".pak", 16)):
        utoc.with_suffix(ext).write_bytes(b"x" * size)
    base = dict(kind="replacer", label="Mod", path=tmp, utoc=str(utoc), format="1.005", status="ready", enabled=True)
    base.update(kw)
    return base


def codes(findings):
    return {f["code"] for f in findings}


class StabilityTests(unittest.TestCase):
    def test_clean_costume_has_no_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(stability.check(costume(tmp)), [])

    def test_old_format_is_a_crash_risk(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = stability.check(costume(tmp, format="1.004"))
            self.assertEqual(stability.worst(f), stability.CRASH)
            self.assertIn("format-1.004", codes(f))

    def test_missing_ucas_and_pak(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = costume(tmp)
            Path(c["utoc"]).with_suffix(".ucas").unlink()
            Path(c["utoc"]).with_suffix(".pak").unlink()
            f = codes(stability.check(c))
            self.assertIn("missing-ucas", f)
            self.assertIn("missing-pak", f)

    def test_missing_physics_container_and_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = costume(tmp, physics_refs=["/Game/WardrobeVII/Physics/PC0002_00_BNM",
                                           "/Game/WardrobeVII/PhysicsModels/Gone_1/PC0002_00_BNM"])
            f = codes(stability.check(c, dict(container_status="missing", models_dir=tmp)))
            self.assertIn("physics-container", f)
            self.assertIn("physics-model-missing", f)

    def test_weapon_with_body_physics(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = costume(tmp, status="retrofitted", models=["/Game/Character/Weapon/WE0003_10/Model/WE0003_10"],
                        physics_refs=["/Game/WardrobeVII/Physics/PC0003_00_BNM"])
            self.assertIn("weapon-body-physics", codes(stability.check(c, dict(container_status="ok"))))

    def test_conversion_on_outdated_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = costume(tmp, kind="dresscode", made=True, character="Tifa")
            Path(tmp, "Mod.uplugin").write_text("{}")
            self.assertIn("old-template", codes(stability.check(c, dict(templates_old=["Tifa"]))))

    def test_conflicts_and_shared_assets_are_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = costume(tmp, label="A", assets=["/Game/Character/Player/PC0002_00/Texture/T"], conflicts=["B"])
            b = dict(a, label="B", conflicts=["A"])
            c = dict(a, label="C", conflicts=[])
            stability.mark_shared_assets([a, b, c])
            self.assertEqual(c["shared_assets"], ["A", "B"])
            self.assertEqual(stability.worst(stability.check(c)), stability.WARN)
            self.assertIn("conflict", codes(stability.check(a)))

    def test_block_range(self):
        class Toc:
            blocks = [(0, 10, 10, 0), (10, 20, 20, 1)]
        self.assertTrue(stability.container_blocks_ok(Toc, 30))
        self.assertFalse(stability.container_blocks_ok(Toc, 29))

    def test_loader_core_pattern(self):
        self.assertTrue(stability.LOADER_CORE.search("/Game/Mods/FF7RML/Core/BP_Loader"))
        self.assertFalse(stability.LOADER_CORE.search("/Game/Mods/MyOutfit/PDA_ModData_Character"))


if __name__ == "__main__":
    unittest.main()
