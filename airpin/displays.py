"""Windows display topology helpers (V0.4), fully typed for 64-bit ctypes.

- list_displays(): active displays with device name, position, size, kind
  ("primary", "parsec", "glasses", "other").
- snapshot() / restore(): save and restore the layout we modify.
- apply_layout({device: (x, y)}): move several displays in one staged batch.
"""
import ctypes
import ctypes.wintypes as wt
import time

user32 = ctypes.WinDLL("user32", use_last_error=True)

ENUM_CURRENT_SETTINGS = -1
DISPLAY_DEVICE_ATTACHED_TO_DESKTOP = 0x1
DISPLAY_DEVICE_PRIMARY_DEVICE = 0x4
DM_POSITION = 0x20
DM_PELSWIDTH = 0x80000
DM_PELSHEIGHT = 0x100000
CDS_UPDATEREGISTRY = 0x1
CDS_NORESET = 0x10000000
DISP_CHANGE_SUCCESSFUL = 0


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("DeviceName", ctypes.c_wchar * 32),
                ("DeviceString", ctypes.c_wchar * 128), ("StateFlags", wt.DWORD),
                ("DeviceID", ctypes.c_wchar * 128), ("DeviceKey", ctypes.c_wchar * 128)]


class DEVMODEW(ctypes.Structure):
    """Exact display variant of DEVMODEW (sizeof == 220)."""
    _fields_ = [
        ("dmDeviceName", ctypes.c_wchar * 32),
        ("dmSpecVersion", wt.WORD), ("dmDriverVersion", wt.WORD),
        ("dmSize", wt.WORD), ("dmDriverExtra", wt.WORD),
        ("dmFields", wt.DWORD),
        ("dmPositionX", ctypes.c_long), ("dmPositionY", ctypes.c_long),
        ("dmDisplayOrientation", wt.DWORD), ("dmDisplayFixedOutput", wt.DWORD),
        ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", ctypes.c_wchar * 32),
        ("dmLogPixels", wt.WORD),
        ("dmBitsPerPel", wt.DWORD), ("dmPelsWidth", wt.DWORD), ("dmPelsHeight", wt.DWORD),
        ("dmDisplayFlags", wt.DWORD), ("dmDisplayFrequency", wt.DWORD),
        ("dmICMMethod", wt.DWORD), ("dmICMIntent", wt.DWORD), ("dmMediaType", wt.DWORD),
        ("dmDitherType", wt.DWORD), ("dmReserved1", wt.DWORD), ("dmReserved2", wt.DWORD),
        ("dmPanningWidth", wt.DWORD), ("dmPanningHeight", wt.DWORD),
    ]


assert ctypes.sizeof(DEVMODEW) == 220

user32.EnumDisplayDevicesW.argtypes = [wt.LPCWSTR, wt.DWORD, ctypes.POINTER(DISPLAY_DEVICEW), wt.DWORD]
user32.EnumDisplayDevicesW.restype = wt.BOOL
user32.EnumDisplaySettingsW.argtypes = [wt.LPCWSTR, wt.DWORD, ctypes.POINTER(DEVMODEW)]
user32.EnumDisplaySettingsW.restype = wt.BOOL
user32.ChangeDisplaySettingsExW.argtypes = [wt.LPCWSTR, ctypes.POINTER(DEVMODEW), wt.HWND,
                                            wt.DWORD, ctypes.c_void_p]
user32.ChangeDisplaySettingsExW.restype = ctypes.c_long

# Monitor IDs of the RayNeo glasses can be overridden in config if needed.
GLASSES_HINTS = ("TCL03D4", "TCL", "RAYNEO")   # RayNeo Air 4 Pro EDID = TCL03D4 ("SmartGlasses")


class Display:
    def __init__(self, device, adapter, monitor, monitor_id, flags, x, y, w, h, hz):
        self.device, self.adapter, self.monitor = device, adapter, monitor
        self.monitor_id, self.flags = monitor_id, flags
        self.x, self.y, self.w, self.h, self.hz = x, y, w, h, hz

    @property
    def primary(self):
        return bool(self.flags & DISPLAY_DEVICE_PRIMARY_DEVICE)

    @property
    def parsec(self):
        return "Parsec" in self.adapter or "PSCCDD" in self.monitor_id.upper()

    @property
    def rect(self):
        return (self.x, self.y, self.w, self.h)

    def __repr__(self):
        kind = "primary" if self.primary else ("parsec" if self.parsec else "other")
        return "<%s %s %dx%d@(%d,%d) %s [%s]>" % (self.device, kind, self.w, self.h, self.x, self.y,
                                                  self.monitor, self.monitor_id[:24])


def _devmode(device):
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(DEVMODEW)
    if not user32.EnumDisplaySettingsW(device, ENUM_CURRENT_SETTINGS & 0xFFFFFFFF, ctypes.byref(dm)):
        return None
    return dm


def list_displays():
    result = []
    i = 0
    while True:
        dd = DISPLAY_DEVICEW()
        dd.cb = ctypes.sizeof(dd)
        if not user32.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
            break
        i += 1
        if not dd.StateFlags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP:
            continue
        mon = DISPLAY_DEVICEW()
        mon.cb = ctypes.sizeof(mon)
        user32.EnumDisplayDevicesW(dd.DeviceName, 0, ctypes.byref(mon), 0)
        dm = _devmode(dd.DeviceName)
        if dm is None:
            continue
        result.append(Display(dd.DeviceName, dd.DeviceString, mon.DeviceString, mon.DeviceID,
                              dd.StateFlags, dm.dmPositionX, dm.dmPositionY, dm.dmPelsWidth,
                              dm.dmPelsHeight, dm.dmDisplayFrequency))
    return result


def find_glasses(displays, hint=None):
    """The glasses: explicit hint (device name or monitor id substring), else the
    single non-primary, non-Parsec display."""
    if hint:
        for d in displays:
            if hint.upper() in d.device.upper() or hint.upper() in d.monitor_id.upper():
                return d
    candidates = [d for d in displays if not d.primary and not d.parsec]
    named = [d for d in candidates if any(h in d.monitor_id.upper() for h in GLASSES_HINTS)]
    if len(named) == 1:
        return named[0]
    return candidates[0] if len(candidates) == 1 else None


def snapshot():
    return {d.device: (d.x, d.y) for d in list_displays()}


def apply_layout(positions):
    """positions: {device_name: (x, y)}. Staged then applied at once.
    Returns {device: DISP_CHANGE code}."""
    codes = {}
    for device, (x, y) in positions.items():
        dm = _devmode(device)
        if dm is None:
            codes[device] = None
            continue
        dm.dmPositionX, dm.dmPositionY = int(x), int(y)
        dm.dmFields = DM_POSITION
        codes[device] = user32.ChangeDisplaySettingsExW(device, ctypes.byref(dm), None,
                                                        CDS_UPDATEREGISTRY | CDS_NORESET, None)
    codes["apply"] = user32.ChangeDisplaySettingsExW(None, None, None, 0, None)
    return codes


def restore(saved):
    current = {d.device for d in list_displays()}
    return apply_layout({k: v for k, v in saved.items() if k in current})


def wait_for(predicate, timeout=5.0, step=0.1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = predicate()
        if result:
            return result
        time.sleep(step)
    return None
