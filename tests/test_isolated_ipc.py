"""V0.3.4 tests of the parent <-> IMU worker pipe, using fake workers."""
import sys
import time
import unittest
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from airpin.isolated_tracker import IsolatedTracker, parse_pose

FAKE = str(Path(__file__).resolve().parent / "fake_imu_worker.py")


def make(mode):
    lines = []
    t = IsolatedTracker(command=[sys.executable, "-u", FAKE, mode], log=lines.append)
    t.lines = lines
    return t


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class ParsePose(unittest.TestCase):
    def test_parse(self):
        self.assertTrue(np.allclose(parse_pose("2,0,0,0"), [1, 0, 0, 0]))
        self.assertIsNone(parse_pose("1,2,3"))
        self.assertIsNone(parse_pose("nan,0,0,0"))
        self.assertIsNone(parse_pose("0,0,0,0"))
        self.assertIsNone(parse_pose("abc"))


class Pipe(unittest.TestCase):
    def test_ok_worker_streams_poses(self):
        t = make("ok")
        t.start()
        try:
            self.assertTrue(t.ready.wait(5))
            self.assertTrue(wait_for(lambda: t.pose_count > 20))
            self.assertGreaterEqual(t.bad_lines, 1)
            self.assertEqual(t.get_status()["samples"], 1000)
            # reference = first valid pose (identity), current = 90 deg yaw
            self.assertFalse(np.allclose(t.get_view_matrix(), np.eye(4)))
            t.recenter()
            self.assertTrue(np.allclose(t.get_view_matrix(), np.eye(4), atol=1e-6))
        finally:
            t.stop()
        self.assertEqual(t.exit_code, 0)
        self.assertTrue(any("bye" in l for l in t.lines))

    def test_crash_reports_exit_code_and_reason(self):
        t = make("crash")
        t.start()
        self.assertTrue(wait_for(lambda: not t.connected))
        t.reader.join(3)
        msg = t.diagnose_failure()
        self.assertIn("code 2", msg)
        self.assertIn("SDK start failed", msg)
        self.assertFalse(t.ready.is_set())
        t.stop()

    def test_no_data_is_diagnosed(self):
        t = make("nodata")
        t.start()
        try:
            self.assertTrue(wait_for(lambda: t.get_status() != {}))
            msg = t.diagnose_failure()
            self.assertIn("AUCUN echantillon", msg)
            self.assertTrue(t.connected)
            self.assertIsNone(t.reader_error)     # non-ASCII output must not kill the reader
        finally:
            t.stop()

    def test_motion_is_diagnosed(self):
        t = make("moving")
        t.start()
        try:
            self.assertTrue(wait_for(lambda: t.get_status() != {}))
            self.assertIn("calibration incomplete", t.diagnose_failure())
            self.assertIn("resets=40", t.describe())
        finally:
            t.stop()

    def test_hung_worker_is_killed(self):
        t = make("hang")
        t.start()
        start = time.monotonic()
        t.stop()
        self.assertFalse(t.connected)
        self.assertLess(time.monotonic() - start, 15)


if __name__ == "__main__":
    unittest.main()
