"""RayNeo Spatial V0.3.5: single floating 3DoF screen, isolated IMU process,
gravity-corrected orientation (no pitch/roll drift), adaptive stabilisation,
detailed diagnostics and persistent logs (logs/spatial_*.log).

Usage: py spatial_v035.py [--gl-only] [--display N] [--timeout S] [--duration S]
"""
import ctypes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass
import argparse
import math
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = "V0.3.5"


class Logger:
    """Console + persistent log file, thread safe, never raises."""
    def __init__(self):
        log_dir = ROOT / "logs"
        log_dir.mkdir(exist_ok=True)
        self.path = log_dir / time.strftime("spatial_%Y%m%d_%H%M%S.log")
        self.file = open(self.path, "a", encoding="utf-8", buffering=1)
        self.lock = threading.Lock()
        self.t0 = time.monotonic()

    def __call__(self, text, console=True):
        stamp = "%8.3f " % (time.monotonic() - self.t0)
        with self.lock:
            try:
                self.file.write(stamp + text + "\n")
            except Exception:
                pass
            if console:
                try:
                    print(text, flush=True)
                except Exception:
                    try:
                        print(text.encode("ascii", "replace").decode(), flush=True)
                    except Exception:
                        pass


def draw_progress(progress, color):
    from OpenGL.GL import (glMatrixMode, glLoadIdentity, glOrtho, glDisable, glEnable, glColor3f,
                           glBegin, glEnd, glVertex2f, GL_PROJECTION, GL_MODELVIEW, GL_TEXTURE_2D,
                           GL_QUADS, GL_LINE_LOOP, glClear, GL_COLOR_BUFFER_BIT)
    glClear(GL_COLOR_BUFFER_BIT)
    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()
    glOrtho(0, 1, 0, 1, -1, 1)
    glMatrixMode(GL_MODELVIEW)
    glLoadIdentity()
    glDisable(GL_TEXTURE_2D)
    glColor3f(.5, .5, .5)
    glBegin(GL_LINE_LOOP)
    for x, y in ((.3, .47), (.7, .47), (.7, .53), (.3, .53)):
        glVertex2f(x, y)
    glEnd()
    glColor3f(*color)
    p = max(0.0, min(1.0, progress))
    glBegin(GL_QUADS)
    for x, y in ((.3, .47), (.3 + .4 * p, .47), (.3 + .4 * p, .53), (.3, .53)):
        glVertex2f(x, y)
    glEnd()
    glColor3f(1, 1, 1)
    glEnable(GL_TEXTURE_2D)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gl-only", action="store_true")
    parser.add_argument("--display", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=60.0,
                        help="max seconds to wait for a calibrated pose")
    parser.add_argument("--duration", type=float, default=None,
                        help="auto-quit after N seconds of rendering (automated smoke test)")
    args = parser.parse_args()

    log = Logger()
    log("RayNeo Spatial %s - log: %s" % (VERSION, log.path))
    log("Python %s" % sys.version.split()[0])

    import pygame
    from OpenGL.GL import (glViewport, glClearColor, glEnable, glGenTextures, glBindTexture,
                           glTexParameteri, glClear, glMatrixMode, glLoadIdentity, glLoadMatrixf,
                           glTexImage2D, glBegin, glEnd, glTexCoord2f, glVertex3f, glDeleteTextures,
                           GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_LINEAR,
                           GL_COLOR_BUFFER_BIT, GL_PROJECTION, GL_MODELVIEW, GL_RGBA, GL_BGRA,
                           GL_UNSIGNED_BYTE, GL_QUADS)
    from OpenGL.GLU import gluPerspective
    from airpin.isolated_tracker import IsolatedTracker
    from airpin.window_capture import WindowManager
    from airpin.hotkey_manager import HotkeyManager
    import config

    log("pygame %s, SDL %s" % (pygame.version.ver, ".".join(map(str, pygame.get_sdl_version()))))
    from airpin.stabilizer import QuaternionOneEuro
    # 1 ms Windows timer: the default 15.6 ms granularity makes frame pacing
    # (clock.tick) irregular, which is seen as judder in the glasses.
    winmm = None
    try:
        winmm = ctypes.WinDLL("winmm")
        winmm.timeBeginPeriod(1)
    except Exception:
        winmm = None
    pygame.display.init()
    stab = QuaternionOneEuro(getattr(config, "STABILIZER_MIN_CUTOFF", 0.6),
                             getattr(config, "STABILIZER_BETA", 20.0))
    tracker = IsolatedTracker(log=lambda t: log(t, console=not t.startswith("[IMU-STAT]")),
                              stabilizer=stab)
    tracker.set_stabilize(getattr(config, "STABILIZER_ENABLED", True))
    log("Stabilisation: %s (min_cutoff=%.2f Hz, beta=%.1f) - Ctrl+Alt+S pour basculer"
        % ("ON" if tracker.stabilize else "OFF", stab.min_cutoff, stab.beta))
    log("Correction de gravite: %s (Kp=%.2f, Ki=%.3f)" % (
        "ON" if getattr(config, "GRAVITY_CORRECTION", True) else "OFF",
        getattr(config, "GRAVITY_KP", 0.5), getattr(config, "GRAVITY_KI", 0.05)))
    capture = WindowManager(capture_fps=30)
    keys = HotkeyManager()
    texture = None
    exit_code = 0
    try:
        sizes = pygame.display.get_desktop_sizes()
        log("Ecrans: %s" % sizes)
        if len(sizes) < 2 and not args.gl_only:
            log("Deux ecrans requis. Win+P > Etendre, puis relancez.")
            return 1
        target = args.display
        if target is None:
            target = int(input("Index des lunettes (0, 1, ...) [1]: ") or "1")
        log("Index des lunettes: %d" % target)
        if not 0 <= target < len(sizes):
            raise ValueError("Index invalide")
        if target == 0 and not args.gl_only:
            raise ValueError("Gardez le PC comme ecran principal et choisissez les lunettes secondaires.")
        log("Posez les lunettes IMMOBILES sur une table avant le lancement (ne pas les porter).")
        w, h = sizes[target]
        log("Initialisation OpenGL seule, sans SDK ni capture...")
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 2)
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 1)
        pygame.display.set_mode((w, h), pygame.OPENGL | pygame.DOUBLEBUF | pygame.NOFRAME, display=target)
        pygame.display.set_caption("RayNeo Spatial " + VERSION)
        log("OpenGL initialise (%dx%d sur l'ecran %d)." % (w, h, target))
        glViewport(0, 0, w, h)
        if args.gl_only:
            glClearColor(.15, .55, .25, 1)
            glClear(GL_COLOR_BUFFER_BIT)
            pygame.display.flip()
            log("TEST OPENGL OK : ecran vert pendant 5 secondes.")
            until = time.monotonic() + 5
            while time.monotonic() < until:
                if any(e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE)
                       for e in pygame.event.get()):
                    break
                time.sleep(.02)
            return 0
        glClearColor(0, 0, 0, 1)
        glEnable(GL_TEXTURE_2D)
        texture = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, texture)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        for name in ("quit", "recenter", "toggle_tracking", "invert_yaw", "toggle_pitch",
                     "zoom_in", "zoom_out", "zoom_reset", "toggle_stabilizer"):
            keys.register(name, *config.HOTKEYS[name])

        log("OpenGL pret. Demarrage IMU dans un processus isole.")
        tracker.start()
        deadline = time.monotonic() + args.timeout
        next_report = time.monotonic() + 1
        while not tracker.ready.is_set():
            for e in pygame.event.get():
                if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                    raise KeyboardInterrupt
            if "quit" in keys.poll():
                raise KeyboardInterrupt
            status = tracker.get_status()
            samples = status.get("samples", 0)
            color = (.8, .2, .2) if not samples else (.2, .7, .3)
            draw_progress(status.get("cal_progress", 0.0) if samples else 1.0, color)
            pygame.display.flip()
            now = time.monotonic()
            if now >= next_report:
                next_report = now + 1
                log("[CALIB] " + tracker.describe())
            if not tracker.connected:
                # Let the reader drain the last lines before diagnosing.
                if tracker.reader:
                    tracker.reader.join(timeout=2)
                raise RuntimeError("Le processus IMU s'est arrete avant la calibration.\n"
                                   + tracker.diagnose_failure())
            if now > deadline:
                raise RuntimeError("Aucune orientation calibree apres %.0f s.\n" % args.timeout
                                   + tracker.diagnose_failure())
            time.sleep(.03)
        log("IMU calibre: " + tracker.describe())
        log("Mettez les lunettes, regardez droit devant, puis Ctrl+Alt+R pour recentrer.")
        if not capture.start():
            raise RuntimeError("Capture impossible")
        glClearColor(0, 0, 0, 1)
        clock = pygame.time.Clock()
        zoom = 1.0
        tracking = True
        yaw_sign = 1
        pitch_sign = 1
        last = None
        running = True
        next_report = time.monotonic() + 5
        stall_logged = False
        quit_at = time.monotonic() + args.duration if args.duration else None
        frames = 0
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                    running = False
            pressed = keys.poll()
            if "quit" in pressed: running = False
            if "recenter" in pressed:
                tracker.recenter()
                log("Recentrage.")
            if "toggle_tracking" in pressed: tracking = not tracking
            if "toggle_stabilizer" in pressed:
                tracker.set_stabilize(not tracker.stabilize)
                log("Stabilisation %s." % ("ON" if tracker.stabilize else "OFF"))
            if "invert_yaw" in pressed: yaw_sign *= -1
            if "toggle_pitch" in pressed: pitch_sign *= -1
            if "zoom_in" in pressed: zoom = min(1.8, zoom + .1)
            if "zoom_out" in pressed: zoom = max(.3, zoom - .1)
            if "zoom_reset" in pressed: zoom = 1.0
            if not tracker.connected:
                if tracker.reader:
                    tracker.reader.join(timeout=2)
                log("ERREUR: le processus IMU s'est arrete.\n" + tracker.diagnose_failure())
                exit_code = 3
                break
            now = time.monotonic()
            age = now - tracker.last_pose_time if tracker.last_pose_time else 0
            if age > 1.0 and not stall_logged:
                stall_logged = True
                log("ATTENTION: aucune pose IMU depuis %.1f s. %s" % (age, tracker.describe()))
            elif age < 0.5:
                stall_logged = False
            if now >= next_report:
                next_report = now + 5
                st = tracker.get_status()
                j = tracker.jitter_stats()
                jtxt = ("tremblement (deg/pose) brut med=%.4f p95=%.4f | affiche med=%.4f p95=%.4f"
                        % (j["raw_med"], j["raw_p95"], j["out_med"], j["out_p95"])) if j else "pas de poses"
                log("[RUN] fps=%.0f stab=%s | gravite err=%.2f deg biais appris=%s | %s"
                    % (clock.get_fps(), "ON" if tracker.stabilize else "OFF", st.get("grav_err_deg", 0),
                       st.get("grav_bias_learned"), jtxt))
                log("[RUN] " + tracker.describe(), console=False)
            frame = capture.slot.pixel_data
            glClear(GL_COLOR_BUFFER_BIT)
            glMatrixMode(GL_PROJECTION)
            glLoadIdentity()
            vfov = math.degrees(2 * math.atan(math.tan(math.radians(config.FOV_HORIZONTAL_DEG / 2)) / (w / h)))
            gluPerspective(vfov, w / h, .05, 100)
            glMatrixMode(GL_MODELVIEW)
            glLoadIdentity()
            if tracking:
                # OpenGL expects column-major memory, not numpy row-major.
                glLoadMatrixf(tracker.get_view_matrix(yaw_sign, pitch_sign).flatten(order='F'))
            if frame is not None:
                fh, fw = frame.shape[:2]
                glBindTexture(GL_TEXTURE_2D, texture)
                if frame is not last:
                    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, fw, fh, 0, GL_BGRA, GL_UNSIGNED_BYTE, frame)
                    last = frame
                distance = 3.0
                half_w = distance * math.tan(math.radians(config.FOV_HORIZONTAL_DEG / 2)) * .72 * zoom
                half_h = half_w * fh / fw
                glBegin(GL_QUADS)
                for u, v, x, y in [(0, 1, -half_w, -half_h), (1, 1, half_w, -half_h),
                                   (1, 0, half_w, half_h), (0, 0, -half_w, half_h)]:
                    glTexCoord2f(u, v)
                    glVertex3f(x, y, -distance)
                glEnd()
            pygame.display.flip()
            clock.tick(60)
            frames += 1
            if quit_at is not None and time.monotonic() > quit_at:
                log("Duree de test atteinte: %d images rendues, %d poses recues." % (frames, tracker.pose_count))
                running = False
    except KeyboardInterrupt:
        log("Arret demande par l'utilisateur.")
    except Exception as exc:
        import traceback
        log("ERREUR: %s" % exc)
        log(traceback.format_exc(), console=False)
        exit_code = 2
    finally:
        try:
            keys.unregister_all()
            capture.stop()
        except Exception as exc:
            log("Erreur a l'arret de la capture: %r" % exc)
        tracker.stop()
        log("Etat final IMU: " + tracker.describe())
        if texture is not None:
            try:
                glDeleteTextures([texture])
            except Exception:
                pass
        pygame.quit()
        if winmm is not None:
            try:
                winmm.timeEndPeriod(1)
            except Exception:
                pass
        log("Log complet: %s" % log.path)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
