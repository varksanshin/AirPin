"""
IMU tracker for RayNeo Air 4 Pro.
Reads gyro/accel via RayNeoSDK.dll, fuses into yaw/pitch/roll.
"""

import os
import time
import ctypes
import threading
import traceback
from collections import Counter
import numpy as np
from ctypes import (
    c_uint8, c_uint16, c_uint32, c_uint64, c_int, c_float,
    c_void_p, c_char, POINTER, Structure, Union, byref
)

import config
from collections import deque
from airpin.quaternion_tracking import integrate, view_matrix, gravity_feedback
from airpin.gyro_calibration import GyroCalibrator

# ── SDK C types ──────────────────────────────────────────────────────────────

class RAYNEO_ImuSample(Structure):
    _fields_ = [
        ("acc", c_float * 3), ("gyroDps", c_float * 3), ("gyroRad", c_float * 3),
        ("magnet", c_float * 3), ("temperature", c_float), ("psensor", c_float),
        ("lsensor", c_float), ("tick", c_uint32), ("count", c_uint32),
        ("flag", c_uint8), ("checksum", c_uint8), ("valid", c_uint8), ("reserved", c_uint8),
    ]

class RAYNEO_DeviceInfoMini(Structure):
    _fields_ = [
        ("raw", c_uint8 * 60), ("valid", c_uint8), ("reserved", c_uint8 * 3),
        ("tick", c_uint32), ("value", c_uint8), ("cpuid", c_uint8 * 12),
        ("board_id", c_uint8), ("sensor_on", c_uint8), ("support_fov", c_uint8),
        ("date", c_char * 13), ("year", c_uint16), ("month", c_uint8), ("day", c_uint8),
        ("glasses_fps", c_uint8), ("luminance", c_uint8), ("volume", c_uint8),
        ("side_by_side", c_uint8), ("psensor_enable", c_uint8), ("audio_mode", c_uint8),
        ("dp_status", c_uint8), ("status3", c_uint8), ("psensor_valid", c_uint8),
        ("lsensor_valid", c_uint8), ("gyro_valid", c_uint8), ("magnet_valid", c_uint8),
        ("reserve1", c_float), ("reserve2", c_float), ("max_luminance", c_uint8),
        ("max_volume", c_uint8), ("support_panel_color_adjust", c_uint8), ("flag", c_uint8),
    ]

class _NotifyData(Structure):
    _fields_ = [("code", c_int), ("message", c_char * 96)]
class _LogData(Structure):
    _fields_ = [("level", c_int), ("message", c_char * 96)]
class _ErrorData(Structure):
    _fields_ = [("code", c_int)]
class _EventUnion(Union):
    _fields_ = [
        ("imu", RAYNEO_ImuSample), ("info", RAYNEO_DeviceInfoMini),
        ("error", _ErrorData), ("log", _LogData), ("notify", _NotifyData),
    ]
class RAYNEO_Event(Structure):
    _fields_ = [("type", c_int), ("seq", c_uint64), ("data", _EventUnion)]

EVT_IMU = 2
EVT_DETACHED = 1

# ── Config ───────────────────────────────────────────────────────────────────

# Gyro deadzone in rad/s. Filters noise when head is still.
# No deadzone on gyro INTEGRATION (prevents asymmetric drift).
GYRO_DEADZONE = 0.0

# Output deadzone on displayed yaw.
OUTPUT_DEADZONE_DEG = 0.5

# Auto-bias: update bias ONLY when head is VERY still for a LONG time.
# Much stricter than before: 0.01 rad/s threshold, 2 seconds of stillness,
# tiny learn rate. This prevents corrupting bias with movement data.
STILL_THRESHOLD = 0.01   # rad/s — very strict stillness detection
STILL_SAMPLES = 1000     # 2 seconds at 500Hz before updating
BIAS_LEARN_RATE = 0.0002 # very slow adaptation

# EMA smoothing alpha at 500Hz. Equivalent to ~0.25 at 60Hz.
EMA_ALPHA = 0.035

YAW_DECAY = 1.0  # No decay

# Fixed bias calibration at startup (first 500 samples = ~1 second).
# No auto-bias during use — it corrupts the bias with movement data.
# User can recenter with Ctrl+Alt+R.
BIAS_SAMPLES = 1500

# ── IMU Tracker ──────────────────────────────────────────────────────────────

class ImuTracker:
    def __init__(self):
        self.sdk = None
        self.ctx = None
        self.connected = False
        self._lock = threading.Lock()
        self._thread = None
        self._running = False
        self._imu_count = 0
        self._q = np.array([1.,0.,0.,0.])
        self._q_reference = self._q.copy()

        # Raw integrated angles from complementary filter
        self._raw_yaw = 0.0
        self._raw_pitch = 0.0
        self._raw_roll = 0.0

        # EMA-smoothed output
        self._yaw = 0.0
        self._pitch = 0.0
        self._roll = 0.0

        # Reference (set on recenter)
        self._ref_yaw = 0.0
        self._ref_pitch = 0.0
        self._ref_roll = 0.0

        # Bias calibration
        self._gyro_bias = np.zeros(3)
        self._calibrator = GyroCalibrator()
        self._last_tick = None
        self._cf_initialized = False

        # Diagnostics (V0.3.4)
        self._dll_dir_handles = []      # keep os.add_dll_directory cookies alive
        self._evt = RAYNEO_Event()
        # Gravity correction (V0.3.5)
        self.gravity_enabled = getattr(config, "GRAVITY_CORRECTION", True)
        self.gravity_kp = getattr(config, "GRAVITY_KP", 0.5)
        self.gravity_ki = getattr(config, "GRAVITY_KI", 0.05)
        self._accel_window = deque(maxlen=250)
        self._g_ref = None
        self._g_norm = None
        self._g_integral = np.zeros(3)
        self._g_err = 0.0
        self._g_used = 0
        self._g_skipped = 0
        self._threaded = True
        self.dll_path = None
        self.sdk_results = {}           # call name -> return code
        self.poll_rc = Counter()        # Rayneo_PollEvent return codes
        self.event_types = Counter()    # event type -> count
        self.invalid_imu = 0
        self.detached = False
        self.thread_error = None        # traceback text if the poll thread died
        self.sdk_messages = []          # decoded SDK log/notify/error events
        self.first_sample_time = None
        self.last_sample_time = None
        self.started_at = None
        self.last_tick_delta = None
        self.dropped_dt = 0

        # Output deadzone state
        self._output_yaw = 0.0
        self._still_counter = 0

    def _find_dll(self):
        root = os.path.dirname(os.path.dirname(__file__))  # project root
        candidates = [
            os.path.join(root, "lib", "RayNeoSDK.dll"),
            os.path.join(os.path.dirname(__file__), "RayNeoSDK.dll"),
            os.path.join(root, "RayNeoSDK.dll"),
        ]
        if config.SDK_DLL_PATH and os.path.exists(config.SDK_DLL_PATH):
            return config.SDK_DLL_PATH
        for p in candidates:
            if os.path.exists(p):
                return p
        return None

    @property
    def _bias_done(self):
        return self._calibrator.done

    def result_string(self, rc):
        try:
            text = self.sdk.Rayneo_ResultToString(int(rc))
            return text.decode("utf-8", "replace") if text else ""
        except Exception:
            return ""

    def _call(self, name, *args):
        rc = getattr(self.sdk, name)(*args)
        self.sdk_results[name] = (rc, self.result_string(rc))
        return rc

    def start(self, threaded=True):
        """Open the glasses and enable the IMU.

        threaded=True (legacy V0.2 behaviour): a Python thread calls
        Rayneo_PollEvent. V0.3.4 measurements on the Air 4 Pro showed random
        access violations / STATUS_INVALID_HANDLE (0xC0000008) whenever another
        Python thread blocks in a lock wait while that thread is inside the
        SDK (crash in 3/6 to 6/6 runs). threaded=False: no thread is created,
        the caller must call poll_once() from the thread that called start();
        0 crashes in all single-thread runs.
        """
        dll_path = self._find_dll()
        if not dll_path:
            raise FileNotFoundError("RayNeoSDK.dll not found")
        self.dll_path = dll_path
        dll_dir = os.path.dirname(dll_path)
        # Keep the cookies: closing them would remove the directory from the
        # DLL search path (needed if libusb is loaded lazily).
        self._dll_dir_handles.append(os.add_dll_directory(dll_dir))
        os.environ["PATH"] = dll_dir + ";" + os.environ.get("PATH", "")
        # Also add lib/ directory for libusb
        lib_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
        if os.path.isdir(lib_dir) and os.path.normcase(lib_dir) != os.path.normcase(dll_dir):
            self._dll_dir_handles.append(os.add_dll_directory(lib_dir))
            os.environ["PATH"] = lib_dir + ";" + os.environ.get("PATH", "")

        self.sdk = ctypes.CDLL(dll_path)
        s = self.sdk
        s.Rayneo_Create.restype = c_int
        s.Rayneo_Create.argtypes = [POINTER(c_void_p)]
        s.Rayneo_Destroy.argtypes = [c_void_p]
        s.Rayneo_SetTargetVidPid.restype = c_int
        s.Rayneo_SetTargetVidPid.argtypes = [c_void_p, c_uint16, c_uint16]
        s.Rayneo_Start.restype = c_int
        s.Rayneo_Start.argtypes = [c_void_p, c_uint32]
        s.Rayneo_Stop.restype = c_int
        s.Rayneo_Stop.argtypes = [c_void_p]
        s.Rayneo_PollEvent.restype = c_int
        s.Rayneo_PollEvent.argtypes = [c_void_p, POINTER(RAYNEO_Event), c_uint32]
        s.Rayneo_EnableImu.restype = c_int
        s.Rayneo_EnableImu.argtypes = [c_void_p]
        s.Rayneo_DisableImu.restype = c_int
        s.Rayneo_DisableImu.argtypes = [c_void_p]
        try:
            s.Rayneo_ResultToString.restype = ctypes.c_char_p
            s.Rayneo_ResultToString.argtypes = [c_int]
        except AttributeError:
            pass

        self.ctx = c_void_p()
        rc = self._call("Rayneo_Create", byref(self.ctx))
        if rc != 0:
            raise RuntimeError("Rayneo_Create failed rc=%d %s" % (rc, self.result_string(rc)))
        self._call("Rayneo_SetTargetVidPid", self.ctx, config.RAYNEO_VID, config.RAYNEO_PID)
        rc = self._call("Rayneo_Start", self.ctx, 0)
        if rc != 0:
            s.Rayneo_Destroy(self.ctx)
            self.ctx = None
            raise RuntimeError("Rayneo_Start failed rc=%d %s (glasses not connected, "
                               "or USB interface held by another program?)" % (rc, self.result_string(rc)))
        rc = self._call("Rayneo_EnableImu", self.ctx)
        if rc != 0:
            print("IMU WARNING: Rayneo_EnableImu rc=%d %s" % (rc, self.result_string(rc)), flush=True)
        self.started_at = time.monotonic()
        self.connected = True
        self._running = True
        self._threaded = threaded
        print('IMU: keep glasses stationary for 3 seconds to calibrate.', flush=True)
        if threaded:
            self._thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._thread.start()

        # Ensure SDK cleanup on any exit (crash, Ctrl+C, sys.exit)
        import atexit
        atexit.register(self._cleanup_sdk)

    def _poll_loop(self):
        try:
            self._poll_loop_inner()
        except BaseException:
            # Never let the IMU thread die silently.
            self.thread_error = traceback.format_exc()
            print("IMU THREAD ERROR:\n" + self.thread_error, flush=True)
        finally:
            self._running = False

    def _record_message(self, evt):
        try:
            if evt.type == EVT_IMU or evt.type == EVT_DETACHED:
                return
            d = evt.data
            text = ""
            for field in (d.log.message, d.notify.message):
                raw = bytes(field).split(b"\0", 1)[0]
                if raw and all(32 <= c < 127 for c in raw):
                    text = raw.decode("ascii")
                    break
            entry = "type=%d code=%d %s" % (evt.type, d.error.code, text)
            if len(self.sdk_messages) < 200:
                self.sdk_messages.append(entry)
            print("IMU SDK EVENT " + entry, flush=True)
        except Exception:
            pass

    def _poll_loop_inner(self):
        while self._running:
            self.poll_once(5)

    def poll_once(self, timeout_ms=5):
        """Wait up to timeout_ms for one SDK event and process it.

        Returns True if an event was received. In threaded=False mode the
        caller (imu_worker main loop) drives this; see start().
        """
        evt = self._evt
        rc = self.sdk.Rayneo_PollEvent(self.ctx, byref(evt), timeout_ms)
        self.poll_rc[rc] += 1
        if rc != 0:
            return False
        self.event_types[evt.type] += 1
        if evt.type == EVT_DETACHED:
            self.detached = True
            self.connected = False
            print("IMU: device DETACHED event received.", flush=True)
            return True
        if evt.type != EVT_IMU:
            self._record_message(evt)
            return True
        if not evt.data.imu.valid:
            self.invalid_imu += 1
            return True

        s = evt.data.imu
        self._imu_count += 1
        now = time.monotonic()
        if self.first_sample_time is None:
            self.first_sample_time = now
        self.last_sample_time = now
        gyro = np.array([s.gyroRad[0], s.gyroRad[1], s.gyroRad[2]])
        accel = np.array([s.acc[0], s.acc[1], s.acc[2]])

        # Require three seconds of stationary samples before tracking.
        if not self._calibrator.done:
            resets = self._calibrator.resets
            done = self._calibrator.add(gyro)
            if self._calibrator.resets != resets:
                self._accel_window.clear()
            self._accel_window.append(accel)
            if not done:
                return True
            self._gyro_bias = self._calibrator.bias.copy()
            # Reference "up" = mean accelerometer while still; q = identity now.
            mean_acc = np.mean(self._accel_window, axis=0)
            self._g_norm = float(np.linalg.norm(mean_acc))
            if self._g_norm > 1e-6:
                self._g_ref = mean_acc / self._g_norm
            self._last_tick = int(s.tick)
            print("IMU calibrated (bias %s, %d resets); put on glasses and recenter (Ctrl+Alt+R)."
                  % (np.round(self._gyro_bias, 5), self._calibrator.resets), flush=True)

        # ── Initialize orientation from accel on first sample ──
        if not self._cf_initialized:
            ax, ay, az = accel
            self._raw_pitch = np.arctan2(-ax, np.sqrt(ay*ay + az*az))
            self._raw_roll = np.arctan2(ay, az)
            self._raw_yaw = 0.0
            with self._lock:
                self._yaw = 0.0
                self._pitch = self._raw_pitch
                self._roll = self._raw_roll
                self._ref_yaw = 0.0
                self._ref_pitch = self._raw_pitch
                self._ref_roll = self._raw_roll
            self._cf_initialized = True
            return True

        # ── Subtract bias ──
        gc = gyro - self._gyro_bias
        gc = np.where(np.abs(gc) > GYRO_DEADZONE, gc, 0.0)
        # Save gyro magnitude for movement detection
        self._last_gyro_mag = float(np.sqrt(np.sum(gc * gc)))

        # ── Compute dt ──
        # Measured device clock: 10,000 ticks per second.
        tick = int(s.tick)
        delta = (tick - self._last_tick) & 0xffffffff if self._last_tick is not None else 20
        self._last_tick = tick
        self.last_tick_delta = delta
        if delta == 0 or delta > 1000:
            self.dropped_dt += 1
            return True
        dt = delta / 10000.0

        gx, gy, gz = gc

        # ── Complementary filter ──
        pitch_gyro = self._raw_pitch + gx * dt
        roll_gyro = self._raw_roll + gz * dt
        yaw_gyro = self._raw_yaw + gy * dt

        ax, ay, az = accel
        g_norm = np.sqrt(ax*ax + ay*ay + az*az)
        if g_norm > 0.5:
            pitch_accel = np.arctan2(-ax, np.sqrt(ay*ay + az*az))
            roll_accel = np.arctan2(ay, az)
        else:
            pitch_accel = self._raw_pitch
            roll_accel = self._raw_roll

        CF_ALPHA = 0.999
        self._raw_pitch = CF_ALPHA * pitch_gyro + (1 - CF_ALPHA) * pitch_accel
        self._raw_roll = CF_ALPHA * roll_gyro + (1 - CF_ALPHA) * roll_accel
        self._raw_yaw = yaw_gyro * YAW_DECAY

        # ── Output update ──
        a = EMA_ALPHA
        with self._lock:
            omega = gc
            if self.gravity_enabled and self._g_ref is not None:
                omega, self._g_integral, err = gravity_feedback(
                    self._q, accel, self._g_ref, gc, dt, self.gravity_kp, self.gravity_ki,
                    self._g_integral, self._g_norm)
                if err is None:
                    self._g_skipped += 1
                else:
                    self._g_used += 1
                    self._g_err = err
            self._q = integrate(self._q, omega, dt)
            self._yaw += a * (self._raw_yaw - self._yaw)
            self._pitch = a * self._raw_pitch + (1 - a) * self._pitch
            rd = (self._raw_roll - self._roll + np.pi) % (2*np.pi) - np.pi
            self._roll += rd * a
        return True

    def get_orientation(self):
        """Get raw (yaw, pitch, roll) in radians, relative to reference."""
        with self._lock:
            dy = (self._yaw - self._ref_yaw + np.pi) % (2*np.pi) - np.pi
            dp = self._pitch - self._ref_pitch
            dr = (self._roll - self._ref_roll + np.pi) % (2*np.pi) - np.pi
            return (dy, dp, dr)

    def get_view_matrix(self, yaw_sign=1, pitch_sign=1):
        with self._lock:
            return view_matrix(self._q, self._q_reference, yaw_sign, pitch_sign)

    def recenter(self):
        with self._lock:
            self._q_reference = self._q.copy()
            self._ref_yaw = self._raw_yaw
            self._yaw = self._raw_yaw
            self._ref_pitch = self._pitch
            self._ref_roll = self._roll

    @property
    def imu_count(self):
        return self._imu_count

    @property
    def thread_alive(self):
        if not self._threaded:
            return self._running
        return self._thread is not None and self._thread.is_alive()

    def diagnostics(self):
        """Snapshot of everything useful to understand a stalled IMU."""
        now = time.monotonic()
        rate = 0.0
        if self.first_sample_time is not None and self.last_sample_time > self.first_sample_time:
            rate = (self._imu_count - 1) / (self.last_sample_time - self.first_sample_time)
        with self._lock:
            q = [round(float(x), 6) for x in self._q]
        d = {
            "uptime": round(now - self.started_at, 2) if self.started_at else 0.0,
            "connected": bool(self.connected),
            "detached": self.detached,
            "thread_alive": self.thread_alive,
            "thread_error": (self.thread_error or "").strip().splitlines()[-1:] ,
            "samples": self._imu_count,
            "rate_hz": round(rate, 1),
            "since_last_sample": round(now - self.last_sample_time, 3) if self.last_sample_time else None,
            "invalid_imu": self.invalid_imu,
            "event_types": {str(k): v for k, v in self.event_types.items()},
            "poll_rc": {str(k): v for k, v in self.poll_rc.items()},
            "sdk_results": {k: list(v) for k, v in self.sdk_results.items()},
            "sdk_messages": len(self.sdk_messages),
            "last_tick_delta": self.last_tick_delta,
            "dropped_dt": self.dropped_dt,
            "q": q,
            "grav_on": bool(self.gravity_enabled and self._g_ref is not None),
            "grav_err_deg": round(float(np.degrees(self._g_err)), 3),
            "grav_bias_learned": [round(float(x), 5) for x in self._g_integral],
            "grav_used": self._g_used,
            "grav_skipped": self._g_skipped,
            "g_norm": round(self._g_norm, 4) if self._g_norm else None,
            # vertical in the reference frame: the 3D process recentres level on it
            "g_ref": [round(float(x), 6) for x in self._g_ref] if self._g_ref is not None else None,
        }
        d.update(self._calibrator.snapshot())
        return d

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
        self._cleanup_sdk()
        self.connected = False

    def _cleanup_sdk(self):
        """Release SDK resources. Safe to call multiple times."""
        if self.sdk and self.ctx:
            try:
                self.sdk.Rayneo_DisableImu(self.ctx)
            except Exception:
                pass
            try:
                self.sdk.Rayneo_Stop(self.ctx)
            except Exception:
                pass
            try:
                self.sdk.Rayneo_Destroy(self.ctx)
            except Exception:
                pass
            self.ctx = None

    def __del__(self):
        """Destructor: ensure SDK is released even on crash/GC."""
        self._running = False
        self._cleanup_sdk()
