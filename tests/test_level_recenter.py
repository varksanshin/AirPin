"""V0.4.2: level recentre. Physical test 2026-12-03: side panels looked
oblique and shifted down-left because the recentre kept the head's 17 deg
downward pitch, which tilted the axis of the whole panel arc."""
import math
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from airpin.quaternion_tracking import (multiply, rotation_matrix, view_matrix, from_matrix,
                                        level_reference)
from airpin.panel_layout import PanelGeom

UP = np.array([0.0, 1.0, 0.0])


def axis_angle(axis, deg):
    axis = np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    h = math.radians(deg) / 2
    return np.concatenate([[math.cos(h)], math.sin(h) * axis])


def eye(view, world_vec):
    return view[:3, :3] @ np.asarray(world_vec, dtype=float)


def panel_dir_and_up(yaw_deg, elev_deg):
    """Same transform as the renderer: glRotatef(yaw, Y) then glRotatef(elev, X)."""
    r = rotation_matrix(axis_angle([0, 1, 0], yaw_deg)) @ rotation_matrix(axis_angle([1, 0, 0], elev_deg))
    return r @ [0, 0, -1.0], r @ [0, 1.0, 0]


def roll_deg(view, up_world):
    u = eye(view, up_world)
    return math.degrees(math.atan2(-u[0], u[1]))


class FromMatrix(unittest.TestCase):
    def test_roundtrip(self):
        rng = np.random.default_rng(1)
        for _ in range(200):
            q = rng.normal(size=4)
            q /= np.linalg.norm(q)
            back = from_matrix(rotation_matrix(q))
            self.assertTrue(np.allclose(back, q, atol=1e-9) or np.allclose(back, -q, atol=1e-9))


class LevelRecenter(unittest.TestCase):
    PITCH = -17.0          # measured in the user's log (looking down at the laptop)
    SIDE = 36.0            # side panel yaw with the default config

    def head(self, g_ref, turn_deg, pitch_deg, base=None):
        """Head pitched then turned about the REAL vertical g_ref."""
        base = base if base is not None else np.array([1.0, 0, 0, 0])
        right = rotation_matrix(base) @ [1.0, 0, 0]
        q = multiply(axis_angle(right, pitch_deg), base)
        return multiply(axis_angle(g_ref, turn_deg), q)

    def check_side_panels(self, g_ref, base=None):
        ref, elev = level_reference(self.head(g_ref, 0, self.PITCH, base), g_ref)
        self.assertAlmostEqual(math.degrees(elev), self.PITCH, places=6)
        for side in (self.SIDE, -self.SIDE):
            view = view_matrix(self.head(g_ref, side, self.PITCH, base), ref)
            d, up = panel_dir_and_up(side, math.degrees(elev))
            self.assertTrue(np.allclose(eye(view, d), [0, 0, -1], atol=1e-6), "panel not centred")
            self.assertAlmostEqual(roll_deg(view, up), 0.0, places=6)

    def test_side_panels_face_the_user_without_roll(self):
        self.check_side_panels(UP)

    def test_glasses_calibrated_tilted_on_desk(self):
        # calibration frame not level: the vertical is whatever gravity said
        g = rotation_matrix(axis_angle([1, 0, 0.3], 20)) @ UP
        base = from_matrix(rotation_matrix(axis_angle([1, 0, 0.3], 20)))
        self.check_side_panels(g, base)

    def test_old_full_recentre_was_oblique(self):
        """Documents the V0.4 bug: same head motion, reference = full pose."""
        ref = self.head(UP, 0, self.PITCH)
        view = view_matrix(self.head(UP, self.SIDE, self.PITCH), ref)
        _, up = panel_dir_and_up(self.SIDE, 0.0)
        self.assertGreater(abs(roll_deg(view, up)), 5.0)

    def test_combined_rotations_return_to_initial_view(self):
        q0 = self.head(UP, 0, self.PITCH)
        ref, _ = level_reference(q0, UP)
        v0 = view_matrix(q0, ref)
        q = q0
        steps = [([0, 1, 0], 36), ([1, 0, 0], 20), ([0, 0, 1], 15)]
        for axis, a in steps:                     # turn, nod, tilt (world axes)
            q = multiply(axis_angle(axis, a), q)
        for axis, a in reversed(steps):           # undo in reverse order
            q = multiply(axis_angle(axis, -a), q)
        self.assertTrue(np.allclose(view_matrix(q, ref), v0, atol=1e-9))

    def test_reference_is_level_even_with_head_roll(self):
        q = multiply(axis_angle([0, 0, -1], 8), self.head(UP, 10, self.PITCH))  # head rolled 8 deg
        ref, _ = level_reference(q, UP)
        self.assertTrue(np.allclose(rotation_matrix(ref) @ [0, 1, 0], UP, atol=1e-9))

    def test_looking_straight_down_keeps_pose(self):
        q = axis_angle([1, 0, 0], -90)
        ref, elev = level_reference(q, UP)
        self.assertTrue(np.allclose(ref, q))
        self.assertEqual(elev, 0.0)


class ArcElevation(unittest.TestCase):
    def test_offset_moves_panel_centre(self):
        g = PanelGeom("left", 36.0, 0.0, 3.0, 1.0, 0.5)
        g.pitch_offset_deg = -17.0
        x, y, z = g.center()
        self.assertAlmostEqual(math.degrees(math.asin(y / 3.0)), -17.0, places=6)


if __name__ == "__main__":
    unittest.main()
