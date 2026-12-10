"""bonamik.tune on an unversioned (Rebirth-cooked) Bonamik package, built here byte by byte."""
import json, os, struct, sys, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(os.path.dirname(HERE), "py")
sys.path.insert(0, PY)
import bonamik  # noqa: E402

SCHEMA = json.load(open(os.path.join(PY, "bnm_schema.json"), encoding="utf-8"))


def idx(struct_name, field):
    return next(i for i, n, _t, _m in SCHEMA[struct_name] if n == field)


def header(indices):
    """Fragment header for the given present property indices (no zero mask)."""
    runs, prev = [], -1
    for i in sorted(indices):
        if runs and i == prev + 1: runs[-1][1] += 1
        else: runs.append([i - (prev + 1), 1])
        prev = i
    out = b""
    for k, (skip, num) in enumerate(runs):
        out += struct.pack("<H", skip | ((k == len(runs) - 1) << 8) | (num << 9))
    return out


def fstr(s):
    b = s.encode() + b"\0"
    return struct.pack("<i", len(b)) + b


def body(name, bounce, force):
    B = "SQEX_BonamikBodyDesc"
    fields = sorted([(idx(B, "mName"), fstr(name)), (idx(B, "m_Bounciness"), struct.pack("<f", bounce)),
                     (idx(B, "mActorFictitiousForce"), struct.pack("<f", force))])
    return header([i for i, _ in fields]) + b"".join(v for _, v in fields)


def cone(a, b, limit_z):
    C = "SQEX_BonamikConeLinkDesc"
    fields = sorted([(idx(C, "mLimitZ"), struct.pack("<f", limit_z)), (idx(C, "mA"), fstr(a)), (idx(C, "mB"), fstr(b))])
    return header([i for i, _ in fields]) + b"".join(v for _, v in fields)


def package():
    A = "SQEX_BonamikAsset"
    bodies = [body("Bdy_R_Breast_b_Phy_0_1", 0.3, 0.5), body("Bdy_Hair_Phy_0_1", 0.3, 0.5), body("Bdy_R_Breast_b_Phy_0_1_x", 0.0, 0.5)]
    cones = [cone("Bdy_R_Breast_a_Phy_0_1", "Bdy_R_Breast_b_Phy_0_1", 10.0), cone("Bdy_Hair_a", "Bdy_Hair_b", 10.0)]
    data = (header([idx(A, "mBodies"), idx(A, "mCones")]) + struct.pack("<i", len(bodies)) + b"".join(bodies)
            + struct.pack("<i", len(cones)) + b"".join(cones))
    return b"PKGHEAD!" + data


def v2_body():
    B = "SQEX_BonamikBodyDesc_v2"
    fields = sorted([
        (idx(B, "m_JointName"), fstr("L_Breast_b_Phy")),
        (idx(B, "m_ParentBodyName"), fstr("L_Breast_a_Phy")),
        (idx(B, "m_IsKinematic"), b"\0"),
        (idx(B, "m_Damping"), struct.pack("<f", 3.0)),
        (idx(B, "m_Bounciness"), struct.pack("<f", 0.0)),
    ])
    return header([i for i, _ in fields]) + b"".join(v for _, v in fields)


def v2_link():
    L = "SQEX_BonamikLinkDesc_v2"
    fields = sorted([
        (idx(L, "m_ParentBodyName"), fstr("L_Breast_a_Phy")),
        (idx(L, "m_ChildBodyName"), fstr("L_Breast_b_Phy")),
        (idx(L, "m_LimitY"), struct.pack("<f", 5.0)),
        (idx(L, "m_LimitZ"), struct.pack("<f", 5.0)),
    ])
    return header([i for i, _ in fields]) + b"".join(v for _, v in fields)


def v2_package():
    A = "SQEX_BonamikAsset_v2"
    scene = header([idx("SQEX_BonamikSceneManagerDesc_v2", "m_LSScoeff_tran"),
                    idx("SQEX_BonamikSceneManagerDesc_v2", "m_LSScoeff_rot"),
                    idx("SQEX_BonamikSceneManagerDesc_v2", "m_RootName")])
    scene += struct.pack("<ff", 1.0, 1.0) + fstr("root")
    data = (
        header([idx(A, "m_VersionNo"), idx(A, "m_SceneManager"),
                idx(A, "m_Bodies"), idx(A, "m_Links")])
        + struct.pack("<I", 2) + scene
        + struct.pack("<i", 1) + v2_body()
        + struct.pack("<i", 1) + v2_link()
    )
    return b"PKGHEAD!" + data


class FakeZen:
    pkg_flags = bonamik._UNVERSIONED

    def __init__(self, raw):
        self.exports = [{"size": len(raw) - 8}]

    def export_data_start(self):
        return 8


class UnversionedTuneTests(unittest.TestCase):
    def setUp(self):
        bonamik._SCHEMA = None
        p = mock.patch.object(bonamik, "_zen", return_value=mock.Mock(ZenPackage=FakeZen))
        p.start(); self.addCleanup(p.stop)

    def read(self, raw):
        asset = bonamik._unv_assets(raw, FakeZen(raw))[0]
        bodies = {b["mName"][2]: b for b in asset["mBodies"][2]}
        cones = {c["mB"][2]: c for c in asset["mCones"][2]}
        return bodies, cones

    def test_selected_dynamic_bodies_and_their_cones_are_edited(self):
        raw = package()
        out = bonamik.tune(raw, {"mActorFictitiousForce": {"scale": 0.5}, "m_Bounciness": {"scale": 2.0, "max": 0.5}},
                           select=r"Breast_b_Phy_0_1$", cones={"mLimitZ": {"scale": 0.7}})
        self.assertEqual(len(out), len(raw))
        bodies, cones = self.read(out)
        self.assertAlmostEqual(bodies["Bdy_R_Breast_b_Phy_0_1"]["mActorFictitiousForce"][2], 0.25)
        self.assertAlmostEqual(bodies["Bdy_R_Breast_b_Phy_0_1"]["m_Bounciness"][2], 0.5)
        self.assertAlmostEqual(bodies["Bdy_Hair_Phy_0_1"]["mActorFictitiousForce"][2], 0.5)       # not selected
        self.assertAlmostEqual(bodies["Bdy_R_Breast_b_Phy_0_1_x"]["mActorFictitiousForce"][2], 0.5)  # not selected
        self.assertAlmostEqual(cones["Bdy_R_Breast_b_Phy_0_1"]["mLimitZ"][2], 7.0, places=5)
        self.assertAlmostEqual(cones["Bdy_Hair_b"]["mLimitZ"][2], 10.0)

    def test_no_match_is_an_error(self):
        with self.assertRaises(RuntimeError):
            bonamik.tune(package(), {"m_Mass": {"scale": 2.0}}, select="Breast")

    def test_v2_export_tunes_dynamic_body_and_link_even_when_bounciness_is_zero(self):
        class FakeV2Zen(FakeZen):
            def __init__(self, raw):
                super().__init__(raw)
                self.exports[0]["name"] = "SQEX_BonamikAsset_v2_1"

        with mock.patch.object(bonamik, "_zen", return_value=mock.Mock(ZenPackage=FakeV2Zen)):
            raw = v2_package()
            out = bonamik.tune(
                raw, {"m_Damping": {"scale": 1.1}}, select="Breast",
                cones={"mLimitY": {"scale": 0.5}},
            )
            asset = bonamik._unv_assets(out, FakeV2Zen(out))[0]
            shape = bonamik._shape(out)
            dumped = bonamik.dump(out)[0]

        body = asset["m_Bodies"][2][0]
        link = asset["m_Links"][2][0]
        self.assertAlmostEqual(body["m_Damping"][2], 3.3, places=5)
        self.assertEqual(body["m_Bounciness"][2], 0.0)
        self.assertAlmostEqual(link["m_LimitY"][2], 2.5)
        self.assertEqual(shape, [(1, 1)])
        self.assertEqual(dumped["m_Bodies"][0]["m_Damping"], body["m_Damping"][2])


if __name__ == "__main__":
    unittest.main()
