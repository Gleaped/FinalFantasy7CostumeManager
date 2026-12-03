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


if __name__ == "__main__":
    unittest.main()
