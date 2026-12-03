"""Run the native RayNeo SDK in a process separate from SDL/OpenGL."""
import sys
import time
import threading
from airpin.imu_tracker import ImuTracker

def main():
    stop=threading.Event()
    def read_stop():
        sys.stdin.readline()
        stop.set()
    threading.Thread(target=read_stop,daemon=True).start()
    tracker=ImuTracker()
    try:
        tracker.start()
        deadline=time.monotonic()+30
        while not stop.is_set() and tracker.connected and not tracker._bias_done:
            if time.monotonic()>deadline:
                raise RuntimeError("IMU calibration timeout")
            stop.wait(.02)
        while not stop.is_set() and tracker.connected:
            with tracker._lock:
                q=tracker._q.copy()
            print("POSE "+",".join(str(float(x)) for x in q),flush=True)
            stop.wait(1/120)
    finally:
        tracker.stop()

if __name__=="__main__":
    main()
