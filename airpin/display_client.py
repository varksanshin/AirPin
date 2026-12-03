"""Parent side of display_worker.py (V0.4): the OpenGL process never calls
display-topology APIs itself."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Rect:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = int(x), int(y), int(w), int(h)

    @property
    def rect(self):
        return (self.x, self.y, self.w, self.h)

    def __repr__(self):
        return "%dx%d@(%d,%d)" % (self.w, self.h, self.x, self.y)


class DisplayClient:
    def __init__(self, log=print, render_on=None):
        self.log = log
        self.render_on = render_on
        self.process = None
        self.screens = None
        self.glasses = None
        self.error = None
        self._ready = threading.Event()

    def _cmd(self, *extra):
        return [sys.executable, "-u", str(ROOT / "display_worker.py"), *extra]

    def start(self, timeout=45.0):
        env = dict(os.environ, PYTHONIOENCODING="utf-8:replace")
        args = ["--render-on", self.render_on] if self.render_on else []
        self.process = subprocess.Popen(self._cmd(*args), cwd=str(ROOT), env=env, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                        bufsize=1, encoding="utf-8", errors="replace",
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._read, daemon=True).start()
        if not self._ready.wait(timeout):
            self.error = self.error or "pas de reponse du processus ecrans apres %.0f s" % timeout
        if self.error:
            raise RuntimeError(self.error)
        return self.screens

    def _read(self):
        for line in self.process.stdout:
            line = line.rstrip("\r\n")
            if line.startswith("SCREENS "):
                data = json.loads(line[8:])
                g = data.pop("glasses", None)
                self.glasses = Rect(*g) if g else None
                self.screens = {role: Rect(*r) for role, r in data.items()}
                self._ready.set()
            elif line.startswith("ERROR "):
                self.error = line[6:]
                self._ready.set()
            self.log("[ECRANS] " + line)
        if not self._ready.is_set():
            self.error = self.error or "le processus ecrans s'est arrete (code %s)" % self.process.poll()
            self._ready.set()

    def stop(self, timeout=30.0):
        if self.process is None:
            return
        try:
            self.process.stdin.write("stop\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            pass
        try:
            code = self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.process.kill()
            code = self.process.wait()
        self.log("[ECRANS] processus termine, code=%s" % code)
        if code not in (0, None) and not (code == 2 and self.screens is None):
            self.log("[ECRANS] restauration de secours (display_worker.py --restore)...")
            r = subprocess.run(self._cmd("--restore"), cwd=str(ROOT), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
            for line in (r.stdout or "").splitlines():
                self.log("[ECRANS] " + line)
            self.log("[ECRANS] restauration de secours: code=%s" % r.returncode)
