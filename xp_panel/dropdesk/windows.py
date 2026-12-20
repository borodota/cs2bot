"""Win32 read-only client selection and global F8. Does not send input."""

import ctypes as ct
import os
import threading
from ctypes import wintypes as wt
from dataclasses import dataclass
from pathlib import PureWindowsPath

IS_WINDOWS = os.name == "nt"


class WindowError(RuntimeError):
    pass


class InactiveWindow(WindowError):
    pass


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    title: str


if IS_WINDOWS:
    user = ct.WinDLL("user32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    EnumProc = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def bind(dll, name, return_type, *args):
        f = getattr(dll, name)
        f.argtypes, f.restype = args, return_type
        return f

    enum_windows = bind(user, "EnumWindows", wt.BOOL, EnumProc, wt.LPARAM)
    get_focus = bind(user, "GetForegroundWindow", wt.HWND)
    is_window = bind(user, "IsWindow", wt.BOOL, wt.HWND)
    visible = bind(user, "IsWindowVisible", wt.BOOL, wt.HWND)
    minimized = bind(user, "IsIconic", wt.BOOL, wt.HWND)
    hung = bind(user, "IsHungAppWindow", wt.BOOL, wt.HWND)
    window_title = bind(user, "GetWindowTextW", ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int)
    window_pid = bind(user, "GetWindowThreadProcessId", wt.DWORD, wt.HWND, ct.POINTER(wt.DWORD))
    client_rect = bind(user, "GetClientRect", wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
    to_screen = bind(user, "ClientToScreen", wt.BOOL, wt.HWND, ct.POINTER(wt.POINT))
    open_process = bind(kernel, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
    image_path = bind(
        kernel, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)
    )
    close_handle = bind(kernel, "CloseHandle", wt.BOOL, wt.HANDLE)
    register_key = bind(user, "RegisterHotKey", wt.BOOL, wt.HWND, ct.c_int, wt.UINT, wt.UINT)
    unregister_key = bind(user, "UnregisterHotKey", wt.BOOL, wt.HWND, ct.c_int)
    create_receiver = bind(
        user,
        "CreateWindowExW",
        wt.HWND,
        wt.DWORD,
        wt.LPCWSTR,
        wt.LPCWSTR,
        wt.DWORD,
        ct.c_int,
        ct.c_int,
        ct.c_int,
        ct.c_int,
        wt.HWND,
        wt.HMENU,
        wt.HINSTANCE,
        wt.LPVOID,
    )
    destroy_receiver = bind(user, "DestroyWindow", wt.BOOL, wt.HWND)
    peek_message = bind(
        user, "PeekMessageW", wt.BOOL, ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT
    )
    set_dpi = bind(user, "SetProcessDpiAwarenessContext", wt.BOOL, wt.HANDLE)


def use_physical_coordinates():
    if IS_WINDOWS:
        set_dpi(-4)  # PER_MONITOR_AWARE_V2, before QApplication or MSS


def _pid(hwnd):
    value = wt.DWORD()
    window_pid(hwnd, ct.byref(value))
    return value.value


def _exe(pid):
    # PROCESS_QUERY_LIMITED_INFORMATION only. No access to process memory.
    handle = open_process(0x1000, False, pid)
    if not handle:
        return ""
    try:
        path = ct.create_unicode_buffer(32768)
        size = wt.DWORD(len(path))
        return (
            PureWindowsPath(path.value).name.lower() if image_path(handle, 0, path, ct.byref(size)) else ""
        )
    finally:
        close_handle(handle)


def windows() -> list[Window]:
    if not IS_WINDOWS:
        return []
    found = []

    @EnumProc
    def add(hwnd, _):
        if visible(hwnd):
            title = ct.create_unicode_buffer(300)
            if window_title(hwnd, title, len(title)):
                pid = _pid(hwnd)
                if _exe(pid) == "cs2.exe":
                    found.append(Window(hwnd, pid, title.value))
        return True

    if not enum_windows(add, 0):
        raise WindowError("Windows не предоставила список окон")
    return found


def geometry(target: Window, *, require_focus=True) -> tuple[int, int, int, int]:
    if not IS_WINDOWS:
        raise WindowError("Захват окна доступен в Windows. Можно открыть запись")
    h = target.hwnd
    if not is_window(h) or _pid(h) != target.pid or _exe(target.pid) != "cs2.exe":
        raise WindowError("Окно CS2 закрыто или заменено. Выберите его заново")
    if hung(h):
        raise WindowError("Окно CS2 не отвечает")
    if not visible(h) or minimized(h) or (require_focus and get_focus() != h):
        raise InactiveWindow("Переключитесь в выбранное окно CS2")
    rect, point = wt.RECT(), wt.POINT()
    if not client_rect(h, ct.byref(rect)) or not to_screen(h, ct.byref(point)):
        raise WindowError("Не удалось определить границы окна CS2")
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w < 100 or h < 100 or w * h > 34_000_000:
        raise WindowError("Неподдерживаемый размер клиентской области")
    return point.x, point.y, w, h


class EmergencyKey:
    """Independent Windows message queue. F8 can signal even during recognition."""

    def __init__(self):
        self.pressed = threading.Event()
        self.closed = threading.Event()
        self.ready = threading.Event()
        self.registered = False
        self.thread = None

    def start(self):
        if not IS_WINDOWS or self.thread is not None or self.closed.is_set():
            return
        self.thread = threading.Thread(target=self._listen, name="DropDesk-F8", daemon=True)
        self.thread.start()
        self.ready.wait(1)

    def _listen(self):
        key_id, wm_hotkey = 0x4352, 0x0312
        # A message-only window (HWND_MESSAGE) lives exclusively on this
        # thread. It has no desktop surface and never takes keyboard focus.
        receiver = create_receiver(0, "STATIC", "DropDesk XP F8", 0, 0, 0, 0, 0, -3, None, None, None)
        try:
            self.registered = bool(receiver and register_key(receiver, key_id, 0x4000, 0x77))
            self.ready.set()
            if not self.registered:
                return
            msg = wt.MSG()
            while not self.closed.wait(0.018):
                while peek_message(ct.byref(msg), receiver, wm_hotkey, wm_hotkey, 1):
                    if msg.wParam == key_id:
                        self.pressed.set()
        finally:
            if self.registered:
                unregister_key(receiver, key_id)
            if receiver:
                destroy_receiver(receiver)
            self.registered = False
            self.ready.set()

    def close(self):
        self.closed.set()
        if self.thread is not None:
            self.thread.join(timeout=1)
