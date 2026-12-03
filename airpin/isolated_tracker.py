"""Receive calibrated orientations from an isolated SDK process."""
import subprocess
import sys
import threading
from pathlib import Path
import numpy as np
from airpin.quaternion_tracking import view_matrix

class IsolatedTracker:
    def __init__(self):
        self._lock=threading.Lock()
        self._q=np.array([1.,0.,0.,0.])
        self._reference=self._q.copy()
        self.ready=threading.Event()
        self.process=None
        self.reader=None
    def start(self):
        root=Path(__file__).resolve().parent.parent
        self.process=subprocess.Popen(
            [sys.executable,"-u",str(root/"imu_worker.py")],
            cwd=str(root),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,text=True,bufsize=1,
            encoding="utf-8",errors="replace")
        self.reader=threading.Thread(target=self._read,daemon=True)
        self.reader.start()
    def _read(self):
        for line in self.process.stdout:
            if line.startswith("POSE "):
                try:
                    q=np.array([float(x) for x in line[5:].split(",")])
                    if q.shape!=(4,) or not np.isfinite(q).all():
                        continue
                    norm=np.linalg.norm(q)
                    if norm<1e-8:
                        continue
                    with self._lock:
                        self._q=q/norm
                        if not self.ready.is_set():
                            self._reference=self._q.copy()
                            self.ready.set()
                except ValueError:
                    pass
            else:
                print("[IMU] "+line.rstrip(),flush=True)
    @property
    def connected(self):
        return self.process is not None and self.process.poll() is None
    def recenter(self):
        with self._lock:
            self._reference=self._q.copy()
    def get_view_matrix(self,yaw_sign=1,pitch_sign=1):
        with self._lock:
            return view_matrix(self._q,self._reference,yaw_sign,pitch_sign)
    def stop(self):
        if self.process is None:
            return
        if self.connected:
            try:
                self.process.stdin.write("stop\n")
                self.process.stdin.flush()
                self.process.wait(timeout=3)
            except (OSError,ValueError,subprocess.TimeoutExpired):
                self.process.kill()
                self.process.wait()
        if self.reader:
            self.reader.join(timeout=1)
        self.process.stdin.close()
        self.process.stdout.close()
