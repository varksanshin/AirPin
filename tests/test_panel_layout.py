"""V0.4 panel arc geometry."""
import math
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from airpin.panel_layout import layout, visible
from airpin.workspace import plan_layout

PANELS = [{"screen": "left", "yaw_deg": None}, {"screen": "center", "yaw_deg": 0.0},
          {"screen": "right", "yaw_deg": None}]
ASPECTS = {"left": 9 / 16, "center": 9 / 16, "right": 9 / 16}


class Arc(unittest.TestCase):
    def test_side_panels_are_symmetric_and_do_not_overlap(self):
        g = {p.screen: p for p in layout(PANELS, 46.0, ASPECTS, gap_deg=2.0)}
        self.assertAlmostEqual(g["left"].yaw_deg, -g["right"].yaw_deg)
        self.assertGreater(g["left"].yaw_deg, 0)            # positive yaw = left
        gap = g["left"].yaw_deg - g["left"].half_angle_deg - g["center"].half_angle_deg
        self.assertAlmostEqual(gap, 2.0, places=6)

    def test_left_panel_center_is_on_the_left(self):
        g = {p.screen: p for p in layout(PANELS, 46.0, ASPECTS)}
        self.assertLess(g["left"].center()[0], 0)
        self.assertGreater(g["right"].center()[0], 0)
        self.assertAlmostEqual(np.linalg.norm(g["right"].center()), 3.0)

    def test_zoom_widens_the_arc(self):
        a = {p.screen: p for p in layout(PANELS, 46.0, ASPECTS, zoom=1.0)}
        b = {p.screen: p for p in layout(PANELS, 46.0, ASPECTS, zoom=1.5)}
        self.assertGreater(b["right"].half_w, a["right"].half_w)
        self.assertLess(b["right"].yaw_deg, a["right"].yaw_deg)

    def test_explicit_yaw_and_pitch_kept(self):
        panels = [dict(PANELS[1]), {"screen": "right", "yaw_deg": -50.0, "pitch_deg": 10.0, "distance": 2.0}]
        g = {p.screen: p for p in layout(panels, 46.0, ASPECTS)}
        self.assertEqual(g["right"].yaw_deg, -50.0)
        self.assertGreater(g["right"].center()[1], 0)

    def test_visibility(self):
        g = {p.screen: p for p in layout(PANELS, 46.0, ASPECTS)}
        fwd = (0, 0, -1)
        self.assertTrue(visible(g["center"], fwd, 46.0))
        behind = (0, 0, 1)
        self.assertFalse(visible(g["center"], behind, 46.0))
        # looking far right: the left panel is out of view
        a = math.radians(-60)
        right = (-math.sin(a), 0, -math.cos(a))
        self.assertTrue(visible(g["right"], right, 46.0))
        self.assertFalse(visible(g["left"], right, 46.0))


class WindowsLayout(unittest.TestCase):
    def test_plan(self):
        pos = plan_layout((1920, 1080), (1920, 1080), (2560, 1440), (1920, 1080))
        self.assertEqual(pos, {"center": (0, 0), "left": (-1920, 0), "right": (1920, 0), "glasses": (4480, 0)})

    def test_plan_without_glasses(self):
        self.assertNotIn("glasses", plan_layout((1920, 1080), (1920, 1080), (1920, 1080), None))


if __name__ == "__main__":
    unittest.main()
