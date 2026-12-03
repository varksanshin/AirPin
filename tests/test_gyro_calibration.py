"""V0.3.4 calibration tests, including a replay of the real V0.1 recording."""
import csv
import gzip
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from airpin.gyro_calibration import GyroCalibrator

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "imu_v01_excerpt.csv.gz"


def load(phase):
    with gzip.open(FIXTURE, "rt") as f:
        return np.array([[float(r["gx"]), float(r["gy"]), float(r["gz"])]
                         for r in csv.DictReader(f) if r["phase"] == phase])


def feed(cal, samples):
    for i, g in enumerate(samples):
        if cal.add(g):
            return i + 1
    return None


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(1)

    def still(self, n, bias=(0.001, -0.002, 0.0005), noise=0.002):
        return np.asarray(bias) + self.rng.normal(0, noise, (n, 3))

    def test_completes_in_required_samples(self):
        cal = GyroCalibrator()
        self.assertEqual(feed(cal, self.still(3000)), 1500)
        self.assertTrue(np.allclose(cal.bias, [0.001, -0.002, 0.0005], atol=3e-4))
        self.assertEqual(cal.resets, 0)

    def test_isolated_spike_does_not_restart(self):
        data = self.still(3000)
        data[700] = [0.017, 0, 0]          # like the max seen in the V0.1 'still' phase
        cal = GyroCalibrator()
        self.assertEqual(feed(cal, data), 1501)
        self.assertEqual(cal.resets, 0)
        self.assertEqual(cal.spikes, 1)

    def test_motion_restarts_and_is_counted(self):
        data = self.still(4000)
        data[1000] = [0.3, 0, 0]
        cal = GyroCalibrator()
        self.assertEqual(feed(cal, data), 1001 + 1500)
        self.assertEqual(cal.motion_resets, 1)
        self.assertIn("motion", cal.last_reset_reason)

    def test_continuous_wearing_never_calibrates(self):
        cal = GyroCalibrator()
        self.assertIsNone(feed(cal, self.rng.normal(0, 0.2, (5000, 3))))
        self.assertGreater(cal.resets, 100)
        self.assertFalse(cal.done)

    def test_many_spikes_restart(self):
        data = self.still(3000)
        data[100:400:10] = [0.03, 0, 0]    # 30 spikes in 300 samples = 10 %
        cal = GyroCalibrator()
        feed(cal, data)
        self.assertGreaterEqual(cal.spike_resets, 1)

    def test_progress_and_snapshot(self):
        cal = GyroCalibrator()
        feed(cal, self.still(750))
        self.assertAlmostEqual(cal.progress, 0.5, places=2)
        snap = cal.snapshot()
        for key in ("cal_progress", "cal_resets", "gyro_mag", "bias", "cal_done"):
            self.assertIn(key, snap)

    def test_nan_is_ignored(self):
        data = self.still(2000)
        data[10] = [np.nan, 0, 0]
        cal = GyroCalibrator()
        self.assertIsNotNone(feed(cal, data))
        self.assertTrue(np.isfinite(cal.bias).all())


class RealRecording(unittest.TestCase):
    """Replays the V0.1 CSV recorded on the user's RayNeo Air 4 Pro."""

    def test_table_still_calibrates_within_3_5_seconds(self):
        cal = GyroCalibrator()
        n = feed(cal, load("calibration"))
        self.assertIsNotNone(n)
        self.assertLessEqual(n, 1750)
        self.assertLess(np.abs(cal.bias).max(), 0.002)

    def test_long_still_phase_calibrates(self):
        cal = GyroCalibrator()
        self.assertIsNotNone(feed(cal, load("still")))

    def test_head_motion_never_calibrates(self):
        cal = GyroCalibrator()
        self.assertIsNone(feed(cal, load("yaw")))
        self.assertGreater(cal.motion_resets, 0)


if __name__ == "__main__":
    unittest.main()
