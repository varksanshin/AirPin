"""V0.3.5 stabiliser: less shaking when still, little lag when moving."""
import math
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from airpin.stabilizer import QuaternionOneEuro, angle_between, slerp

RATE = 120.0


def yaw_q(a):
    return np.array([math.cos(a / 2), 0, math.sin(a / 2), 0])


def noisy(q, rng, sigma_deg):
    axis = rng.normal(size=3)
    axis /= np.linalg.norm(axis)
    a = math.radians(rng.normal(0, sigma_deg))
    d = np.r_[math.cos(a / 2), axis * math.sin(a / 2)]
    w1, x1, y1, z1 = q
    w2, x2, y2, z2 = d
    return np.array([w1*w2-x1*x2-y1*y2-z1*z2, w1*x2+x1*w2+y1*z2-z1*y2,
                     w1*y2-x1*z2+y1*w2+z1*x2, w1*z2+x1*y2-y1*x2+z1*w2])


class Stabilizer(unittest.TestCase):
    def test_slerp_endpoints(self):
        a, b = yaw_q(0), yaw_q(1.0)
        self.assertTrue(np.allclose(slerp(a, b, 0), a))
        self.assertTrue(np.allclose(slerp(a, b, 1), b))
        self.assertAlmostEqual(angle_between(slerp(a, b, .5), a), .5, places=6)

    def test_still_head_tremor_is_reduced_5x(self):
        rng = np.random.default_rng(0)
        f = QuaternionOneEuro()
        base = yaw_q(0.2)
        raw_steps, out_steps, prev_r, prev_o = [], [], None, None
        for i in range(int(10 * RATE)):
            r = noisy(base, rng, 0.08)             # 0.08 deg tremor, typical
            o = f.update(r, i / RATE)
            if prev_r is not None and i > RATE:
                raw_steps.append(angle_between(prev_r, r))
                out_steps.append(angle_between(prev_o, o))
            prev_r, prev_o = r, o.copy()
        ratio = np.median(raw_steps) / np.median(out_steps)
        self.assertGreater(ratio, 5, ratio)
        # and it does not drift away from the true orientation
        self.assertLess(math.degrees(angle_between(f.q, base)), 0.1)

    def test_turning_head_lag_is_small(self):
        f = QuaternionOneEuro()
        speed = math.radians(60)                   # normal head turn, 60 deg/s
        for i in range(int(2 * RATE)):
            t = i / RATE
            f.update(yaw_q(speed * t), t)
        lag_deg = math.degrees(angle_between(f.q, yaw_q(speed * (2 * RATE - 1) / RATE)))
        self.assertLess(lag_deg, 1.0, lag_deg)     # < 17 ms of lag at 60 deg/s

    def test_stop_settles_quickly(self):
        f = QuaternionOneEuro()
        speed = math.radians(90)
        t = 0
        for i in range(int(RATE)):
            t = i / RATE
            f.update(yaw_q(speed * t), t)
        target = yaw_q(speed * t)
        for k in range(1, int(0.5 * RATE)):
            f.update(target, t + k / RATE)
        self.assertLess(math.degrees(angle_between(f.q, target)), 0.1)

    def test_gap_resets(self):
        f = QuaternionOneEuro()
        f.update(yaw_q(0), 0)
        out = f.update(yaw_q(1.0), 1.0)
        self.assertTrue(np.allclose(out, yaw_q(1.0)))


if __name__ == "__main__":
    unittest.main()
