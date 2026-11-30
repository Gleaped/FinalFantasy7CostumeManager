import pathlib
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

    def test_region_profiles_match_requested_balance(self):
        profiles = {r["key"]: r["fall"][0] for r in inject.REGIONS}
        self.assertLess(profiles["chest"], 0.85)
        self.assertLess(profiles["belly"], profiles["chest"])
        self.assertGreater(profiles["thighs"], 0.55)
        self.assertGreater(profiles["hips"], profiles["chest"])
        self.assertLessEqual(inject.W_TOTAL, 0.80)


if __name__ == "__main__":
    unittest.main()
