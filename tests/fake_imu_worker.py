"""Fake imu_worker used by test_isolated_ipc (no SDK)."""
import json
import sys
import threading
import time

mode = sys.argv[1]
stop = threading.Event()
threading.Thread(target=lambda: (sys.stdin.readline(), stop.set()), daemon=True).start()


def stat(**kw):
    base = {"samples": 0, "rate_hz": 0, "cal_progress": 0, "cal_done": False, "cal_resets": 0,
            "cal_motion_resets": 0, "cal_spike_resets": 0, "gyro_mag": 0, "gyro_mag_max": 0,
            "poll_rc": {"1": 500}, "event_types": {}, "sdk_results": {"Rayneo_Start": [0, ""]}}
    base.update(kw)
    print("STAT " + json.dumps(base), flush=True)


if mode == "ok":
    print("IMU: keep glasses stationary for 3 seconds to calibrate.", flush=True)
    stat(samples=1000, rate_hz=497.0, cal_progress=0.6)
    print("POSE garbage", flush=True)
    print("POSE 2,0,0,0", flush=True)          # not normalised on purpose
    while not stop.wait(0.01):
        print("POSE 0.7071067811865476,0,0.7071067811865476,0", flush=True)
    print("bye", flush=True)
elif mode == "crash":
    stat(samples=0)
    print("WORKER ERROR: SDK start failed", flush=True)
    sys.exit(2)
elif mode == "nodata":
    print("é accent and � replacement", flush=True)
    while not stop.wait(0.05):
        stat(samples=0, uptime=1)
elif mode == "moving":
    while not stop.wait(0.05):
        stat(samples=5000, rate_hz=497.0, cal_progress=0.01, cal_resets=40, cal_motion_resets=40, gyro_mag_max=0.4)
elif mode == "hang":
    while True:            # ignores stop request
        time.sleep(1)
