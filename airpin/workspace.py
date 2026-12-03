"""Three-screen workspace setup (V0.4).

Windows layout produced (cursor moves naturally left <-> centre <-> right):

    [ left: Parsec ][ centre: PC primary ][ right: Parsec ][ glasses ]

- Existing Parsec displays (e.g. from ParsecVDisplay.exe) are reused; only the
  missing ones are created, and only those are removed at exit.
- Displays are matched by identity (primary flag, glasses EDID TCL03D4,
  Parsec EDID PSCCDD0), never by \\\\.\\DISPLAYn names, which Windows renumbers
  on every topology change (a restore keyed by name crashed in testing).
- The original positions of displays that survive are restored at exit.
"""
import time

from airpin import displays as dsp
from airpin.parsec_vdd import ParsecVdd

NEEDED_VIRTUAL = 2


def plan_layout(primary, left, right, glasses):
    """Pure function: (w, h) sizes -> {role: (x, y)}. Primary stays at (0, 0)."""
    pw = primary[0]
    pos = {"center": (0, 0), "left": (-left[0], 0), "right": (pw, 0)}
    if glasses is not None:
        pos["glasses"] = (pw + right[0], 0)
    return pos


def glasses_status(hint=None):
    """('extended', Display) | ('clone', None) | ('absent', None)."""
    ds = dsp.list_displays()
    g = dsp.find_glasses(ds, hint)
    if g is not None:
        return "extended", g
    # clone mode: the glasses monitor is a second child of an active display
    for d in ds:
        j = 0
        while True:
            m = dsp.DISPLAY_DEVICEW()
            m.cb = dsp.ctypes.sizeof(m)
            if not dsp.user32.EnumDisplayDevicesW(d.device, j, dsp.ctypes.byref(m), 0):
                break
            j += 1
            if any(h in m.DeviceID.upper() for h in dsp.GLASSES_HINTS):
                return "clone", None
    return "absent", None


def wait_stable(seconds=1.0, timeout=8.0):
    """Wait until the topology stops changing; returns the display list."""
    end = time.monotonic() + timeout
    last, since = None, time.monotonic()
    while time.monotonic() < end:
        cur = dsp.list_displays()
        key = sorted((d.device, d.rect, d.monitor_id) for d in cur)
        if key != last:
            last, since = key, time.monotonic()
        elif time.monotonic() - since >= seconds:
            return cur
        time.sleep(0.1)
    return dsp.list_displays()


def classify(ds, hint=None):
    primary = next((d for d in ds if d.primary), None)
    glasses = dsp.find_glasses(ds, hint)
    parsec = sorted((d for d in ds if d.parsec), key=lambda d: d.x)
    return primary, glasses, parsec


class Workspace:
    def __init__(self, log=print, glasses_hint=None, render_on=None):
        self.log = log
        self.hint = glasses_hint
        self.render_on = render_on    # optional override: device to render on (tests)
        self.vdd = ParsecVdd(log=log)
        self.saved = {}               # identity -> (x, y)
        self.screens = {}             # role -> Display
        self.glasses = None

    def setup(self):
        ds = wait_stable(0.5)
        primary, glasses, parsec = classify(ds, self.hint)
        self.log("Ecrans detectes: %s" % ds)
        if primary is None:
            raise RuntimeError("Aucun ecran principal detecte.")
        if glasses is None and self.render_on is None:
            status, _ = glasses_status(self.hint)
            if status == "clone":
                raise RuntimeError("Les lunettes sont en mode DUPLIQUER avec l'ecran du PC. "
                                   "Win+P > Etendre, puis relancez.")
            raise RuntimeError("Lunettes non detectees comme ecran (moniteur TCL03D4). "
                               "Mettez-les (le capteur de proximite eteint l'ecran) et Win+P > Etendre.")
        self.saved = {"glasses": (glasses.x, glasses.y) if glasses else None,
                      "parsec_existing": [(d.x, d.y) for d in parsec]}
        missing = max(0, NEEDED_VIRTUAL - len(parsec))
        self.log("Ecrans virtuels Parsec existants: %d, a creer: %d" % (len(parsec), missing))
        if missing:
            if not self.vdd.open():
                raise RuntimeError("Pilote Parsec Virtual Display introuvable.")
            for _ in range(missing):
                n = len(dsp.list_displays())
                idx = self.vdd.add()
                if not dsp.wait_for(lambda: len(dsp.list_displays()) > n, 8):
                    raise RuntimeError("Windows n'a pas active l'ecran virtuel Parsec %d." % idx)
            ds = wait_stable(1.0)
            primary, glasses, parsec = classify(ds, self.hint)
        if len(parsec) < NEEDED_VIRTUAL:
            raise RuntimeError("Seulement %d ecran(s) virtuel(s) actif(s)." % len(parsec))
        left, right = parsec[0], parsec[1]
        pos = plan_layout((primary.w, primary.h), (left.w, left.h), (right.w, right.h),
                          (glasses.w, glasses.h) if glasses else None)
        moves = {primary.device: pos["center"], left.device: pos["left"], right.device: pos["right"]}
        if glasses is not None:
            moves[glasses.device] = pos["glasses"]
        codes = dsp.apply_layout(moves)
        self.log("Disposition appliquee: %s" % codes)
        ds = wait_stable(1.0)
        self._assign(ds)
        return self.screens

    def _assign(self, ds):
        primary, glasses, parsec = classify(ds, self.hint)
        if primary is None or len(parsec) < 2:
            raise RuntimeError("Disposition instable: %s" % ds)
        self.screens = {"left": parsec[0], "center": primary, "right": parsec[-1]}
        self.glasses = glasses
        if self.render_on == "primary":
            self.glasses = primary
        elif self.render_on:
            self.glasses = next((d for d in ds if d.device == self.render_on), self.glasses)
        self.log("Ecrans: gauche=%s centre=%s droite=%s lunettes=%s"
                 % (self.screens["left"], self.screens["center"], self.screens["right"], self.glasses))

    def teardown(self):
        """Remove OUR displays first (most important: with ParsecVDisplay.exe
        running they would otherwise persist), then restore positions."""
        created = len(self.vdd.created)
        try:
            self.vdd.close()
        except Exception as exc:
            self.log("Erreur suppression ecrans virtuels: %r" % exc)
        self.restore_positions(created)

    def restore_positions(self, expected_removed=0):
        if expected_removed:
            # give Windows time to drop the displays before enumerating again
            time.sleep(1.5)
        ds = wait_stable(1.5, timeout=10)
        primary, glasses, parsec = classify(ds, self.hint)
        moves = {}
        if glasses is not None and self.saved.get("glasses"):
            moves[glasses.device] = tuple(self.saved["glasses"])
        for d, p in zip(parsec, self.saved.get("parsec_existing", [])):
            moves[d.device] = tuple(p)
        if moves:
            self.log("Restauration de la disposition: %s" % dsp.apply_layout(moves))
