"""Receive calibrated orientations from an isolated SDK process (V0.3.4).

The parent never touches RayNeoSDK.dll. It reads POSE/STAT lines from
imu_worker.py, keeps the last diagnostics, the child exit code and every
non-POSE line in a persistent log, and can explain *why* no pose arrived.
"""
import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
import numpy as np
from airpin.quaternion_tracking import view_matrix, level_reference
from airpin.stabilizer import QuaternionOneEuro, angle_between

ROOT = Path(__file__).resolve().parent.parent

EXIT_MEANINGS = {
    0: "arret normal",
    1: "exception Python inattendue dans le worker",
    2: "echec Rayneo_Start/Create (lunettes non detectees ou USB occupe)",
    3: "lunettes deconnectees (evenement DETACHED)",
    4: "le thread de lecture IMU s'est arrete sur une erreur",
    5: "un autre worker IMU tourne deja",
    6: "aucune donnee IMU",
}


def parse_pose(text):
    """Parse 'w,x,y,z'; returns a unit quaternion or None."""
    try:
        q = np.array([float(x) for x in text.split(",")])
    except ValueError:
        return None
    if q.shape != (4,) or not np.isfinite(q).all():
        return None
    norm = np.linalg.norm(q)
    if norm < 1e-8:
        return None
    return q / norm


class IsolatedTracker:
    def __init__(self, command=None, log=None, stabilizer=None):
        self._lock = threading.Lock()
        self.stabilizer = stabilizer          # QuaternionOneEuro or None
        self.stabilize = stabilizer is not None
        self._q_raw = np.array([1., 0., 0., 0.])
        self._jitter_raw = []                 # per-pose angular steps (rad) for stats
        self._jitter_out = []
        self._q = np.array([1., 0., 0., 0.])
        self._reference = self._q.copy()
        self.g_ref = None                     # vertical (reference frame), from STAT
        self.arc_pitch_deg = 0.0              # head elevation at the last recentre
        self._leveled = False
        self.ready = threading.Event()
        self.process = None
        self.reader = None
        self.command = command or [sys.executable, "-u", str(ROOT / "imu_worker.py")]
        self.log = log or (lambda text: print(text, flush=True))
        self.status = {}            # last STAT from the worker
        self.status_time = None
        self.pose_count = 0
        self.last_pose_time = None
        self.bad_lines = 0
        self.text_lines = []        # last non-POSE/STAT lines
        self.reader_error = None
        self.started_at = None
        self.exit_code = None

    def start(self):
        self.started_at = time.monotonic()
        env = dict(os.environ)
        # The pipe would default to cp1252: any non-encodable character would
        # raise inside the child and kill it. Force UTF-8 + unbuffered.
        env["PYTHONIOENCODING"] = "utf-8:replace"
        env["PYTHONUNBUFFERED"] = "1"
        self.process = subprocess.Popen(
            self.command, cwd=str(ROOT), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.log("[MAIN] worker pid=%d lance: %s" % (self.process.pid, " ".join(self.command)))
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            for line in self.process.stdout:
                line = line.rstrip("\r\n")
                if line.startswith("POSE "):
                    q = parse_pose(line[5:])
                    if q is None:
                        self.bad_lines += 1
                        continue
                    now = time.monotonic()
                    with self._lock:
                        out = q
                        if self.stabilizer is not None:
                            filtered = self.stabilizer.update(q, now)
                            if self.stabilize:
                                out = filtered
                        if self.pose_count:
                            self._jitter_raw.append(angle_between(self._q_raw, q))
                            self._jitter_out.append(angle_between(self._q, out))
                            if len(self._jitter_raw) > 2000:
                                del self._jitter_raw[:1000], self._jitter_out[:1000]
                        self._q_raw = q
                        self._q = out
                        self.pose_count += 1
                        self.last_pose_time = now
                        if not self.ready.is_set():
                            self._reference = q.copy()
                            self.ready.set()
                elif line.startswith("STAT "):
                    try:
                        status = json.loads(line[5:])
                    except ValueError:
                        self.bad_lines += 1
                        continue
                    with self._lock:
                        self.status = status
                        self.status_time = time.monotonic()
                        g = status.get("g_ref")
                        if g and self.g_ref is None:
                            self.g_ref = np.array(g, dtype=float)
                            if self.ready.is_set() and not self._leveled:
                                self._set_reference(self._reference)   # level the initial one
                    self.log("[IMU-STAT] " + line[5:])
                else:
                    self.text_lines = (self.text_lines + [line])[-50:]
                    self.log("[IMU] " + line)
        except Exception as exc:   # never die silently
            self.reader_error = repr(exc)
            self.log("[MAIN] ERREUR lecteur du pipe IMU: %r" % exc)
        finally:
            if self.process is not None:
                try:
                    self.exit_code = self.process.wait(timeout=10)
                except Exception:
                    pass
                self.log("[MAIN] pipe IMU ferme, code de sortie worker=%s" % self.exit_code)

    @property
    def connected(self):
        return self.process is not None and self.process.poll() is None

    def returncode(self):
        if self.process is None:
            return None
        return self.process.poll()

    def get_status(self):
        with self._lock:
            return dict(self.status)

    def describe(self):
        """One-line human readable state, for the console and the log."""
        s = self.get_status()
        rc = self.returncode()
        state = "vivant" if rc is None else "termine (code %s: %s)" % (rc, EXIT_MEANINGS.get(rc, "?"))
        if not s:
            return "worker %s, aucun STAT recu" % state
        return ("worker %s | echantillons=%s %sHz | calib %d%% resets=%s (mouvement=%s pics=%s) dernier=%s "
                "| |g|=%s max=%s | poses recues=%d" % (
                    state, s.get("samples"), s.get("rate_hz"), 100 * s.get("cal_progress", 0),
                    s.get("cal_resets"), s.get("cal_motion_resets"), s.get("cal_spike_resets"),
                    s.get("cal_last_reset") or "-", s.get("gyro_mag"), s.get("gyro_mag_max"),
                    self.pose_count))

    def diagnose_failure(self):
        """Explain why no calibrated pose was received."""
        s = self.get_status()
        rc = self.returncode()
        reasons = []
        if rc is not None:
            reasons.append("Le processus IMU s'est termine avec le code %s (%s)." % (rc, EXIT_MEANINGS.get(rc, "inconnu")))
        if self.reader_error:
            reasons.append("Erreur de lecture du pipe: %s" % self.reader_error)
        if not s:
            reasons.append("Aucune statistique recue du worker: il n'a pas atteint la boucle principale "
                           "(SDK bloque au demarrage ?).")
        else:
            if s.get("sdk_results"):
                bad = {k: v for k, v in s["sdk_results"].items() if v and v[0] != 0}
                if bad:
                    reasons.append("Appels SDK en echec: %s" % bad)
            if s.get("samples", 0) == 0:
                reasons.append("Le SDK n'a livre AUCUN echantillon IMU (codes PollEvent=%s, evenements=%s). "
                               "Verifiez qu'aucune autre application RayNeo ou ancien worker n'utilise les lunettes, "
                               "debranchez/rebranchez le cable." % (s.get("poll_rc"), s.get("event_types")))
            elif not s.get("cal_done"):
                reasons.append("Echantillons recus (%s a %s Hz) mais calibration incomplete: %d%%, %s reinitialisations "
                               "(mouvement=%s, pics=%s), |g| max=%s rad/s. Les lunettes doivent etre POSEES sur une "
                               "table, pas portees." % (s.get("samples"), s.get("rate_hz"), 100 * s.get("cal_progress", 0),
                                                        s.get("cal_resets"), s.get("cal_motion_resets"),
                                                        s.get("cal_spike_resets"), s.get("gyro_mag_max")))
            if s.get("thread_error"):
                reasons.append("Erreur du thread IMU: %s" % s["thread_error"])
        if self.text_lines:
            reasons.append("Derniers messages du worker: " + " || ".join(self.text_lines[-5:]))
        return "\n".join(reasons) or "Cause inconnue (voir le fichier log)."

    def set_stabilize(self, enabled):
        with self._lock:
            self.stabilize = bool(enabled) and self.stabilizer is not None
            self._q = self.stabilizer.q.copy() if self.stabilize and self.stabilizer.q is not None else self._q_raw.copy()

    def jitter_stats(self):
        """Median/95th percentile angular step between poses, in degrees,
        raw vs displayed, since the last call. Head still: displayed << raw."""
        with self._lock:
            raw, out = self._jitter_raw, self._jitter_out
            self._jitter_raw, self._jitter_out = [], []
        if not raw:
            return None
        r, o = np.degrees(raw), np.degrees(out)
        return {"raw_med": float(np.median(r)), "raw_p95": float(np.percentile(r, 95)),
                "out_med": float(np.median(o)), "out_p95": float(np.percentile(o, 95)), "n": len(r)}

    def _set_reference(self, q):
        """Level recentre when the vertical is known (see level_reference)."""
        if self.g_ref is None:
            self._reference = q.copy()
            self.arc_pitch_deg = 0.0
            return
        self._reference, elevation = level_reference(q, self.g_ref)
        self.arc_pitch_deg = math.degrees(elevation)
        self._leveled = True

    def recenter(self):
        with self._lock:
            self._set_reference(self._q)

    def get_view_matrix(self, yaw_sign=1, pitch_sign=1):
        with self._lock:
            return view_matrix(self._q, self._reference, yaw_sign, pitch_sign)

    def stop(self):
        if self.process is None:
            return
        if self.connected:
            try:
                self.process.stdin.write("stop\n")
                self.process.stdin.flush()
            except (OSError, ValueError):
                pass
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.log("[MAIN] worker ne repond pas, arret force.")
                self.process.kill()
                self.process.wait()
        if self.reader:
            self.reader.join(timeout=2)
        self.exit_code = self.process.returncode
        self.log("[MAIN] worker arrete, code=%s" % self.exit_code)
        for stream in (self.process.stdin, self.process.stdout):
            try:
                stream.close()
            except Exception:
                pass
