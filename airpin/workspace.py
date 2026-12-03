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
    """('ok', Display) | ('clone_primary', Display) | ('absent', None).

    'ok' covers both the glasses as their own extended screen and the glasses
    mirroring a Parsec virtual screen (the setup used since V0.3)."""
    ds = dsp.list_displays()
    g = dsp.find_glasses(ds, hint)
    if g is not None:
        return "ok", g
    host = next((d for d in ds if d.hosts_glasses), None)
    if host is not None:
        return "clone_primary", host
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


def plan_moves(primary, glasses, parsec):
    """Pure: choose the side screens and every target position.

    Uses the two Parsec outputs nearest the primary (by current x) as left and
    right; any extra free Parsec output is parked to the right of the glasses,
    so the chain stays [left][PC][right][glasses][extras...].
    Returns (moves {device: (x, y)}, plan {role: (x, y)})."""
    ranked = sorted(parsec, key=lambda d: (abs(d.x), d.x))
    left, right = ranked[0], ranked[1]
    if left.x > right.x:
        left, right = right, left
    extras = sorted(ranked[2:], key=lambda d: d.x)
    pos = plan_layout((primary.w, primary.h), (left.w, left.h), (right.w, right.h),
                      (glasses.w, glasses.h) if glasses else None)
    moves = {primary.device: pos["center"], left.device: pos["left"], right.device: pos["right"]}
    if glasses is not None:
        moves[glasses.device] = pos["glasses"]
        x = pos["glasses"][0] + glasses.w
    else:
        x = pos["right"][0] + right.w
    for d in extras:
        moves[d.device] = (x, 0)
        x += d.w
    return moves, pos


def assign_roles(primary, parsec, plan):
    """Pure: map roles to displays from their planned positions."""
    if primary is None or len(parsec) < 2:
        return None
    if plan:
        at = {(d.x, d.y): d for d in parsec}
        left, right = at.get(tuple(plan["left"])), at.get(tuple(plan["right"]))
        if left is not None and right is not None:
            return {"left": left, "center": primary, "right": right}
    # fallback: nearest outputs on each side of the primary
    lefts = [d for d in parsec if d.x < primary.x]
    rights = [d for d in parsec if d.x >= primary.x + primary.w]
    if not lefts or not rights:
        return None
    return {"left": max(lefts, key=lambda d: d.x), "center": primary,
            "right": min(rights, key=lambda d: d.x)}


class Workspace:
    def __init__(self, log=print, glasses_hint=None, render_on=None):
        self.log = log
        self.hint = glasses_hint
        self.render_on = render_on    # optional override: device to render on (tests)
        self.vdd = ParsecVdd(log=log)
        self.saved = {}               # identity -> (x, y)
        self.screens = {}             # role -> Display
        self.glasses = None
        self.plan = None

    def _extend(self):
        rc = dsp.extend_all()
        self.log("Mode Etendre force (SetDisplayConfig rc=%s)" % rc)
        return wait_stable(1.0, timeout=10)

    def _mirrored(self, ds):
        return any(d.hosts_glasses and len(d.monitor_ids) > 1 for d in ds)

    def _extend_until_split(self, ds, tries=2):
        """Force Extend while the glasses' output still mirrors another monitor.
        Windows may split the mirror late (seen in testing: only after the
        next topology change), so retry and re-read the topology each time."""
        for _ in range(tries):
            if not self._mirrored(ds):
                break
            ds = self._extend()
            self.log("Ecrans apres Etendre: %s" % ds)
        return ds

    def setup(self):
        ds = wait_stable(0.5)
        self.log("Ecrans detectes: %s" % ds)
        # Glasses mirrored with another screen (usual setup: a Parsec screen):
        # give them their own area first.
        ds = self._extend_until_split(ds)
        primary, glasses, parsec = classify(ds, self.hint)
        if primary is None:
            raise RuntimeError("Aucun ecran principal detecte.")
        if glasses is None and self.render_on is None:
            status, _ = glasses_status(self.hint)
            if status == "clone_primary":
                raise RuntimeError("Les lunettes dupliquent l'ecran PRINCIPAL du PC, qui sert d'ecran central. "
                                   "Parametres > Affichage : les lunettes doivent etre etendues (ou dupliquer "
                                   "un ecran virtuel Parsec), puis relancez.")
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
                # Re-read after each creation: adding a display can split a
                # mirror and free an existing Parsec output (seen in testing).
                ds = self._extend_until_split(wait_stable(1.0))
                if len(classify(ds, self.hint)[2]) >= NEEDED_VIRTUAL:
                    break
            primary, glasses, parsec = classify(ds, self.hint)
            if glasses is None and self.render_on is None:
                raise RuntimeError("Apres creation des ecrans virtuels, les lunettes ne sont pas un ecran "
                                   "separe: %s" % ds)
        if len(parsec) < NEEDED_VIRTUAL:
            raise RuntimeError("Seulement %d ecran(s) virtuel(s) actif(s)." % len(parsec))
        moves, self.plan = plan_moves(primary, glasses, parsec)
        codes = dsp.apply_layout(moves)
        self.log("Disposition appliquee: %s" % codes)
        ds = wait_stable(1.0)
        self._assign(ds)
        return self.screens

    def _assign(self, ds):
        """Roles come from the planned positions (never list order): with a
        third free Parsec output, parsec[-1] was a parked screen (V0.4 bug)."""
        primary, glasses, parsec = classify(ds, self.hint)
        roles = assign_roles(primary, parsec, getattr(self, "plan", None))
        if roles is None:
            raise RuntimeError("Disposition instable: %s" % ds)
        self.screens = roles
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
