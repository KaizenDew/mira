from __future__ import annotations

import ctypes
from ctypes import wintypes
import platform
import subprocess
import time
from typing import Any

import psutil

# Win32 sabitleri
SW_HIDE = 0
SW_SHOWNORMAL = 1
SW_SHOWMINIMIZED = 2
SW_MAXIMIZE = 3
SW_MINIMIZE = 6
SW_RESTORE = 9
WM_CLOSE = 0x0010
SPI_GETWORKAREA = 0x0030
SWP_NOZORDER = 0x0004
SWP_SHOWWINDOW = 0x0040

# Uygulama adı -> pencere başlığı / süreç adı eşleştirme takma adları
WINDOW_ALIASES: dict[str, list[str]] = {
    "vscode": ["visual studio code", "code.exe", "code"],
    "vs code": ["visual studio code", "code.exe", "code"],
    "visual studio code": ["visual studio code", "code.exe"],
    "chrome": ["google chrome", "chrome.exe", "chrome"],
    "google chrome": ["google chrome", "chrome.exe", "chrome"],
    "edge": ["microsoft edge", "msedge.exe", "edge"],
    "tarayıcı": ["chrome.exe", "msedge.exe", "firefox.exe", "chrome", "edge"],
    "not defteri": ["not defteri", "notepad", "notepad.exe"],
    "notepad": ["notepad", "not defteri", "notepad.exe"],
    "hesap makinesi": ["hesap makinesi", "calculator", "calculatorapp.exe"],
    "dosya gezgini": ["dosya gezgini", "file explorer", "explorer.exe"],
    "terminal": ["windows terminal", "windowsterminal.exe", "powershell", "cmd.exe"],
    "spotify": ["spotify", "spotify.exe"],
    "whatsapp": ["whatsapp", "whatsapp.exe"],
    "discord": ["discord", "discord.exe"],
    "word": ["word", "winword.exe"],
    "excel": ["excel", "excel.exe"],
}

_WIN32_CONFIGURED = False


def _user32():
    """64-bit Windows'ta HWND taşmasını önlemek için tüm Win32 argtypes/restype tanımlarını yapar."""
    global _WIN32_CONFIGURED
    u = ctypes.windll.user32
    if not _WIN32_CONFIGURED:
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsWindowVisible.restype = wintypes.BOOL
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextLengthW.restype = ctypes.c_int
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowTextW.restype = ctypes.c_int
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetWindowRect.restype = wintypes.BOOL
        u.IsIconic.argtypes = [wintypes.HWND]
        u.IsIconic.restype = wintypes.BOOL
        u.IsZoomed.argtypes = [wintypes.HWND]
        u.IsZoomed.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL
        u.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL]
        u.MoveWindow.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        u.SetWindowPos.restype = wintypes.BOOL
        u.BringWindowToTop.argtypes = [wintypes.HWND]
        u.BringWindowToTop.restype = wintypes.BOOL
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetForegroundWindow.restype = wintypes.BOOL
        u.GetForegroundWindow.argtypes = []
        u.GetForegroundWindow.restype = wintypes.HWND
        u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        u.AttachThreadInput.restype = wintypes.BOOL
        u.PostMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
        u.PostMessageW.restype = wintypes.BOOL
        u.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        u.SystemParametersInfoW.restype = wintypes.BOOL
        _WIN32_CONFIGURED = True
    return u


def _enable_dpi_awareness() -> None:
    if platform.system() != "Windows":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _get_work_area() -> tuple[int, int, int, int]:
    """Görev çubuğu hariç kullanılabilir masaüstü çalışma alanını (left, top, right, bottom) döner."""
    _enable_dpi_awareness()
    u = _user32()
    rect = wintypes.RECT()
    ok = u.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
    if ok and rect.right > rect.left and rect.bottom > rect.top:
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1)


def _enumerate_windows() -> list[dict[str, Any]]:
    if platform.system() != "Windows":
        return []

    u = _user32()
    results: list[dict[str, Any]] = []
    cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def enum_cb(hwnd, _lparam):
        try:
            if not u.IsWindowVisible(hwnd):
                return True
            length = u.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            u.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title or title in {"Program Manager", "Windows Input Experience", "Settings"}:
                return True

            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            proc_name = ""
            try:
                proc_name = psutil.Process(pid.value).name()
            except Exception:
                pass

            rect = wintypes.RECT()
            u.GetWindowRect(hwnd, ctypes.byref(rect))
            width = max(0, rect.right - rect.left)
            height = max(0, rect.bottom - rect.top)
            if width < 80 or height < 50:
                return True

            is_min = bool(u.IsIconic(hwnd))
            is_max = bool(u.IsZoomed(hwnd))
            state = "minimized" if is_min else ("maximized" if is_max else "normal")

            results.append(
                {
                    "hwnd": int(hwnd),
                    "title": title,
                    "process": proc_name,
                    "pid": int(pid.value),
                    "state": state,
                    "bounds": {"x": rect.left, "y": rect.top, "width": width, "height": height},
                }
            )
        except Exception:
            pass
        return True

    u.EnumWindows(cb_type(enum_cb), 0)
    return results


def _find_window(query: str) -> dict[str, Any] | None:
    q = query.strip().lower()
    if not q:
        return None

    terms = WINDOW_ALIASES.get(q, [q])
    if q not in terms:
        terms = [q, *terms]

    wins = _enumerate_windows()
    # 1. Başlık eşleşmesi
    for term in terms:
        for w in wins:
            if term in w["title"].lower():
                return w
    # 2. Süreç adı eşleşmesi
    for term in terms:
        clean_t = term.removesuffix(".exe")
        for w in wins:
            pname = (w["process"] or "").lower().removesuffix(".exe")
            if pname and (clean_t == pname or clean_t in pname):
                return w
    return None


def _find_or_open_window(query: str, wait_sec: float = 5.0) -> dict[str, Any] | None:
    """Pencereyi bulur; açık değilse uygulamayı otomatik açıp penceresinin gelmesini bekler."""
    win = _find_window(query)
    if win:
        return win

    time.sleep(0.5)
    win = _find_window(query)
    if win:
        return win

    from mira.tools.system import open_app

    opened = open_app(query)
    if not opened.get("ok"):
        return None

    deadline = time.time() + wait_sec
    while time.time() < deadline:
        time.sleep(0.4)
        win = _find_window(query)
        if win:
            return win
    return None


def list_windows() -> dict[str, Any]:
    """Açık ve görünür tüm masaüstü pencerelerini listeler."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Pencere listeleme yalnızca Windows'ta destekleniyor."}
    wins = _enumerate_windows()
    compact = [
        {"title": w["title"], "process": w["process"], "state": w["state"]}
        for w in wins[:30]
    ]
    return {"ok": True, "count": len(wins), "windows": compact}


def _bring_to_front(hwnd: int) -> None:
    u = _user32()
    k32 = ctypes.windll.kernel32
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, SW_RESTORE)

    fg_hwnd = u.GetForegroundWindow()
    cur_tid = k32.GetCurrentThreadId()
    fg_tid = u.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
    target_tid = u.GetWindowThreadProcessId(hwnd, None)

    attached_fg = False
    attached_tgt = False
    try:
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(u.AttachThreadInput(cur_tid, fg_tid, True))
        if target_tid and target_tid != cur_tid:
            attached_tgt = bool(u.AttachThreadInput(cur_tid, target_tid, True))
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
    finally:
        if attached_tgt:
            u.AttachThreadInput(cur_tid, target_tid, False)
        if attached_fg:
            u.AttachThreadInput(cur_tid, fg_tid, False)


def _snap_hwnd(hwnd: int, position: str) -> None:
    u = _user32()
    left, top, right, bottom = _get_work_area()
    w = right - left
    h = bottom - top
    hw = w // 2
    hh = h // 2

    if u.IsZoomed(hwnd) or u.IsIconic(hwnd):
        u.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.1)

    if position == "snap_left":
        x, y, ww, wh = left, top, hw, h
    elif position == "snap_right":
        x, y, ww, wh = left + hw, top, w - hw, h
    elif position == "snap_top_left":
        x, y, ww, wh = left, top, hw, hh
    elif position == "snap_top_right":
        x, y, ww, wh = left + hw, top, w - hw, hh
    elif position == "snap_bottom_left":
        x, y, ww, wh = left, top + hh, hw, h - hh
    elif position == "snap_bottom_right":
        x, y, ww, wh = left + hw, top + hh, w - hw, h - hh
    else:  # center
        ww = int(w * 0.72)
        wh = int(h * 0.78)
        x = left + (w - ww) // 2
        y = top + (h - wh) // 2

    u.SetWindowPos(hwnd, 0, int(x), int(y), int(ww), int(wh), SWP_NOZORDER | SWP_SHOWWINDOW)
    u.MoveWindow(hwnd, int(x), int(y), int(ww), int(wh), True)
    _bring_to_front(hwnd)


def manage_window(title_query: str, action: str) -> dict[str, Any]:
    """Pencereyi odaklar, büyütür, küçültür, geri yükler, ekrana yaslar (sol/sağ/köşe/orta) veya kapatır."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Pencere yönetimi yalnızca Windows'ta destekleniyor."}

    act = action.strip().lower()
    if act in {"minimize_all", "show_desktop"}:
        return minimize_all_windows()

    win = _find_window(title_query)
    if not win and act != "close":
        win = _find_or_open_window(title_query, wait_sec=4.0)
    if not win:
        return {"ok": False, "error": f"'{title_query}' ile eşleşen açık pencere bulunamadı."}

    hwnd = win["hwnd"]
    u = _user32()

    if act == "focus":
        _bring_to_front(hwnd)
    elif act == "maximize":
        u.ShowWindow(hwnd, SW_MAXIMIZE)
        _bring_to_front(hwnd)
    elif act == "minimize":
        u.ShowWindow(hwnd, SW_MINIMIZE)
    elif act == "restore":
        u.ShowWindow(hwnd, SW_RESTORE)
        _bring_to_front(hwnd)
    elif act == "close":
        u.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    elif act in {
        "snap_left",
        "snap_right",
        "snap_top_left",
        "snap_top_right",
        "snap_bottom_left",
        "snap_bottom_right",
        "center",
    }:
        _snap_hwnd(hwnd, act)
    else:
        return {
            "ok": False,
            "error": (
                f"Bilinmeyen pencere işlemi: {action}. "
                "Kullanılabilir: focus, maximize, minimize, restore, close, "
                "snap_left, snap_right, snap_top_left, snap_top_right, snap_bottom_left, snap_bottom_right, center"
            ),
        }

    return {"ok": True, "window": win["title"], "process": win["process"], "action": act}


def split_screen(left_window: str, right_window: str) -> dict[str, Any]:
    """İki pencereyi ekranın sol ve sağ yarısına yan yana yerleştirir (açık olmayanı otomatik açar)."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Ekran bölme yalnızca Windows'ta destekleniyor."}

    w_left = _find_or_open_window(left_window, wait_sec=5.0)
    if not w_left:
        return {"ok": False, "error": f"Sol pencere bulunamadı veya açılamadı: '{left_window}'"}

    w_right = _find_or_open_window(right_window, wait_sec=5.0)
    if not w_right:
        return {"ok": False, "error": f"Sağ pencere bulunamadı veya açılamadı: '{right_window}'"}

    _snap_hwnd(w_left["hwnd"], "snap_left")
    time.sleep(0.12)
    _snap_hwnd(w_right["hwnd"], "snap_right")
    return {
        "ok": True,
        "left": w_left["title"],
        "right": w_right["title"],
        "note": f"'{w_left['title']}' sola, '{w_right['title']}' sağa yerleştirildi.",
    }


def minimize_all_windows() -> dict[str, Any]:
    """Tüm açık pencereleri küçültüp masaüstünü gösterir."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Bu işlem yalnızca Windows'ta destekleniyor."}
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"],
            capture_output=True,
            timeout=5,
        )
        return {"ok": True, "action": "minimize_all"}
    except Exception as exc:
        return {"ok": False, "error": f"Pencereler küçültülemedi: {exc}"}
