import ctypes
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass


@dataclass
class InteractionSnapshot:
    mouse: tuple[int, int]
    mouse_idle_seconds: float
    typing_active: bool
    caret_rect: tuple[int, int, int, int] | None


TEXT_KEY_CODES = (
    list(range(0x30, 0x3A))
    + list(range(0x41, 0x5B))
    + list(range(0x60, 0x6F))
    + [
        0x08,
        0x09,
        0x0D,
        0x20,
        0xBA,
        0xBB,
        0xBC,
        0xBD,
        0xBE,
        0xBF,
        0xC0,
        0xDB,
        0xDC,
        0xDD,
        0xDE,
    ]
)


class SingleInstanceGuard:
    def __init__(self, name):
        self.name = name
        self.handle = None

    def acquire(self):
        if sys.platform != "win32":
            return True
        handle = ctypes.windll.kernel32.CreateMutexW(None, False, self.name)
        if not handle:
            raise ctypes.WinError()
        self.handle = handle
        return ctypes.windll.kernel32.GetLastError() != 183

    def release(self):
        if self.handle:
            ctypes.windll.kernel32.CloseHandle(self.handle)
            self.handle = None


def acquire_single_instance(name="Local\\77DesktopPet.Singleton"):
    guard = SingleInstanceGuard(name)
    if guard.acquire():
        return guard
    guard.release()
    return None


class WindowsInputMonitor:
    def __init__(self):
        self.is_windows = sys.platform == "win32"
        self.last_mouse = self.get_mouse_position()
        self.last_mouse_move_time = time.time()
        self.typing_until = 0.0
        self.key_down = {code: False for code in TEXT_KEY_CODES}

    def get_mouse_position(self):
        if not self.is_windows:
            return (0, 0)
        point = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
        return (point.x, point.y)

    def poll(self):
        now = time.time()
        mouse = self.get_mouse_position()
        if abs(mouse[0] - self.last_mouse[0]) > 2 or abs(mouse[1] - self.last_mouse[1]) > 2:
            self.last_mouse = mouse
            self.last_mouse_move_time = now

        if self.is_windows:
            for code in TEXT_KEY_CODES:
                pressed = bool(ctypes.windll.user32.GetAsyncKeyState(code) & 0x8000)
                if pressed and not self.key_down[code]:
                    self.typing_until = now + 2.4
                self.key_down[code] = pressed

        typing_active = now < self.typing_until
        return InteractionSnapshot(
            mouse=mouse,
            mouse_idle_seconds=now - self.last_mouse_move_time,
            typing_active=typing_active,
            caret_rect=self.get_caret_rect() if typing_active else None,
        )

    def get_caret_rect(self):
        if not self.is_windows:
            return None

        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", ctypes.c_long),
                ("top", ctypes.c_long),
                ("right", ctypes.c_long),
                ("bottom", ctypes.c_long),
            ]

        class GUITHREADINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_ulong),
                ("flags", ctypes.c_ulong),
                ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND),
                ("hwndCapture", wintypes.HWND),
                ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND),
                ("hwndCaret", wintypes.HWND),
                ("rcCaret", RECT),
            ]

        foreground = ctypes.windll.user32.GetForegroundWindow()
        if not foreground:
            return None

        thread_id = ctypes.windll.user32.GetWindowThreadProcessId(foreground, None)
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        if not ctypes.windll.user32.GetGUIThreadInfo(thread_id, ctypes.byref(info)):
            return None

        rect = info.rcCaret
        if rect.left == rect.right and rect.top == rect.bottom:
            return None

        hwnd = info.hwndCaret or info.hwndFocus or foreground
        top_left = wintypes.POINT(rect.left, rect.top)
        bottom_right = wintypes.POINT(rect.right, rect.bottom)
        ctypes.windll.user32.ClientToScreen(hwnd, ctypes.byref(top_left))
        ctypes.windll.user32.ClientToScreen(hwnd, ctypes.byref(bottom_right))
        return (top_left.x, top_left.y, bottom_right.x, bottom_right.y)


def get_work_areas(root):
    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    if sys.platform != "win32":
        return [(0, 0, root.winfo_screenwidth(), root.winfo_screenheight())]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", RECT),
            ("rcWork", RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    user32 = ctypes.windll.user32
    monitor_areas = []

    def collect_monitor_area(monitor, _hdc, _rect, _data):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            work = info.rcWork
            monitor_areas.append((work.left, work.top, work.right, work.bottom))
        return True

    try:
        enum_proc = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HANDLE,
            wintypes.HDC,
            ctypes.POINTER(RECT),
            wintypes.LPARAM,
        )(collect_monitor_area)
        if user32.EnumDisplayMonitors(None, None, enum_proc, 0) and monitor_areas:
            return monitor_areas
    except (AttributeError, OSError, TypeError):
        pass

    rect = RECT()
    ok = user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    if ok:
        return [(rect.left, rect.top, rect.right, rect.bottom)]
    return [(0, 0, root.winfo_screenwidth(), root.winfo_screenheight())]


def get_work_area(root):
    areas = get_work_areas(root)
    return (
        min(area[0] for area in areas),
        min(area[1] for area in areas),
        max(area[2] for area in areas),
        max(area[3] for area in areas),
    )


HWND_TOP = 0
HWND_BOTTOM = 1
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000


def _window_class_name(user32, hwnd):
    if not hwnd:
        return ""
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    if not user32.GetClassNameW(hwnd, buffer, len(buffer)):
        return ""
    return buffer.value


def _is_desktop_shell_window(user32, hwnd):
    class_name = _window_class_name(user32, hwnd)
    return class_name in {"Progman", "WorkerW", "Shell_TrayWnd", "Button"}


def _foreground_window(user32):
    user32.GetForegroundWindow.restype = wintypes.HWND
    return user32.GetForegroundWindow()


def _bottom_needs_show_desktop_protection(user32, hwnd):
    foreground = _foreground_window(user32)
    return not foreground or foreground == hwnd or _is_desktop_shell_window(user32, foreground)


def _apply_bottom_z_order(user32, hwnd, flags):
    if _bottom_needs_show_desktop_protection(user32, hwnd):
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
        return

    foreground = _foreground_window(user32)
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)
    if foreground and foreground != hwnd:
        user32.SetWindowPos(hwnd, foreground, 0, 0, 0, 0, flags)


def _window_long_functions(user32):
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        get_window_long = user32.GetWindowLongPtrW
        set_window_long = user32.SetWindowLongPtrW
        long_type = ctypes.c_longlong
    else:
        get_window_long = user32.GetWindowLongW
        set_window_long = user32.SetWindowLongW
        long_type = ctypes.c_long
    get_window_long.argtypes = [wintypes.HWND, ctypes.c_int]
    get_window_long.restype = long_type
    set_window_long.argtypes = [wintypes.HWND, ctypes.c_int, long_type]
    set_window_long.restype = long_type
    return get_window_long, set_window_long


def set_window_z_order(window, mode="top"):
    if sys.platform != "win32":
        window.attributes("-topmost", mode == "top")
        return

    hwnd = get_toplevel_hwnd(window)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    if mode == "bottom":
        window.attributes("-topmost", _bottom_needs_show_desktop_protection(user32, hwnd))
        _apply_bottom_z_order(user32, hwnd, flags)
        return

    window.attributes("-topmost", True)
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)


def get_toplevel_hwnd(window):
    hwnd = window.winfo_id()
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
        user32.GetAncestor.restype = wintypes.HWND
        top_hwnd = user32.GetAncestor(hwnd, 2)
        return top_hwnd or hwnd
    except (AttributeError, OSError):
        return hwnd


def protect_from_show_desktop(window):
    if sys.platform != "win32":
        return

    hwnd = get_toplevel_hwnd(window)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    get_window_long, set_window_long = _window_long_functions(user32)

    ex_style = get_window_long(hwnd, GWL_EXSTYLE)
    ex_style |= WS_EX_TOOLWINDOW
    ex_style &= ~WS_EX_APPWINDOW
    set_window_long(hwnd, GWL_EXSTYLE, ex_style)


def show_window_in_taskbar(window):
    if sys.platform != "win32":
        return

    try:
        window.update_idletasks()
    except Exception:
        pass

    hwnd = get_toplevel_hwnd(window)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    get_window_long, set_window_long = _window_long_functions(user32)

    ex_style = get_window_long(hwnd, GWL_EXSTYLE)
    ex_style &= ~WS_EX_TOOLWINDOW
    ex_style |= WS_EX_APPWINDOW
    set_window_long(hwnd, GWL_EXSTYLE, ex_style)

    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.SetWindowPos(
        hwnd,
        HWND_TOP,
        0,
        0,
        0,
        0,
        SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )


def set_window_bounds(window, x, y, width, height, mode="top", show=True):
    if sys.platform != "win32":
        window.geometry(f"{int(width)}x{int(height)}{int(x):+d}{int(y):+d}")
        window.attributes("-topmost", mode == "top")
        return

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    hwnd = get_toplevel_hwnd(window)
    if mode == "top":
        window.attributes("-topmost", True)
        insert_after = HWND_TOPMOST
    elif mode == "bottom":
        insert_after = None
    else:
        window.attributes("-topmost", False)
        insert_after = HWND_TOP
    flags = SWP_NOACTIVATE | SWP_FRAMECHANGED
    if show:
        flags |= SWP_SHOWWINDOW
    if mode == "bottom":
        protect = _bottom_needs_show_desktop_protection(user32, hwnd)
        foreground = _foreground_window(user32)
        user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST if protect else HWND_NOTOPMOST,
            int(x),
            int(y),
            int(width),
            int(height),
            flags,
        )
        if not protect and foreground and foreground != hwnd:
            user32.SetWindowPos(
                hwnd,
                foreground,
                0,
                0,
                0,
                0,
                SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW,
            )
        return
    user32.SetWindowPos(
        hwnd,
        insert_after,
        int(x),
        int(y),
        int(width),
        int(height),
        flags,
    )


def keep_window_visible(window, mode="top"):
    if sys.platform != "win32":
        try:
            if window.state() == "iconic":
                window.deiconify()
            window.attributes("-topmost", mode == "top")
        except Exception:
            pass
        return

    hwnd = get_toplevel_hwnd(window)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindowAsync.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    needs_show = bool(user32.IsIconic(hwnd)) or not bool(user32.IsWindowVisible(hwnd))
    if needs_show:
        user32.ShowWindowAsync(hwnd, 4)
    if mode == "bottom":
        flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_FRAMECHANGED
        if needs_show:
            flags |= SWP_SHOWWINDOW
        _apply_bottom_z_order(user32, hwnd, flags)
        return
    else:
        window.attributes("-topmost", True)
        insert_after = HWND_TOPMOST
    flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_FRAMECHANGED
    if needs_show:
        flags |= SWP_SHOWWINDOW
    user32.SetWindowPos(hwnd, insert_after, 0, 0, 0, 0, flags)
