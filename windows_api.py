"""Win32 APIs for local process ancestry and top-level windows. No title scraping."""
import ctypes as c
from ctypes import wintypes as w
import time

kernel, user = c.WinDLL("kernel32"), c.WinDLL("user32")


def bind(lib, name, result, *argtypes):
    fn = getattr(lib, name)
    fn.argtypes = argtypes
    fn.restype = result
    return fn


class Entry(c.Structure):
    _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", c.c_size_t),
                ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD), ("priority", w.LONG),
                ("flags", w.DWORD), ("name", w.WCHAR * 260)]


snapshot = bind(kernel, "CreateToolhelp32Snapshot", w.HANDLE, w.DWORD, w.DWORD)
first = bind(kernel, "Process32FirstW", w.BOOL, w.HANDLE, c.POINTER(Entry))
next_proc = bind(kernel, "Process32NextW", w.BOOL, w.HANDLE, c.POINTER(Entry))
close = bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)
open_proc = bind(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
times = bind(kernel, "GetProcessTimes", w.BOOL, w.HANDLE, *([c.POINTER(w.FILETIME)]*4))
console = bind(kernel, "GetConsoleWindow", w.HWND)
get_owner = bind(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
visible = bind(user, "IsWindowVisible", w.BOOL, w.HWND)
get_window = bind(user, "GetWindow", w.HWND, w.HWND, w.UINT)
minimized = bind(user, "IsIconic", w.BOOL, w.HWND)
show = bind(user, "ShowWindowAsync", w.BOOL, w.HWND, c.c_int)
bring = bind(user, "SetForegroundWindow", w.BOOL, w.HWND)
front = bind(user, "GetForegroundWindow", w.HWND)
callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
enumerate_windows = bind(user, "EnumWindows", w.BOOL, callback, w.LPARAM)


def birth(pid):
    handle = open_proc(0x1000, False, pid)
    if not handle:
        return 0
    try:
        created, exited, system, cpu = (w.FILETIME() for _ in range(4))
        if times(handle, created, exited, system, cpu):
            return (created.dwHighDateTime << 32) | created.dwLowDateTime
        return 0
    finally:
        close(handle)


def tree():
    handle = snapshot(2, 0)
    if handle == c.c_void_p(-1).value:
        return {}
    data = {}
    try:
        entry = Entry()
        entry.size = c.sizeof(entry)
        more = first(handle, entry)
        while more:
            data[entry.pid] = entry.parent, entry.name.lower()
            more = next_proc(handle, entry)
        return data
    finally:
        close(handle)


def windows():
    result = {}

    @callback
    def visit(hwnd, _):
        pid = w.DWORD()
        if visible(hwnd) and not get_window(hwnd, 4) and get_owner(hwnd, pid):
            result[hwnd] = pid.value
        return True

    return result if enumerate_windows(visit, 0) else {}


def activate(hwnd, pid):
    if minimized(hwnd):
        show(hwnd, 9)
    bring(hwnd)
    for _ in range(10):
        if front() == hwnd:
            return windows().get(hwnd) == pid
        time.sleep(.06)
    return False
