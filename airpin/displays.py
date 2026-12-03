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
    def __init__(self, device, adapter, monitor, monitor_id, flags, x, y, w, h, hz, monitor_ids=None):
        self.device, self.adapter, self.monitor = device, adapter, monitor
        self.monitor_id, self.flags = monitor_id, flags
        # every monitor shown by this output (several when Windows mirrors)
        self.monitor_ids = list(monitor_ids or [monitor_id])
        self.x, self.y, self.w, self.h, self.hz = x, y, w, h, hz

    @property
    def primary(self):
        return bool(self.flags & DISPLAY_DEVICE_PRIMARY_DEVICE)

    @property
    def hosts_glasses(self):
        """The glasses show this output (alone, or mirrored with another
        monitor, e.g. the user's usual setup: glasses mirror a Parsec screen)."""
        return any(h in m.upper() for m in self.monitor_ids for h in GLASSES_HINTS)

    @property
    def parsec(self):
        """A Parsec virtual output usable as a side screen (not the glasses')."""
        is_parsec = "Parsec" in self.adapter or any("PSCCDD" in m.upper() for m in self.monitor_ids)
        return is_parsec and not self.hosts_glasses

    @property
    def rect(self):
        return (self.x, self.y, self.w, self.h)

    def __repr__(self):
        kind = "primary" if self.primary else ("parsec" if self.parsec else "other")
        if self.hosts_glasses:
            kind += "+lunettes" + (" (miroir)" if len(self.monitor_ids) > 1 else "")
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
        ids = []
        for j in range(8):
            child = DISPLAY_DEVICEW()
            child.cb = ctypes.sizeof(child)
            if not user32.EnumDisplayDevicesW(dd.DeviceName, j, ctypes.byref(child), 0):
                break
            ids.append(child.DeviceID)
        dm = _devmode(dd.DeviceName)
        if dm is None:
            continue
        result.append(Display(dd.DeviceName, dd.DeviceString, mon.DeviceString, mon.DeviceID,
                              dd.StateFlags, dm.dmPositionX, dm.dmPositionY, dm.dmPelsWidth,
                              dm.dmPelsHeight, dm.dmDisplayFrequency, ids or [mon.DeviceID]))
    return result


def find_glasses(displays, hint=None):
    """The glasses: explicit hint (device name or monitor id substring), else the
    single non-primary, non-Parsec display."""
    if hint:
        for d in displays:
            if hint.upper() in d.device.upper() or hint.upper() in d.monitor_id.upper():
                return d
    hosts = [d for d in displays if d.hosts_glasses]
    if hosts:
        # mirrored with the PC primary screen: cannot be used as a render target
        return None if hosts[0].primary else hosts[0]
    candidates = [d for d in displays if not d.primary and not d.parsec]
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


SDC_TOPOLOGY_EXTEND = 0x00000004
SDC_APPLY = 0x00000080
user32.SetDisplayConfig.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                                    ctypes.c_uint32]
user32.SetDisplayConfig.restype = ctypes.c_long


def extend_all():
    """Same as Win+P > Extend: every active monitor gets its own desktop area.

    Needed in V0.4 because, when Parsec displays are added, Windows re-applies a
    topology remembered for that set of monitors (in testing it mirrored the
    glasses with the PC screen). Returns the Win32 error code (0 = OK)."""
    return user32.SetDisplayConfig(0, None, 0, None, SDC_APPLY | SDC_TOPOLOGY_EXTEND)
