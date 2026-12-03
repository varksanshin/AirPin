"""Run the native RayNeo SDK in a process separate from SDL/OpenGL (V0.3.4).

Protocol on stdout (one line per message, UTF-8):
  POSE w,x,y,z          calibrated orientation quaternion (~120 Hz)
  STAT {json}           diagnostics snapshot (2 Hz, see ImuTracker.diagnostics)
  anything else         free text, forwarded to the parent log
stdin: any line or EOF -> clean shutdown (EOF also covers a dead parent).

The process is strictly single-threaded: the RayNeo SDK crashed (access
violation / 0xC0000008) whenever another Python thread waited on a lock while
Rayneo_PollEvent ran. See ImuTracker.start(threaded=False).

Exit codes: see EXIT_* below.
Standalone test (no OpenGL): py imu_worker.py --console [--seconds N]
"""
import ctypes
import faulthandler
import json
import os
import sys
import time
import threading
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_SDK_START = 2
EXIT_DETACHED = 3
EXIT_THREAD_DIED = 4
EXIT_LOCKED = 5
EXIT_NO_DATA = 6

STAT_PERIOD = 0.5
POSE_PERIOD = 1 / 120


class Tee:
    """Duplicate everything written to stdout into the persistent log file."""
    def __init__(self, stream, path):
        self.stream = stream
        self.file = open(path, "a", encoding="utf-8", buffering=1)
        self.lock = threading.Lock()

    def write(self, text):
        with self.lock:
            try:
                self.stream.write(text)
            except Exception:
                pass
            if not text.startswith("POSE "):
                try:
                    self.file.write(text)
                except Exception:
                    pass
        return len(text)

    def flush(self):
        with self.lock:
            for s in (self.stream, self.file):
                try:
                    s.flush()
                except Exception:
                    pass


def acquire_lock(log_dir):
    """Refuse to run twice: two processes cannot claim the same USB interface."""
    import msvcrt
    path = log_dir / "imu_worker.lock"
    handle = open(path, "a+")
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.seek(0)
        other = handle.read().strip()
        handle.close()
        return None, other
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    return handle, None


class StdinWatcher:
    """Non-blocking detection of a stop request / dead parent, WITHOUT a thread.

    The worker must stay single-threaded: see ImuTracker.start(threaded=False).
    """
    def __init__(self, enabled):
        self.handle = None
        if not enabled:
            return
        import msvcrt
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.peek = k32.PeekNamedPipe
        self.peek.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                              ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        self.peek.restype = wintypes.BOOL
        self.avail = wintypes.DWORD()
        try:
            self.handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdin.fileno()))
        except Exception:
            self.handle = None

    def stop_requested(self):
        if self.handle is None:
            return False
        if not self.peek(self.handle, None, 0, None, ctypes.byref(self.avail), None):
            return True            # broken pipe: parent is gone
        return self.avail.value > 0  # any line on stdin means "stop"


def shutdown(tracker, code):
    """Clean SDK shutdown from the main thread, then hard exit.

    No helper thread here: waiting on a thread while the SDK runs is exactly
    the pattern that crashed. If Rayneo_Stop blocks, the parent kills us.
    """
    if tracker is not None:
        try:
            tracker.stop()
        except Exception as exc:
            print("WORKER: SDK shutdown error %r" % exc, flush=True)
    print("WORKER EXIT code=%d" % code, flush=True)
    sys.stdout.flush()
    os._exit(code)


def main():
    console = "--console" in sys.argv
    seconds = None
    if "--seconds" in sys.argv:
        seconds = float(sys.argv[sys.argv.index("--seconds") + 1])
    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    log_path = log_dir / time.strftime("imu_worker_%Y%m%d_%H%M%S.log")
    sys.stdout = Tee(sys.stdout, log_path)
    sys.stderr = sys.stdout
    # Native crashes (access violation in RayNeoSDK.dll) leave no Python
    # traceback; faulthandler writes the stacks of all threads to a file.
    crash_path = log_dir / time.strftime("imu_crash_%Y%m%d_%H%M%S.txt")
    crash_file = open(crash_path, "w")
    faulthandler.enable(file=crash_file, all_threads=True)
    print("WORKER START pid=%d python=%s log=%s" % (os.getpid(), sys.version.split()[0], log_path), flush=True)
    print("WORKER faulthandler -> %s" % crash_path, flush=True)

    lock, other = acquire_lock(log_dir)
    if lock is None:
        print("WORKER ERROR: another IMU worker is already running (pid %s). "
              "Close it (Task Manager > python.exe) and retry." % (other or "?"), flush=True)
        shutdown(None, EXIT_LOCKED)

    # 1 ms timer resolution: Rayneo_PollEvent(2 ms) otherwise waits up to
    # 15.6 ms, which made poses irregular (~96/s instead of 120/s).
    try:
        ctypes.WinDLL("winmm").timeBeginPeriod(1)
    except Exception:
        pass
    stdin = StdinWatcher(enabled=not console)
    tracker = None
    code = EXIT_OK
    try:
        from airpin.imu_tracker import ImuTracker
        tracker = ImuTracker()
        try:
            tracker.start(threaded=False)
        except Exception as exc:
            print("WORKER ERROR: SDK start failed: %s" % exc, flush=True)
            code = EXIT_SDK_START
            return
        print("WORKER SDK started (single-thread mode) dll=%s results=%s"
              % (tracker.dll_path, tracker.sdk_results), flush=True)
        start = time.monotonic()
        end = start + seconds if seconds else None
        next_stat = start
        next_pose = start
        next_console = start
        no_data_warned = False
        while True:
            # Drain SDK events for up to one pose period (2 ms granularity).
            while time.monotonic() < next_pose:
                tracker.poll_once(2)
            now = time.monotonic()
            next_pose = max(next_pose + POSE_PERIOD, now)
            if stdin.stop_requested():
                print("WORKER stop requested by parent.", flush=True)
                break
            if end is not None and now > end:
                break
            if tracker.detached or not tracker.connected:
                print("WORKER ERROR: glasses detached.", flush=True)
                code = EXIT_DETACHED
                break
            if now >= next_stat:
                next_stat = now + STAT_PERIOD
                diag = tracker.diagnostics()
                print("STAT " + json.dumps(diag, separators=(",", ":")), flush=True)
                if diag["samples"] == 0 and diag["uptime"] > 3 and not no_data_warned:
                    no_data_warned = True
                    print("WORKER WARNING: no IMU sample after 3 s (poll_rc=%s, events=%s)."
                          % (diag["poll_rc"], diag["event_types"]), flush=True)
                if console and now >= next_console:
                    next_console = now + 1.0
                    print("  t=%5.1fs samples=%6d rate=%5.1fHz |g|=%.4f cal=%3d%% resets=%d (%s) q=%s grav_err=%.2fdeg bias=%s"
                          % (diag["uptime"], diag["samples"], diag["rate_hz"], diag["gyro_mag"],
                             diag["cal_progress"] * 100, diag["cal_resets"], diag["cal_last_reset"] or "-",
                             diag["q"], diag.get("grav_err_deg", 0), diag.get("grav_bias_learned")), flush=True)
            if tracker._bias_done and not console:
                q = tracker._q
                print("POSE " + ",".join(repr(float(x)) for x in q), flush=True)
    except KeyboardInterrupt:
        pass
    except BaseException:
        print("WORKER ERROR: unexpected exception\n" + traceback.format_exc(), flush=True)
        code = EXIT_UNEXPECTED
    finally:
        if tracker is not None:
            try:
                print("STAT " + json.dumps(tracker.diagnostics(), separators=(",", ":")), flush=True)
            except Exception:
                pass
        shutdown(tracker, code)


if __name__ == "__main__":
    main()
