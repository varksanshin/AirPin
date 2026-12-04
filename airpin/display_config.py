"""Exact Windows display topology control (V0.4.3): QueryDisplayConfig /
SetDisplayConfig, fully typed for 64-bit.

Why: Windows remembers a topology per set of monitors. With the user's usual
setup (glasses mirroring a Parsec screen) every new Parsec screen was CLONED
onto the glasses' output; SetDisplayConfig(SDC_TOPOLOGY_EXTEND) reused that
memory and did not split it (V0.4.2 physical test: "Windows n'a pas active
l'ecran virtuel Parsec 0"). And ChangeDisplaySettingsEx positions could not
bring a Duplicate mode back at exit.

Here:
  snapshot()        exact active topology (paths + modes) at launch;
  restore(snap)     puts it back (also the duplicate/clone groups);
  split_clones()    every connected monitor gets its own source (extended),
                    without touching the screens that already have one, so
                    the primary screen and its position stay as they are.
"""
import ctypes
import ctypes.wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)

QDC_ALL_PATHS = 0x1
QDC_ONLY_ACTIVE_PATHS = 0x2
SDC_APPLY = 0x80
SDC_USE_SUPPLIED_DISPLAY_CONFIG = 0x20
SDC_SAVE_TO_DATABASE = 0x200
SDC_ALLOW_CHANGES = 0x400
DISPLAYCONFIG_PATH_ACTIVE = 0x1
MODE_IDX_INVALID = 0xFFFFFFFF
MODE_SOURCE, MODE_TARGET = 1, 2
GET_SOURCE_NAME, GET_TARGET_NAME = 1, 2
ERROR_INSUFFICIENT_BUFFER = 122


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wt.DWORD), ("HighPart", wt.LONG)]

    def key(self):
        return (self.LowPart, self.HighPart)


class RATIONAL(ctypes.Structure):
    _fields_ = [("Numerator", ctypes.c_uint32), ("Denominator", ctypes.c_uint32)]


class PATH_SOURCE_INFO(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", ctypes.c_uint32), ("modeInfoIdx", ctypes.c_uint32),
                ("statusFlags", ctypes.c_uint32)]


class PATH_TARGET_INFO(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", ctypes.c_uint32), ("modeInfoIdx", ctypes.c_uint32),
                ("outputTechnology", ctypes.c_uint32), ("rotation", ctypes.c_uint32),
                ("scaling", ctypes.c_uint32), ("refreshRate", RATIONAL),
                ("scanLineOrdering", ctypes.c_uint32), ("targetAvailable", wt.BOOL),
                ("statusFlags", ctypes.c_uint32)]


class PATH_INFO(ctypes.Structure):
    _fields_ = [("sourceInfo", PATH_SOURCE_INFO), ("targetInfo", PATH_TARGET_INFO),
                ("flags", ctypes.c_uint32)]


class SOURCE_MODE(ctypes.Structure):
    _fields_ = [("width", ctypes.c_uint32), ("height", ctypes.c_uint32), ("pixelFormat", ctypes.c_uint32),
                ("x", ctypes.c_long), ("y", ctypes.c_long)]


class _MODE_UNION(ctypes.Union):
    _fields_ = [("raw", ctypes.c_uint64 * 6), ("source", SOURCE_MODE)]


class MODE_INFO(ctypes.Structure):
    _fields_ = [("infoType", ctypes.c_uint32), ("id", ctypes.c_uint32), ("adapterId", LUID),
                ("u", _MODE_UNION)]


class DEVICE_INFO_HEADER(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("size", ctypes.c_uint32), ("adapterId", LUID),
                ("id", ctypes.c_uint32)]


class TARGET_DEVICE_NAME(ctypes.Structure):
    _fields_ = [("header", DEVICE_INFO_HEADER), ("flags", ctypes.c_uint32),
                ("outputTechnology", ctypes.c_uint32), ("edidManufactureId", ctypes.c_uint16),
                ("edidProductCodeId", ctypes.c_uint16), ("connectorInstance", ctypes.c_uint32),
                ("monitorFriendlyDeviceName", ctypes.c_wchar * 64), ("monitorDevicePath", ctypes.c_wchar * 128)]


class SOURCE_DEVICE_NAME(ctypes.Structure):
    _fields_ = [("header", DEVICE_INFO_HEADER), ("viewGdiDeviceName", ctypes.c_wchar * 32)]


assert ctypes.sizeof(PATH_INFO) == 72 and ctypes.sizeof(MODE_INFO) == 64
assert ctypes.sizeof(TARGET_DEVICE_NAME) == 420

user32.GetDisplayConfigBufferSizes.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                               ctypes.POINTER(ctypes.c_uint32)]
user32.GetDisplayConfigBufferSizes.restype = ctypes.c_long
user32.QueryDisplayConfig.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(PATH_INFO),
                                      ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(MODE_INFO), ctypes.c_void_p]
user32.QueryDisplayConfig.restype = ctypes.c_long
user32.SetDisplayConfig.argtypes = [ctypes.c_uint32, ctypes.POINTER(PATH_INFO), ctypes.c_uint32,
                                    ctypes.POINTER(MODE_INFO), ctypes.c_uint32]
user32.SetDisplayConfig.restype = ctypes.c_long
user32.DisplayConfigGetDeviceInfo.argtypes = [ctypes.POINTER(DEVICE_INFO_HEADER)]
user32.DisplayConfigGetDeviceInfo.restype = ctypes.c_long


def query(flags=QDC_ONLY_ACTIVE_PATHS):
    """(list of PATH_INFO, list of MODE_INFO) — independent copies."""
    for _ in range(5):                       # topology can change between the two calls
        np_, nm = ctypes.c_uint32(0), ctypes.c_uint32(0)
        rc = user32.GetDisplayConfigBufferSizes(flags, ctypes.byref(np_), ctypes.byref(nm))
        if rc:
            raise OSError("GetDisplayConfigBufferSizes rc=%d" % rc)
        paths, modes = (PATH_INFO * max(1, np_.value))(), (MODE_INFO * max(1, nm.value))()
        rc = user32.QueryDisplayConfig(flags, ctypes.byref(np_), paths, ctypes.byref(nm), modes, None)
        if rc == ERROR_INSUFFICIENT_BUFFER:
            continue
        if rc:
            raise OSError("QueryDisplayConfig rc=%d" % rc)
        return ([PATH_INFO.from_buffer_copy(paths[i]) for i in range(np_.value)],
                [MODE_INFO.from_buffer_copy(modes[i]) for i in range(nm.value)])
    raise OSError("QueryDisplayConfig: topology kept changing")


def apply(paths, modes, save=False):
    flags = SDC_APPLY | SDC_USE_SUPPLIED_DISPLAY_CONFIG | SDC_ALLOW_CHANGES
    if save:
        flags |= SDC_SAVE_TO_DATABASE
    pa = (PATH_INFO * max(1, len(paths)))(*paths)
    ma = (MODE_INFO * max(1, len(modes)))(*modes)
    return user32.SetDisplayConfig(len(paths), pa, len(modes), ma if modes else None, flags)


def target_name(adapter, target_id):
    """(friendly name, device path) of a target, e.g. ('SmartGlasses', '\\\\?\\DISPLAY#TCL03D4#...')."""
    info = TARGET_DEVICE_NAME()
    info.header.type, info.header.size = GET_TARGET_NAME, ctypes.sizeof(info)
    info.header.adapterId, info.header.id = adapter, target_id
    if user32.DisplayConfigGetDeviceInfo(ctypes.byref(info.header)):
        return "", ""
    return info.monitorFriendlyDeviceName, info.monitorDevicePath


def source_name(adapter, source_id):
    info = SOURCE_DEVICE_NAME()
    info.header.type, info.header.size = GET_SOURCE_NAME, ctypes.sizeof(info)
    info.header.adapterId, info.header.id = adapter, source_id
    if user32.DisplayConfigGetDeviceInfo(ctypes.byref(info.header)):
        return ""
    return info.viewGdiDeviceName


def _src(p):
    return (p.sourceInfo.adapterId.key(), p.sourceInfo.id)


def _tgt(p):
    return (p.targetInfo.adapterId.key(), p.targetInfo.id)


# ---- pure planning (unit-tested with fake paths) ---------------------------

def monitor_id(p):
    """Monitor identity independent of the adapter it is reached through.

    A cloned Parsec monitor is reported via the Intel adapter (target id
    100663552) while its own extended paths go through the Parsec adapter
    with another target id (seen on the user's PC): only the device path is
    the same on both sides."""
    return target_name(p.targetInfo.adapterId, p.targetInfo.id)[1].lower() or str(_tgt(p))


def plan_split(active, all_paths, ident=monitor_id):
    """New path list where every connected target has its own source.

    active     active paths (QDC_ONLY_ACTIVE_PATHS), modes indices kept
    all_paths  every possible path (QDC_ALL_PATHS)

    - the first path of each source keeps its source and modes (primary
      screen and positions untouched);
    - every other path sharing that source (a clone) gets an unused source
      of a path to the same monitor (connected, not disabled by the user),
      with mode indices INVALID (Windows picks the mode; positions are set
      afterwards).
    Returns (paths, changed_count)."""
    out, used_src, done_tgt = [], set(), set()
    pending = []
    for p in active:
        if _src(p) in used_src:
            pending.append(ident(p))          # clone member: needs its own source
            continue
        used_src.add(_src(p))
        done_tgt.add(ident(p))
        out.append(PATH_INFO.from_buffer_copy(p))
    # Monitors the user disabled stay disabled: only Duplicate groups are split.
    changed = 0
    for t in pending:
        # prefer a path through the monitor's own adapter (source adapter == target adapter)
        cands = sorted((p for p in all_paths if ident(p) == t),
                       key=lambda p: p.sourceInfo.adapterId.key() != p.targetInfo.adapterId.key())
        for p in cands:
            if p.targetInfo.targetAvailable and _src(p) not in used_src:
                q = PATH_INFO.from_buffer_copy(p)
                q.flags = DISPLAYCONFIG_PATH_ACTIVE
                q.sourceInfo.modeInfoIdx = MODE_IDX_INVALID
                q.targetInfo.modeInfoIdx = MODE_IDX_INVALID
                q.sourceInfo.statusFlags = 0
                q.targetInfo.statusFlags = 0
                out.append(q)
                used_src.add(_src(p))
                done_tgt.add(t)
                changed += 1
                break
    return out, changed


def clone_groups(active):
    """{source key: [target keys]} for sources shown on several targets."""
    groups = {}
    for p in active:
        groups.setdefault(_src(p), []).append(_tgt(p))
    return {s: t for s, t in groups.items() if len(t) > 1}


# ---- operations ------------------------------------------------------------

class Snapshot:
    def __init__(self, paths, modes):
        self.paths, self.modes = paths, modes

    @classmethod
    def take(cls):
        return cls(*query(QDC_ONLY_ACTIVE_PATHS))

    def to_json(self):
        return {"paths": [bytes(p).hex() for p in self.paths], "modes": [bytes(m).hex() for m in self.modes]}

    @classmethod
    def from_json(cls, data):
        return cls([PATH_INFO.from_buffer_copy(bytes.fromhex(h)) for h in data["paths"]],
                   [MODE_INFO.from_buffer_copy(bytes.fromhex(h)) for h in data["modes"]])

    def restore(self):
        """Put the exact launch topology back (clone groups, positions, primary)."""
        return apply(self.paths, self.modes, save=True)


def split_clones():
    """Give every connected monitor its own source. Returns (rc, changed)."""
    active, modes = query(QDC_ONLY_ACTIVE_PATHS)
    all_paths, _ = query(QDC_ALL_PATHS)
    names = {}

    def ident(p):                            # cache: 382 paths on the user's PC
        k = _tgt(p)
        if k not in names:
            names[k] = monitor_id(p)
        return names[k]
    paths, changed = plan_split(active, all_paths, ident)
    if not changed:
        return 0, 0
    return apply(paths, modes), changed


def describe(paths=None):
    """Readable topology for the logs."""
    if paths is None:
        paths, _ = query(QDC_ONLY_ACTIVE_PATHS)
    rows = []
    for p in paths:
        name, dev = target_name(p.targetInfo.adapterId, p.targetInfo.id)
        model = dev.split("#")[1] if dev.count("#") >= 2 else "?"
        rows.append("%s<-%s" % (model, source_name(p.sourceInfo.adapterId, p.sourceInfo.id)[4:] or "?"))
    return ", ".join(rows)
