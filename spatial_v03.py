"""Experimental single-panel 3DoF viewer; Windows extended desktop required."""
import ctypes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass
import math
import time
import sys
import pygame
from OpenGL.GL import *
from OpenGL.GLU import gluPerspective
from airpin.isolated_tracker import IsolatedTracker
from airpin.window_capture import WindowManager
from airpin.hotkey_manager import HotkeyManager
import config

def main():
    pygame.display.init()
    tracker = IsolatedTracker()
    capture = WindowManager(capture_fps=30)
    keys = HotkeyManager()
    texture = None
    try:
        sizes = pygame.display.get_desktop_sizes()
        if len(sizes) < 2:
            print("Deux ecrans requis. Win+P > Etendre, puis relancez.")
            return
        print("Ecrans:", sizes)
        target = int(input("Index des lunettes (0, 1, ...): ") or "1")
        if not 0 <= target < len(sizes):
            raise ValueError("Index invalide")
        # Capture module captures Windows primary only.
        if target == 0:
            raise ValueError("Gardez le PC comme ecran principal et choisissez les lunettes secondaires.")
        print("Posez les lunettes immobiles avant le lancement.", flush=True)
        w,h = sizes[target]
        print('Initialisation OpenGL seule, sans SDK ni capture...', flush=True)
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 2)
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 1)
        pygame.display.set_mode((w,h), pygame.OPENGL | pygame.DOUBLEBUF | pygame.NOFRAME, display=target)
        print('OpenGL initialise.', flush=True)
        pygame.display.set_caption("RayNeo Spatial V0.3.3")
        glViewport(0,0,w,h)
        if "--gl-only" in sys.argv:
            glClearColor(.15,.55,.25,1)
            glClear(GL_COLOR_BUFFER_BIT)
            pygame.display.flip()
            print("TEST OPENGL OK : ecran vert pendant 5 secondes.",flush=True)
            until=time.monotonic()+5
            while time.monotonic()<until:
                if any(e.type==pygame.QUIT or (e.type==pygame.KEYDOWN and e.key==pygame.K_ESCAPE) for e in pygame.event.get()):
                    break
                time.sleep(.02)
            return
        glClearColor(0,0,0,1)
        glEnable(GL_TEXTURE_2D)
        texture = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D,texture)
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR)
        for name in ("quit","recenter","toggle_tracking","invert_yaw","toggle_pitch","zoom_in","zoom_out","zoom_reset"):
            keys.register(name,*config.HOTKEYS[name])
        print("OpenGL pret. Demarrage IMU dans un processus isole.",flush=True)
        tracker.start()
        deadline=time.monotonic()+35
        while not tracker.ready.is_set():
            pygame.event.pump()
            if not tracker.connected or time.monotonic()>deadline:
                raise RuntimeError("IMU indisponible ou calibration expiree")
            time.sleep(.02)
        print("Mettez les lunettes, regardez droit devant, puis Ctrl+Alt+R.",flush=True)
        # Start capture only after the GL context and display are ready.
        if not capture.start():
            raise RuntimeError('Capture impossible')
        clock = pygame.time.Clock()
        zoom=1.0
        tracking=True
        yaw_sign=1
        pitch_sign=1
        last=None
        running=True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                    running=False
            pressed=keys.poll()
            if "quit" in pressed: running=False
            if "recenter" in pressed: tracker.recenter()
            if "toggle_tracking" in pressed: tracking=not tracking
            if "invert_yaw" in pressed: yaw_sign *= -1
            if "toggle_pitch" in pressed: pitch_sign *= -1
            if "zoom_in" in pressed: zoom=min(1.8,zoom+.1)
            if "zoom_out" in pressed: zoom=max(.3,zoom-.1)
            if "zoom_reset" in pressed: zoom=1.0
            if not tracker.connected: break
            frame=capture.slot.pixel_data
            glClear(GL_COLOR_BUFFER_BIT)
            glMatrixMode(GL_PROJECTION)
            glLoadIdentity()
            vfov=math.degrees(2*math.atan(math.tan(math.radians(config.FOV_HORIZONTAL_DEG/2))/(w/h)))
            gluPerspective(vfov,w/h,.05,100)
            glMatrixMode(GL_MODELVIEW)
            glLoadIdentity()
            if tracking:
                # OpenGL expects column-major memory, not numpy row-major.
                glLoadMatrixf(tracker.get_view_matrix(yaw_sign,pitch_sign).flatten(order='F'))
            if frame is not None:
                fh,fw=frame.shape[:2]
                glBindTexture(GL_TEXTURE_2D,texture)
                if frame is not last:
                    glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA,fw,fh,0,GL_BGRA,GL_UNSIGNED_BYTE,frame)
                    last=frame
                distance=3.0
                half_w=distance*math.tan(math.radians(config.FOV_HORIZONTAL_DEG/2))*.72*zoom
                half_h=half_w*fh/fw
                glBegin(GL_QUADS)
                for u,v,x,y in [(0,1,-half_w,-half_h),(1,1,half_w,-half_h),(1,0,half_w,half_h),(0,0,-half_w,half_h)]:
                    glTexCoord2f(u,v)
                    glVertex3f(x,y,-distance)
                glEnd()
            pygame.display.flip()
            clock.tick(60)
    finally:
        keys.unregister_all()
        capture.stop()
        tracker.stop()
        if texture is not None: glDeleteTextures([texture])
        pygame.quit()

if __name__ == "__main__":
    main()
