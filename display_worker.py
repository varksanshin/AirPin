"""Display topology helper process (V0.4).

All Windows display-topology work (Parsec virtual displays, positions,
restore) happens HERE, never in the OpenGL process: EnumDisplayDevicesW
crashed (access violation) in testing while Windows was re-numbering
displays. If this process dies, the 3D viewer is unaffected; if the viewer
dies, this process sees EOF on stdin and cleans up.

Protocol (stdout): "SCREENS {json}" once ready, "ERROR <text>", free text.
stdin: any line or EOF -> remove created displays, restore layout, exit.

State file logs/display_state.json lets `py display_worker.py --restore`
repair everything after a hard crash.
"""
import ctypes
import faulthandler
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
STATE = ROOT / "logs" / "display_state.json"


def out(text):
    print(text, flush=True)


def save_state(ws):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps({"created": list(ws.vdd.created), "saved": ws.saved,
                                 "time": time.time()}), encoding="utf-8")


def restore_from_state():
    from airpin.workspace import Workspace
    from airpin.parsec_vdd import open_device, ioctl, IOCTL_REMOVE, kernel32
    if not STATE.exists():
        out("Rien a restaurer.")
        return 0
    state = json.loads(STATE.read_text(encoding="utf-8"))
    if state.get("created"):
        h = open_device()
        if h:
            for idx in state["created"]:
                ioctl(h, IOCTL_REMOVE, bytes([(idx >> 8) & 0xFF, idx & 0xFF]), timeout_ms=15000)
                out("Ecran virtuel %d supprime." % idx)
            kernel32.CloseHandle(h)
    ws = Workspace(log=out)
    ws.saved = state.get("saved", {})
    removed = len(state.get("created", []))
    if not ws.restore_topology(removed):
        ws.restore_positions(expected_removed=removed)
    STATE.unlink()
    return 0


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    STATE.parent.mkdir(exist_ok=True)
    faulthandler.enable(file=open(ROOT / "logs" / time.strftime("display_crash_%Y%m%d_%H%M%S.txt"), "w"),
                        all_threads=True)
    if "--restore" in sys.argv:
        return restore_from_state()
    if STATE.exists():
        out("Etat precedent non restaure detecte: restauration d'abord.")
        restore_from_state()

    from airpin.workspace import Workspace
    render_on = None
    if "--render-on" in sys.argv:
        render_on = sys.argv[sys.argv.index("--render-on") + 1]
    ws = Workspace(log=out, render_on=render_on)
    ws.persist = lambda: save_state(ws)   # state written before every change
    code = 0
    try:
        screens = ws.setup()
        save_state(ws)
        payload = {role: list(d.rect) for role, d in screens.items()}
        payload["glasses"] = list(ws.glasses.rect) if ws.glasses else None
        out("SCREENS " + json.dumps(payload))
        sys.stdin.readline()          # wait for stop request or parent death (EOF)
        out("Arret demande.")
    except Exception as exc:
        out("ERROR " + str(exc).replace("\n", " "))
        code = 2
    finally:
        try:
            ws.teardown()
            if STATE.exists():
                STATE.unlink()
        except Exception as exc:
            out("Erreur pendant la restauration: %r (relancer: py display_worker.py --restore)" % exc)
            code = code or 3
        out("DISPLAY WORKER EXIT code=%d" % code)
        sys.stdout.flush()
        os._exit(code)


if __name__ == "__main__":
    sys.exit(main())
