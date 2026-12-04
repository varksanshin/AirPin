"""RayNeo Spatial V0.4: three independent screens anchored in space.

    [ left: Parsec virtual ][ centre: PC screen ][ right: Parsec virtual ]

Windows sees three real monitors: drag windows between them as usual. The
glasses show the three panels on an arc; head tracking from V0.3.5 (isolated
IMU process, gravity correction, adaptive stabilisation).

Usage: py spatial_v04.py [--timeout S] [--duration S] [--render-on \\\\.\\DISPLAYn]
"""
import ctypes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass
import argparse
import math
import os
import sys
import time

from spatial_v035 import Logger, draw_progress

VERSION = "V0.4"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--render-on", default=None,
                        help="debug: render on this display instead of the glasses")
    args = parser.parse_args()

    log = Logger()
    log("RayNeo Spatial %s - log: %s" % (VERSION, log.path))
    import config
    from airpin.display_client import DisplayClient
    from airpin.panel_layout import layout, visible
    from airpin.multi_capture import ScreenFeed
    from airpin.isolated_tracker import IsolatedTracker
    from airpin.stabilizer import QuaternionOneEuro
    from airpin.hotkey_manager import HotkeyManager

    winmm = None
    try:
        winmm = ctypes.WinDLL("winmm")
        winmm.timeBeginPeriod(1)
    except Exception:
        winmm = None

    ws = DisplayClient(log=log, render_on=args.render_on)
    feeds = {}
    tracker = None
    keys = HotkeyManager()
    textures = {}
    exit_code = 0
    pygame = None
    try:
        # 1. Topology changes FIRST (no GL window, no SDK yet).
        log("Preparation des 3 ecrans (Parsec + ecran du PC) dans un processus separe...")
        screens = ws.start()
        g = ws.glasses
        if g is None:
            raise RuntimeError("Ecran de rendu introuvable.")
        log("Rendu sur %s" % g)

        # 2. OpenGL window exactly on the glasses display.
        os.environ["SDL_VIDEO_WINDOW_POS"] = "%d,%d" % (g.x, g.y)
        import pygame as _pg
        pygame = _pg
        from OpenGL.GL import (glViewport, glClearColor, glEnable, glGenTextures, glBindTexture,
                               glTexParameteri, glClear, glMatrixMode, glLoadIdentity, glLoadMatrixf,
                               glTexImage2D, glTexSubImage2D, glBegin, glEnd, glTexCoord2f, glVertex3f,
                               glDeleteTextures, glPushMatrix, glPopMatrix, glRotatef, glColor3f,
                               glDisable, glLineWidth,
                               GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_LINEAR,
                               GL_COLOR_BUFFER_BIT, GL_PROJECTION, GL_MODELVIEW, GL_RGBA, GL_BGRA,
                               GL_UNSIGNED_BYTE, GL_QUADS, GL_LINE_LOOP, GL_TEXTURE_WRAP_S,
                               GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        from OpenGL.GLU import gluPerspective
        pygame.display.init()
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 2)
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 1)
        pygame.display.set_mode((g.w, g.h), pygame.OPENGL | pygame.DOUBLEBUF | pygame.NOFRAME)
        pygame.display.set_caption("RayNeo Spatial " + VERSION)
        hwnd = pygame.display.get_wm_info().get("window")
        if hwnd:
            user32 = ctypes.windll.user32
            user32.MoveWindow.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                          ctypes.c_int, ctypes.c_bool]
            user32.MoveWindow(ctypes.c_void_p(hwnd), g.x, g.y, g.w, g.h, True)
        log("OpenGL initialise sur l'ecran des lunettes (%dx%d @ %d,%d)." % (g.w, g.h, g.x, g.y))
        w, h = g.w, g.h
        glViewport(0, 0, w, h)
        glClearColor(0, 0, 0, 1)
        glEnable(GL_TEXTURE_2D)
        for role, d in screens.items():
            tex = glGenTextures(1)
            glBindTexture(GL_TEXTURE_2D, tex)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, d.w, d.h, 0, GL_BGRA, GL_UNSIGNED_BYTE, None)
            textures[role] = [tex, -1]
        for name in ("quit", "recenter", "toggle_tracking", "invert_yaw", "toggle_pitch",
                     "zoom_in", "zoom_out", "zoom_reset", "toggle_stabilizer"):
            keys.register(name, *config.HOTKEYS[name])

        # 3. IMU in its isolated, single-threaded process.
        stab = QuaternionOneEuro(config.STABILIZER_MIN_CUTOFF, config.STABILIZER_BETA)
        tracker = IsolatedTracker(log=lambda t: log(t, console=not t.startswith("[IMU-STAT]")), stabilizer=stab)
        tracker.set_stabilize(config.STABILIZER_ENABLED)
        log("Demarrage IMU (lunettes posees immobiles)...")
        tracker.start()
        deadline = time.monotonic() + args.timeout
        next_report = time.monotonic() + 1
        while not tracker.ready.is_set():
            for e in pygame.event.get():
                if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                    raise KeyboardInterrupt
            if "quit" in keys.poll():
                raise KeyboardInterrupt
            st = tracker.get_status()
            samples = st.get("samples", 0)
            draw_progress(st.get("cal_progress", 0.0) if samples else 1.0,
                          (.8, .2, .2) if not samples else (.2, .7, .3))
            pygame.display.flip()
            now = time.monotonic()
            if now >= next_report:
                next_report = now + 1
                log("[CALIB] " + tracker.describe())
            if not tracker.connected:
                if tracker.reader:
                    tracker.reader.join(timeout=2)
                raise RuntimeError("Le processus IMU s'est arrete.\n" + tracker.diagnose_failure())
            if now > deadline:
                raise RuntimeError("Aucune orientation calibree apres %.0f s.\n" % args.timeout
                                   + tracker.diagnose_failure())
            time.sleep(.03)
        log("IMU calibre. Mettez les lunettes, regardez l'ecran central, puis Ctrl+Alt+R.")

        # 4. Captures.
        for role, d in screens.items():
            feeds[role] = ScreenFeed(role, d.rect, getattr(config, "CAPTURE_FPS", 30))
            feeds[role].start()
        glEnable(GL_TEXTURE_2D)
        aspects = {role: d.h / d.w for role, d in screens.items()}

        zoom, tracking, yaw_sign, pitch_sign = 1.0, True, 1, 1

        def make_layout(zoom, arc_pitch):
            """Panel angles depend on the arc height (V0.4.4: overlap when looking down)."""
            g = layout(config.PANELS, config.FOV_HORIZONTAL_DEG, aspects, zoom,
                       config.PANEL_GAP_DEG, config.PANEL_BASE_WIDTH_FRACTION, arc_pitch)
            log("Panneaux (arc %.1f deg): " % arc_pitch
                + ", ".join("%s yaw=%.1f deg hauteur=%.1f d=%.1fm largeur=%.2fm"
                            % (p.screen, p.yaw_deg, p.elevation_deg, p.distance, 2 * p.half_w) for p in g))
            return g

        layout_key = (zoom, 0.0)
        geoms = make_layout(*layout_key)
        vfov = math.degrees(2 * math.atan(math.tan(math.radians(config.FOV_HORIZONTAL_DEG / 2)) / (w / h)))
        clock = pygame.time.Clock()
        running = True
        quit_at = time.monotonic() + args.duration if args.duration else None
        next_report = time.monotonic() + 5
        frames = uploads = 0
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                    running = False
            pressed = keys.poll()
            if "quit" in pressed: running = False
            if "recenter" in pressed:
                tracker.recenter()
                log("Recentrage (niveau, hauteur de l arc %.1f deg)." % tracker.arc_pitch_deg)
            if "toggle_tracking" in pressed: tracking = not tracking
            if "invert_yaw" in pressed: yaw_sign *= -1
            if "toggle_pitch" in pressed: pitch_sign *= -1
            if "toggle_stabilizer" in pressed:
                tracker.set_stabilize(not tracker.stabilize)
                log("Stabilisation %s." % ("ON" if tracker.stabilize else "OFF"))
            if pressed & {"zoom_in", "zoom_out", "zoom_reset"}:
                if "zoom_in" in pressed: zoom = min(1.8, zoom + .1)
                if "zoom_out" in pressed: zoom = max(.3, zoom - .1)
                if "zoom_reset" in pressed: zoom = 1.0
            if not tracker.connected:
                if tracker.reader:
                    tracker.reader.join(timeout=2)
                log("ERREUR: le processus IMU s'est arrete.\n" + tracker.diagnose_failure())
                exit_code = 3
                break

            glClear(GL_COLOR_BUFFER_BIT)
            glMatrixMode(GL_PROJECTION)
            glLoadIdentity()
            gluPerspective(vfov, w / h, .05, 100)
            glMatrixMode(GL_MODELVIEW)
            glLoadIdentity()
            forward = (0.0, 0.0, -1.0)
            if tracking:
                view = tracker.get_view_matrix(yaw_sign, pitch_sign)
                glLoadMatrixf(view.flatten(order='F'))
                fw = view[:3, :3].T @ [0.0, 0.0, -1.0]
                forward = (float(fw[0]), float(fw[1]), float(fw[2]))
            arc_pitch = round(tracker.arc_pitch_deg * pitch_sign, 3) if tracking else 0.0
            if (zoom, arc_pitch) != layout_key:
                layout_key = (zoom, arc_pitch)
                geoms = make_layout(*layout_key)
            for p in geoms:
                feed = feeds.get(p.screen)
                if feed is None:
                    continue
                in_view = visible(p, forward, config.FOV_HORIZONTAL_DEG)
                feed.set_active(in_view)
                if not in_view:
                    continue
                tex = textures[p.screen]
                glBindTexture(GL_TEXTURE_2D, tex[0])
                if feed.frame_id != tex[1] and feed.frame is not None:
                    fh, fwid = feed.frame.shape[:2]
                    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, fwid, fh, GL_BGRA, GL_UNSIGNED_BYTE, feed.frame)
                    tex[1] = feed.frame_id
                    uploads += 1
                glPushMatrix()
                glRotatef(p.yaw_deg, 0, 1, 0)
                glRotatef(p.elevation_deg, 1, 0, 0)
                glColor3f(1, 1, 1)
                glBegin(GL_QUADS)
                for u, v, x, y in [(0, 1, -p.half_w, -p.half_h), (1, 1, p.half_w, -p.half_h),
                                   (1, 0, p.half_w, p.half_h), (0, 0, -p.half_w, p.half_h)]:
                    glTexCoord2f(u, v)
                    glVertex3f(x, y, -p.distance)
                glEnd()
                # thin frame; brighter on the screen that holds the mouse cursor
                glDisable(GL_TEXTURE_2D)
                glLineWidth(2.0 if feed.cursor_here else 1.0)
                glColor3f(*((.35, .7, 1.0) if feed.cursor_here else (.25, .25, .25)))
                glBegin(GL_LINE_LOOP)
                for x, y in ((-p.half_w, -p.half_h), (p.half_w, -p.half_h), (p.half_w, p.half_h), (-p.half_w, p.half_h)):
                    glVertex3f(x, y, -p.distance)
                glEnd()
                glColor3f(1, 1, 1)
                glEnable(GL_TEXTURE_2D)
                glPopMatrix()
            pygame.display.flip()
            clock.tick(60)
            frames += 1
            now = time.monotonic()
            if now >= next_report:
                next_report = now + 5
                j = tracker.jitter_stats()
                log("[RUN] fps=%.0f uploads/s=%.0f | capture %s | tremblement affiche med=%s"
                    % (clock.get_fps(), uploads / 5.0,
                       " ".join("%s=%.0ffps/%.0fms%s" % (r, f.fps, f.grab_ms, "" if not f.error else "(ERR %s)" % f.error)
                                for r, f in feeds.items()),
                       "%.4f" % j["out_med"] if j else "-"))
                uploads = 0
            if quit_at is not None and now > quit_at:
                log("Duree de test atteinte: %d images." % frames)
                running = False
    except KeyboardInterrupt:
        log("Arret demande par l'utilisateur.")
    except Exception as exc:
        import traceback
        log("ERREUR: %s" % exc)
        log(traceback.format_exc(), console=False)
        exit_code = 2
    finally:
        keys.unregister_all()
        for f in feeds.values():
            f.stop()
        if tracker is not None:
            tracker.stop()
            log("Etat final IMU: " + tracker.describe())
        if pygame is not None:
            try:
                from OpenGL.GL import glDeleteTextures
                if textures:
                    glDeleteTextures([t[0] for t in textures.values()])
            except Exception:
                pass
            pygame.quit()
        try:
            ws.stop()
        except Exception as exc:
            log("Erreur restauration des ecrans: %r" % exc)
        if winmm is not None:
            winmm.timeEndPeriod(1)
        log("Log complet: %s" % log.path)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
