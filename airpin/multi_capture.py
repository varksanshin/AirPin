"""Per-monitor screen capture (V0.4): one thread and one persistent DIB
section per screen, Windows cursor drawn into the frame (real shape), the
system cursor itself is never modified.

Measured on the target laptop: ~20 ms per 1080p grab, two screens in
parallel ~27 ms per round (old capture_screen: 35-55 ms, allocations each call).
"""
import ctypes
import ctypes.wintypes as wt
import threading
import time
import numpy as np

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
H = ctypes.c_void_p

user32.GetDC.argtypes = [H]
user32.GetDC.restype = H
user32.ReleaseDC.argtypes = [H, H]
user32.ReleaseDC.restype = ctypes.c_int
gdi32.CreateCompatibleDC.argtypes = [H]
gdi32.CreateCompatibleDC.restype = H
gdi32.SelectObject.argtypes = [H, H]
gdi32.SelectObject.restype = H
gdi32.DeleteObject.argtypes = [H]
gdi32.DeleteObject.restype = wt.BOOL
gdi32.DeleteDC.argtypes = [H]
gdi32.DeleteDC.restype = wt.BOOL
gdi32.BitBlt.argtypes = [H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, H,
                         ctypes.c_int, ctypes.c_int, wt.DWORD]
gdi32.BitBlt.restype = wt.BOOL
gdi32.CreateDIBSection.argtypes = [H, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
                                   H, wt.DWORD]
gdi32.CreateDIBSection.restype = H
gdi32.GdiFlush.restype = wt.BOOL

SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
CURSOR_SHOWING = 0x1
DI_NORMAL = 0x3


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


class CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hCursor", H), ("ptScreenPos", wt.POINT)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", H), ("hbmColor", H)]


user32.GetCursorInfo.argtypes = [ctypes.POINTER(CURSORINFO)]
user32.GetCursorInfo.restype = wt.BOOL
user32.GetIconInfo.argtypes = [H, ctypes.POINTER(ICONINFO)]
user32.GetIconInfo.restype = wt.BOOL
user32.DrawIconEx.argtypes = [H, ctypes.c_int, ctypes.c_int, H, ctypes.c_int, ctypes.c_int,
                              ctypes.c_uint, H, ctypes.c_uint]
user32.DrawIconEx.restype = wt.BOOL

_hotspots = {}


def cursor_state():
    """(x, y, hcursor, hotspot_x, hotspot_y) in desktop pixels, or None if hidden."""
    ci = CURSORINFO()
    ci.cbSize = ctypes.sizeof(ci)
    if not user32.GetCursorInfo(ctypes.byref(ci)) or not ci.flags & CURSOR_SHOWING or not ci.hCursor:
        return None
    hs = _hotspots.get(ci.hCursor)
    if hs is None:
        ii = ICONINFO()
        if user32.GetIconInfo(ci.hCursor, ctypes.byref(ii)):
            hs = (ii.xHotspot, ii.yHotspot)
            for bmp in (ii.hbmMask, ii.hbmColor):     # GetIconInfo creates copies we must free
                if bmp:
                    gdi32.DeleteObject(bmp)
        else:
            hs = (0, 0)
        _hotspots[ci.hCursor] = hs
    return ci.ptScreenPos.x, ci.ptScreenPos.y, ci.hCursor, hs[0], hs[1]


class Grabber:
    """Persistent GDI objects for one screen rectangle."""

    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = int(x), int(y), int(w), int(h)
        self.screen_dc = user32.GetDC(None)
        if not self.screen_dc:
            raise OSError("GetDC failed")
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)
        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(bi)
        bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = self.w, -self.h, 1, 32
        self.bits = ctypes.c_void_p()
        self.bitmap = gdi32.CreateDIBSection(self.mem_dc, ctypes.byref(bi), 0, ctypes.byref(self.bits), None, 0)
        if not self.mem_dc or not self.bitmap or not self.bits.value:
            self.close()
            raise OSError("CreateDIBSection failed")
        self.old = gdi32.SelectObject(self.mem_dc, self.bitmap)
        buf = (ctypes.c_uint8 * (self.w * self.h * 4)).from_address(self.bits.value)
        self.view = np.ctypeslib.as_array(buf).reshape(self.h, self.w, 4)

    def grab(self, draw_cursor=True):
        if not gdi32.BitBlt(self.mem_dc, 0, 0, self.w, self.h, self.screen_dc, self.x, self.y, SRCCOPY):
            return None, False
        on_screen = False
        if draw_cursor:
            c = cursor_state()
            if c is not None:
                cx, cy, hcur, hx, hy = c
                if self.x <= cx < self.x + self.w and self.y <= cy < self.y + self.h:
                    on_screen = True
                    user32.DrawIconEx(self.mem_dc, cx - self.x - hx, cy - self.y - hy, hcur, 0, 0, 0, None, DI_NORMAL)
        gdi32.GdiFlush()
        frame = self.view.copy()
        frame[..., 3] = 255          # GDI leaves alpha undefined
        return frame, on_screen

    def close(self):
        if getattr(self, "old", None) and self.mem_dc:
            gdi32.SelectObject(self.mem_dc, self.old)
            self.old = None
        if getattr(self, "bitmap", None):
            gdi32.DeleteObject(self.bitmap)
            self.bitmap = None
        if getattr(self, "mem_dc", None):
            gdi32.DeleteDC(self.mem_dc)
            self.mem_dc = None
        if getattr(self, "screen_dc", None):
            user32.ReleaseDC(None, self.screen_dc)
            self.screen_dc = None


class ScreenFeed:
    """Background capture of one screen. Latest frame in .frame (BGRA)."""

    def __init__(self, name, rect, fps=30):
        self.name = name
        self.rect = tuple(int(v) for v in rect)
        self.fps_active = float(fps)
        self.fps_idle = 2.0            # panel out of view: keep it roughly fresh only
        self.active = True
        self.interval = 1.0 / fps
        self.frame = None
        self.frame_id = 0
        self.cursor_here = False
        self.error = None
        self.grab_ms = 0.0
        self._running = False
        self._thread = None
        self._count = 0
        self._t0 = None

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="capture-" + self.name, daemon=True)
        self._thread.start()

    def _loop(self):
        grabber = None
        try:
            grabber = Grabber(*self.rect)
            self._t0 = time.monotonic()
            next_t = time.monotonic()
            while self._running:
                t = time.perf_counter()
                frame, here = grabber.grab()
                self.grab_ms = 0.9 * self.grab_ms + 0.1 * (time.perf_counter() - t) * 1000
                if frame is not None:
                    self.frame = frame
                    self.cursor_here = here
                    self.frame_id += 1
                    self._count += 1
                next_t += 1.0 / (self.fps_active if self.active else self.fps_idle)
                delay = next_t - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                else:
                    next_t = time.monotonic()
        except Exception as exc:
            self.error = repr(exc)
        finally:
            if grabber:
                grabber.close()

    def set_active(self, active):
        self.active = bool(active)

    @property
    def fps(self):
        """Capture rate since the previous call (resets the counter)."""
        if not self._t0:
            return 0.0
        now = time.monotonic()
        rate = self._count / max(1e-6, now - self._t0)
        self._count, self._t0 = 0, now
        return rate

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
