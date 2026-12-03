"""Parsec Virtual Display driver control (V0.4), fully typed for 64-bit.

Replaces the untyped legacy virtual_display.py (HANDLE/HDEVINFO returned as
32-bit int by ctypes defaults: possible truncation -> crash).

Displays created here are temporary: the driver removes them about one second
after the keep-alive pings stop (also if this process crashes).
"""
import ctypes
import ctypes.wintypes as wt
import threading
import time

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
setupapi = ctypes.WinDLL("setupapi", use_last_error=True)

IOCTL_ADD = 0x0022E004
IOCTL_REMOVE = 0x0022A008
IOCTL_UPDATE = 0x0022A00C
IOCTL_VERSION = 0x0022E010

DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x1
FILE_SHARE_WRITE = 0x2
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x80
FILE_FLAG_NO_BUFFERING = 0x20000000
FILE_FLAG_OVERLAPPED = 0x40000000
FILE_FLAG_WRITE_THROUGH = 0x80000000
INVALID_HANDLE_VALUE = wt.HANDLE(-1).value


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


ADAPTER_GUID = GUID(0x00B41627, 0x04C4, 0x429E, (ctypes.c_ubyte * 8)(0xA2, 0x6E, 0x02, 0x65, 0xCF, 0x50, 0xC8, 0xFA))


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("InterfaceClassGuid", GUID), ("Flags", wt.DWORD),
                ("Reserved", ctypes.c_size_t)]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t),
                ("Offset", wt.DWORD), ("OffsetHigh", wt.DWORD), ("hEvent", wt.HANDLE)]


HDEVINFO = ctypes.c_void_p
setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
setupapi.SetupDiGetClassDevsW.restype = HDEVINFO
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [HDEVINFO, ctypes.c_void_p, ctypes.POINTER(GUID), wt.DWORD,
                                                 ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)]
setupapi.SetupDiEnumDeviceInterfaces.restype = wt.BOOL
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [HDEVINFO, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
                                                      ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD),
                                                      ctypes.c_void_p]
setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wt.BOOL
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [HDEVINFO]
setupapi.SetupDiDestroyDeviceInfoList.restype = wt.BOOL
kernel32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
kernel32.CreateFileW.restype = wt.HANDLE
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
kernel32.CreateEventW.restype = wt.HANDLE
kernel32.DeviceIoControl.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD,
                                     ctypes.POINTER(wt.DWORD), ctypes.POINTER(OVERLAPPED)]
kernel32.DeviceIoControl.restype = wt.BOOL
kernel32.GetOverlappedResultEx.argtypes = [wt.HANDLE, ctypes.POINTER(OVERLAPPED), ctypes.POINTER(wt.DWORD),
                                           wt.DWORD, wt.BOOL]
kernel32.GetOverlappedResultEx.restype = wt.BOOL
kernel32.GetOverlappedResult.argtypes = [wt.HANDLE, ctypes.POINTER(OVERLAPPED), ctypes.POINTER(wt.DWORD), wt.BOOL]
kernel32.GetOverlappedResult.restype = wt.BOOL
kernel32.CancelIoEx.argtypes = [wt.HANDLE, ctypes.POINTER(OVERLAPPED)]
kernel32.CancelIoEx.restype = wt.BOOL
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL


def open_device():
    info = setupapi.SetupDiGetClassDevsW(ctypes.byref(ADAPTER_GUID), None, None,
                                         DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if not info or info == INVALID_HANDLE_VALUE:
        return None
    try:
        for i in range(16):
            iface = SP_DEVICE_INTERFACE_DATA()
            iface.cbSize = ctypes.sizeof(iface)
            if not setupapi.SetupDiEnumDeviceInterfaces(info, None, ctypes.byref(ADAPTER_GUID), i,
                                                        ctypes.byref(iface)):
                break
            size = wt.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(iface), None, 0, ctypes.byref(size), None)
            if not size.value:
                continue
            buf = ctypes.create_string_buffer(size.value)
            ctypes.c_uint32.from_buffer(buf).value = 8      # cbSize of the detail struct on x64
            if not setupapi.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(iface), buf, size, None, None):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            handle = kernel32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                          None, OPEN_EXISTING,
                                          FILE_ATTRIBUTE_NORMAL | FILE_FLAG_NO_BUFFERING |
                                          FILE_FLAG_OVERLAPPED | FILE_FLAG_WRITE_THROUGH, None)
            if handle and handle != INVALID_HANDLE_VALUE:
                return handle
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(info)
    return None


ERROR_IO_PENDING = 997
WAIT_TIMEOUT = 258
ERROR_IO_INCOMPLETE = 996
stats = {"timeouts": 0, "cancelled": 0}


def ioctl(handle, code, data=b"", timeout_ms=5000):
    """Overlapped DeviceIoControl that NEVER returns while the I/O is pending.

    V0.4 bug found in testing: on timeout the old code returned and Python
    freed the OVERLAPPED/output buffers while the driver still owned them;
    the late completion wrote into freed memory -> access violation at a
    random later point (the legacy virtual_display.py used a 100 ms timeout).
    """
    inbuf = (ctypes.c_ubyte * 32)()
    ctypes.memmove(inbuf, data, min(len(data), 32))
    out = wt.DWORD(0)
    ov = OVERLAPPED()
    ov.hEvent = kernel32.CreateEventW(None, True, False, None)
    done = wt.DWORD(0)
    try:
        ok = kernel32.DeviceIoControl(handle, code, inbuf, 32, ctypes.byref(out), 4, None, ctypes.byref(ov))
        if not ok and ctypes.get_last_error() != ERROR_IO_PENDING:
            return out.value                      # failed synchronously: nothing pending
        if not kernel32.GetOverlappedResultEx(handle, ctypes.byref(ov), ctypes.byref(done), timeout_ms, False):
            err = ctypes.get_last_error()
            if err in (WAIT_TIMEOUT, ERROR_IO_INCOMPLETE):
                stats["timeouts"] += 1
                if kernel32.CancelIoEx(handle, ctypes.byref(ov)):
                    stats["cancelled"] += 1
            # Wait for completion (or cancellation) before the buffers die.
            kernel32.GetOverlappedResult(handle, ctypes.byref(ov), ctypes.byref(done), True)
    finally:
        if ov.hEvent:
            kernel32.CloseHandle(ov.hEvent)
    return out.value


class ParsecVdd:
    """Create temporary virtual displays and keep them alive."""

    def __init__(self, log=print):
        self.log = log
        self.handle = None
        self.created = []           # driver indices created by us
        self._running = False
        self._thread = None
        self._lock = threading.Lock()
        self.version = None

    def open(self):
        self.handle = open_device()
        if not self.handle:
            return False
        self.version = ioctl(self.handle, IOCTL_VERSION)
        self._running = True
        self._thread = threading.Thread(target=self._keepalive, daemon=True)
        self._thread.start()
        return True

    def _keepalive(self):
        while self._running:
            with self._lock:
                if self.handle:
                    try:
                        ioctl(self.handle, IOCTL_UPDATE, timeout_ms=500)
                    except Exception:
                        pass
            time.sleep(0.1)

    # ADD/REMOVE can take more than a second (Windows reconfigures the
    # desktop) and cancelling a REMOVE aborts it: generous timeouts.
    def add(self):
        with self._lock:
            idx = ioctl(self.handle, IOCTL_ADD, timeout_ms=15000)
            self.created.append(idx)
            ioctl(self.handle, IOCTL_UPDATE, timeout_ms=500)
        return idx

    def remove(self, idx):
        with self._lock:
            ioctl(self.handle, IOCTL_REMOVE, bytes([(idx >> 8) & 0xFF, idx & 0xFF]), timeout_ms=15000)
            if idx in self.created:
                self.created.remove(idx)

    def close(self):
        """Remove the displays we created (never those of other programs)."""
        for idx in list(self.created):
            try:
                self.remove(idx)
            except Exception:
                pass
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        if self.handle:
            kernel32.CloseHandle(self.handle)
            self.handle = None
