"""V0.3.4 automated checks for quaternion maths (no hardware needed).
Run: py -m unittest discover -s tests -p "test_v*.py"   (or Tests-V034.bat)"""
import math
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from airpin.quaternion_tracking import multiply, conjugate, integrate, rotation_matrix, view_matrix

I = np.array([1., 0., 0., 0.])
X, Y, Z = np.eye(3)


def axis_angle(axis, angle):
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    return np.r_[math.cos(angle / 2), axis * math.sin(angle / 2)]


def rot(axis, angle):
    """Reference right-handed rotation matrix (Rodrigues)."""
    k = np.asarray(axis, float) / np.linalg.norm(axis)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(angle) * K + (1 - math.cos(angle)) * K @ K


def spin(q, omega, seconds, rate=500):
    dt = 1.0 / rate
    for _ in range(int(round(seconds * rate))):
        q = integrate(q, np.asarray(omega, float), dt)
    return q


def same_rotation(a, b, tol=1e-6):
    return min(np.abs(a - b).max(), np.abs(a + b).max()) < tol


class QuaternionAlgebra(unittest.TestCase):
    def test_identity_and_conjugate(self):
        q = axis_angle([1, 2, 3], 0.7)
        self.assertTrue(np.allclose(multiply(q, I), q))
        self.assertTrue(np.allclose(multiply(q, conjugate(q)), I))

    def test_matrix_matches_rodrigues(self):
        for axis in (X, Y, Z, [1, 1, 0], [0.3, -2, 1]):
            for a in (0.1, 1.0, -2.5):
                self.assertTrue(np.allclose(rotation_matrix(axis_angle(axis, a)), rot(axis, a)))

    def test_multiply_is_matrix_composition(self):
        a, b = axis_angle([1, 0, 1], .4), axis_angle([0, 1, -1], -1.1)
        self.assertTrue(np.allclose(rotation_matrix(multiply(a, b)),
                                    rotation_matrix(a) @ rotation_matrix(b)))

    def test_rotation_matrix_orthonormal(self):
        R = rotation_matrix(axis_angle([2, -1, .5], 2.0))
        self.assertTrue(np.allclose(R @ R.T, np.eye(3)))
        self.assertAlmostEqual(np.linalg.det(R), 1.0)


class GyroIntegration(unittest.TestCase):
    def test_zero_rate_keeps_orientation(self):
        q = axis_angle(Y, .3)
        self.assertTrue(np.allclose(integrate(q, np.zeros(3), .002), q))

    def test_constant_rate_matches_closed_form(self):
        for axis in (X, Y, Z, [1, 1, 0], [1, -1, 1]):
            omega = np.asarray(axis, float) / np.linalg.norm(axis) * 0.5
            q = spin(I, omega, 2.0)
            self.assertTrue(same_rotation(q, axis_angle(axis, 1.0)), axis)

    def test_body_frame_composition(self):
        # yaw 30 deg then pitch 20 deg about the *new* (body) X axis
        q = spin(spin(I, [0, math.radians(30), 0], 1.0), [math.radians(20), 0, 0], 1.0)
        expected = rot(Y, math.radians(30)) @ rot(X, math.radians(20))
        self.assertTrue(np.allclose(rotation_matrix(q), expected, atol=1e-6))

    def test_combined_rotations_return_to_origin(self):
        # Diagonal head motions, then exact reverse: must come back to start.
        moves = [[.6, .4, 0], [0, -.8, .3], [.2, .2, .2], [-.5, .1, -.4]]
        q = I
        for m in moves:
            q = spin(q, m, .7)
        for m in reversed(moves):
            q = spin(q, -np.asarray(m), .7)
        self.assertTrue(same_rotation(q, I, 1e-6))

    def test_closed_loop_square_is_not_identity_but_consistent(self):
        # yaw+, pitch+, yaw-, pitch- : a real rotation remains (non-commutative),
        # equal to the analytic product of the four rotations.
        a = math.radians(25)
        q = I
        R = np.eye(3)
        for axis, ang in ((Y, a), (X, a), (Y, -a), (X, -a)):
            q = spin(q, np.asarray(axis) * ang, 1.0)
            R = R @ rot(axis, ang)
        self.assertTrue(np.allclose(rotation_matrix(q), R, atol=1e-6))

    def test_stays_normalised_long_run(self):
        q = spin(I, [1.3, -0.7, 2.1], 20.0)
        self.assertAlmostEqual(float(np.linalg.norm(q)), 1.0, places=9)


class ViewMatrix(unittest.TestCase):
    def test_reference_gives_identity(self):
        q = axis_angle([1, 2, -1], .9)
        self.assertTrue(np.allclose(view_matrix(q, q), np.eye(4), atol=1e-6))

    def test_view_is_inverse_of_relative_pose(self):
        ref = axis_angle([0, 1, 0], .4)
        rel = axis_angle([1, 1, 0], .6)
        q = multiply(ref, rel)
        V = view_matrix(q, ref)
        self.assertTrue(np.allclose(V[:3, :3] @ rotation_matrix(rel), np.eye(3), atol=1e-6))
        self.assertTrue(np.allclose(V[3], [0, 0, 0, 1]))
        self.assertTrue(np.allclose(V[:3, 3], 0))

    def test_recenter_after_combined_motion(self):
        q = spin(I, [.4, .5, .1], 1.0)
        self.assertTrue(np.allclose(view_matrix(q, q.copy()), np.eye(4), atol=1e-6))

    def test_yaw_left_moves_screen_right(self):
        # Head turns left (+yaw about +Y, right-handed). A point straight ahead
        # (0,0,-3) must appear to the right (x>0) in camera space.
        q = axis_angle(Y, math.radians(20))
        p = view_matrix(q, I) @ np.array([0, 0, -3, 1.])
        self.assertGreater(p[0], 0)
        self.assertAlmostEqual(p[1], 0, places=6)

    def test_pitch_up_moves_screen_down(self):
        q = axis_angle(X, math.radians(15))
        p = view_matrix(q, I) @ np.array([0, 0, -3, 1.])
        self.assertLess(p[1], 0)

    def test_sign_flips_remain_rotations(self):
        q = axis_angle([1, 2, 3], 1.2)
        for ys in (1, -1):
            for ps in (1, -1):
                R = view_matrix(q, I, ys, ps)[:3, :3]
                self.assertTrue(np.allclose(R @ R.T, np.eye(3), atol=1e-6))
                self.assertAlmostEqual(np.linalg.det(R), 1.0, places=5)

    def test_yaw_sign_only_mirrors_yaw(self):
        q = axis_angle(Y, .3)
        a = view_matrix(q, I, -1, 1)
        b = view_matrix(axis_angle(Y, -.3), I)
        self.assertTrue(np.allclose(a, b, atol=1e-6))
        # pure pitch is unaffected by the yaw sign
        q = axis_angle(X, .3)
        self.assertTrue(np.allclose(view_matrix(q, I, -1, 1), view_matrix(q, I), atol=1e-6))

    def test_point_returns_after_round_trip(self):
        ref = I
        q = spin(I, [.3, .6, -.2], 1.0)
        q = spin(q, [-.3, -.6, .2], 1.0)
        p = view_matrix(q, ref) @ np.array([0, 0, -3, 1.])
        self.assertTrue(np.allclose(p, [0, 0, -3, 1], atol=1e-6))


if __name__ == "__main__":
    unittest.main()
