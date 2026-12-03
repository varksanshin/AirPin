"""V0.3.5: gravity (tilt) correction. Reproduces the upward drift seen in the
V0.3.4 physical test (pitch -0.8 deg/s) and checks it is cancelled."""
import csv
import gzip
import math
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from airpin.quaternion_tracking import integrate, rotation_matrix, gravity_feedback

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "imu_v01_motion.csv.gz"
G = 9.79
UP = np.array([0.0, 1.0, 0.0])
KP, KI = 0.5, 0.05
DT = 0.002


def tilt_deg(q, g_ref, accel):
    """Angle between predicted and true gravity direction."""
    v = rotation_matrix(q).T @ g_ref
    a = accel / np.linalg.norm(accel)
    return math.degrees(math.acos(float(np.clip(v @ a, -1, 1))))


def run(gyro_fn, accel_fn, seconds, correct=True, ref=UP):
    q = np.array([1., 0, 0, 0])
    integral = np.zeros(3)
    for i in range(int(seconds / DT)):
        t = i * DT
        omega = gyro_fn(t)
        if correct:
            omega, integral, _ = gravity_feedback(q, accel_fn(t), ref, omega, DT, KP, KI, integral, G)
        q = integrate(q, omega, DT)
    return q, integral


class Drift(unittest.TestCase):
    BIAS = np.array([math.radians(-0.8), 0, 0])   # measured on 2026-12-03

    def test_without_correction_pitch_drifts(self):
        q, _ = run(lambda t: self.BIAS, lambda t: G * UP, 30, correct=False)
        self.assertGreater(tilt_deg(q, UP, G * UP), 20)

    def test_with_correction_pitch_stays_level(self):
        q, integral = run(lambda t: self.BIAS, lambda t: G * UP, 60)
        self.assertLess(tilt_deg(q, UP, G * UP), 0.2)
        # the bias is learned (integral compensates it)
        self.assertAlmostEqual(integral[0], -self.BIAS[0], places=3)

    def test_roll_bias_also_corrected(self):
        bias = np.array([0, 0, 0.01])
        q, _ = run(lambda t: bias, lambda t: G * UP, 60)
        self.assertLess(tilt_deg(q, UP, G * UP), 0.2)

    def test_yaw_is_not_touched(self):
        # Pure yaw at 0.5 rad/s with gravity along the yaw axis: the correction
        # must not change the integrated yaw at all.
        w = np.array([0, 0.5, 0])
        q, integral = run(lambda t: w, lambda t: G * UP, 2.0)
        R = rotation_matrix(q)
        self.assertAlmostEqual(math.atan2(R[0, 2], R[0, 0]), 1.0, places=6)
        self.assertTrue(np.allclose(integral, 0))

    def test_linear_acceleration_is_ignored(self):
        q = np.array([1., 0, 0, 0])
        omega, integral, err = gravity_feedback(q, np.array([8., 9.79, 0]), UP, np.zeros(3), DT,
                                                KP, KI, np.zeros(3), G)
        self.assertIsNone(err)
        self.assertTrue(np.allclose(omega, 0))

    def test_tilted_head_with_bias_converges_to_true_tilt(self):
        # Head pitched 20 deg (constant), gyro reads only the bias.
        a = math.radians(20)
        true_accel = G * np.array([0, math.cos(a), -math.sin(a)])  # up seen from a head pitched +20 deg
        # start already at the true orientation
        q0 = np.array([math.cos(a / 2), math.sin(a / 2), 0, 0])
        self.assertLess(tilt_deg(q0, UP, true_accel), 1e-6)
        q, integral = q0, np.zeros(3)
        for _ in range(int(60 / DT)):
            omega, integral, _ = gravity_feedback(q, true_accel, UP, self.BIAS, DT, KP, KI, integral, G)
            q = integrate(q, omega, DT)
        self.assertLess(tilt_deg(q, UP, true_accel), 0.2)


class RealMotion(unittest.TestCase):
    """Replay of the real pitch/roll/yaw recordings with an injected bias."""

    def load(self):
        with gzip.open(FIXTURE, "rt") as f:
            return list(csv.DictReader(f))

    def test_real_motion_with_bias(self):
        rows = self.load()
        bias = np.array([math.radians(-0.8), 0, 0])
        results = {}
        for correct in (False, True):
            q = np.array([1., 0, 0, 0]); integral = np.zeros(3)
            a0 = np.array([float(rows[0][k]) for k in ("ax", "ay", "az")])
            ref = a0 / np.linalg.norm(a0)
            last = int(rows[0]["tick"]); errs = []
            for i, r in enumerate(rows[1:]):
                tick = int(r["tick"]); dt = ((tick - last) & 0xffffffff) / 10000.0; last = tick
                if not 0 < dt < 0.1:
                    continue
                g = np.array([float(r[k]) for k in ("gx", "gy", "gz")]) + bias
                acc = np.array([float(r[k]) for k in ("ax", "ay", "az")])
                if correct:
                    g, integral, _ = gravity_feedback(q, acc, ref, g, dt, KP, KI, integral, np.linalg.norm(a0))
                q = integrate(q, g, dt)
                if i % 25 == 0:
                    errs.append(tilt_deg(q, ref, acc))
            results[correct] = (np.median(errs[-200:]), max(errs))
        # without correction the injected bias accumulates (> 10 deg at the end)
        self.assertGreater(results[False][0], 10)
        # with correction the tilt stays close to the accelerometer truth
        self.assertLess(results[True][0], 2.0)






def heading_deg(q):
    f = rotation_matrix(q) @ np.array([0.0, 0.0, -1.0])
    return math.degrees(math.atan2(-f[0], -f[2]))


def pitched(deg):
    """Quaternion of the head pitched by deg about body X."""
    h = math.radians(deg) / 2
    return np.array([math.cos(h), math.sin(h), 0.0, 0.0])


class YawDrift(unittest.TestCase):
    """V0.4.2: screens slid left at 0.2-0.3 deg/s (physical test 2026-12-03).
    The learned bias had a component along the vertical, invisible to gravity."""
    LOGGED_INTEGRAL = np.array([-0.0020, 0.0035, 0.0013])   # STAT t=100-140 s

    def hold(self, q, integral, seconds=60):
        accel = G * (rotation_matrix(q).T @ UP)              # true gravity, head still
        h0 = heading_deg(q)
        for _ in range(int(seconds / DT)):
            omega, integral, _ = gravity_feedback(q, accel, UP, np.zeros(3), DT, KP, KI, integral, G)
            q = integrate(q, omega, DT)
        return heading_deg(q) - h0, q, integral

    def test_logged_state_no_longer_drifts(self):
        drift, q, integral = self.hold(pitched(-17), self.LOGGED_INTEGRAL.copy())
        self.assertLess(abs(drift), 0.5)                     # was ~12 deg in 60 s
        up_body = rotation_matrix(q).T @ UP
        self.assertAlmostEqual(float(integral @ up_body), 0.0, places=6)

    def test_horizontal_bias_still_learned_when_pitched(self):
        # A real pitch-axis gyro bias (horizontal) must still be compensated.
        bias = np.array([math.radians(-0.8), 0, 0])
        q = pitched(-17)
        integral = np.zeros(3)
        for _ in range(int(60 / DT)):
            omega, integral, _ = gravity_feedback(q, G * (rotation_matrix(pitched(-17)).T @ UP), UP,
                                                  bias.copy(), DT, KP, KI, integral, G)
            q = integrate(q, omega, DT)
        self.assertLess(tilt_deg(q, UP, G * (rotation_matrix(pitched(-17)).T @ UP)), 0.2)
        self.assertAlmostEqual(integral[0], -bias[0], places=3)

    def test_skipped_samples_do_not_keep_vertical_bias(self):
        q = pitched(-17)
        omega, integral, err = gravity_feedback(q, np.zeros(3), UP, np.zeros(3), DT, KP, KI,
                                                self.LOGGED_INTEGRAL.copy(), G)
        self.assertIsNone(err)
        self.assertAlmostEqual(float(integral @ (rotation_matrix(q).T @ UP)), 0.0, places=9)


if __name__ == "__main__":
    unittest.main()
