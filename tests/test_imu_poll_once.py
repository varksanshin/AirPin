"""V0.3.4: ImuTracker.poll_once with a fake SDK (no DLL, no thread)."""
import ctypes
import math
import sys
import threading
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import airpin.imu_tracker as imu
from airpin.quaternion_tracking import rotation_matrix


class FakeSdk:
    """Emits IMU events: still for n_still samples, then yaw at `rate` rad/s."""
    def __init__(self, n_still=1600, rate=0.5, n_move=500):
        self.i = 0
        self.n_still, self.rate, self.n_move = n_still, rate, n_move

    def Rayneo_PollEvent(self, ctx, evt_ref, timeout):
        evt = ctypes.cast(evt_ref, ctypes.POINTER(imu.RAYNEO_Event)).contents
        if self.i == 3:          # one non-IMU event, like type=6 code=13 seen on hardware
            evt.type = 6
            evt.data.error.code = 13
            self.i += 1
            return 0
        if self.i >= self.n_still + self.n_move + 4:
            return -3            # timeout
        evt.type = imu.EVT_IMU
        s = evt.data.imu
        s.valid = 1
        s.tick = 1000 + 20 * self.i
        moving = self.i >= self.n_still + 4
        s.gyroRad[0], s.gyroRad[1], s.gyroRad[2] = 0.0, (self.rate if moving else 0.0), 0.0
        s.acc[0], s.acc[1], s.acc[2] = 0.0, 9.8, 0.0   # gravity along +Y as on the glasses
        self.i += 1
        return 0


class PollOnce(unittest.TestCase):
    def test_calibrates_then_integrates_yaw_without_thread(self):
        t = imu.ImuTracker()
        t.sdk = FakeSdk()
        t.ctx = ctypes.c_void_p(1)
        t._running = True
        t._threaded = False
        threads_before = threading.active_count()
        while t.poll_once(1):
            pass
        self.assertEqual(threading.active_count(), threads_before)
        self.assertTrue(t._bias_done)
        self.assertEqual(t.event_types[6], 1)
        self.assertEqual(t.poll_rc[-3], 1)
        # 500 moving samples, 2 ms apart (20 ticks at 10000 ticks/s), 0.5 rad/s
        # -> exactly 0.5 rad about +Y (validates the V0.2 clock fix /10000).
        R = rotation_matrix(t._q)
        yaw = math.atan2(R[0, 2], R[0, 0])
        self.assertAlmostEqual(yaw, 0.5, places=6)
        d = t.diagnostics()
        self.assertTrue(d["cal_done"])
        self.assertEqual(d["samples"], 2103)   # 2104 events - 1 non-IMU
        t.sdk = None    # avoid SDK cleanup on the fake

    def test_thread_alive_reflects_single_thread_mode(self):
        t = imu.ImuTracker()
        t._threaded = False
        t._running = True
        self.assertTrue(t.thread_alive)
        t._running = False
        self.assertFalse(t.thread_alive)


if __name__ == "__main__":
    unittest.main()
