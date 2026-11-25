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


def _enable_dpi_awareness() -> None:
    if platform.system() != "Windows":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _get_work_area() -> tuple[int, int, int, int]:
    """Görev çubuğu hariç kullanılabilir masaüstü çalışma alanını (left, top, right, bottom) döner."""
    _enable_dpi_awareness()
    rect = wintypes.RECT()
    ok = ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
    if ok and rect.right > rect.left and rect.bottom > rect.top:
        return rect.left, rect.top, rect.right, rect.bottom
    user32 = ctypes.windll.user32
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def _enumerate_windows() -> list[dict[str, Any]]:
    if platform.system() != "Windows":
        return []

    user32 = ctypes.windll.user32
    results: list[dict[str, Any]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def enum_cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title in {"Program Manager", "Windows Input Experience", "Settings"}:
            return True

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = ""
        try:
            proc_name = psutil.Process(pid.value).name()
        except Exception:
            pass

        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        width = max(0, rect.right - rect.left)
        height = max(0, rect.bottom - rect.top)
        if width < 80 or height < 50:
            return True

        is_min = bool(user32.IsIconic(hwnd))
        is_max = bool(user32.IsZoomed(hwnd))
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
        return True

    user32.EnumWindows(enum_cb, 0)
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

    # Belki az önce açılmıştır, kısa bekle
    time.sleep(0.8)
    win = _find_window(query)
    if win:
        return win

    # Açık değilse uygulamayı başlat ve pencerenin oluşmasını bekle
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
    user32 = ctypes.windll.user32
    # Windows foreground kilidini aşmak için Alt tuşu hilesi olmadan güvenli odaklama
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)


def _snap_hwnd(hwnd: int, position: str) -> None:
    user32 = ctypes.windll.user32
    left, top, right, bottom = _get_work_area()
    w = right - left
    h = bottom - top
    hw = w // 2
    hh = h // 2

    # Maksimum veya küçültülmüş pencereyi önce normal moda çekip yerleşmesine fırsat ver
    if user32.IsZoomed(hwnd) or user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.08)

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

    user32.MoveWindow(hwnd, int(x), int(y), int(ww), int(wh), True)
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
    user32 = ctypes.windll.user32

    if act == "focus":
        _bring_to_front(hwnd)
    elif act == "maximize":
        user32.ShowWindow(hwnd, SW_MAXIMIZE)
        _bring_to_front(hwnd)
    elif act == "minimize":
        user32.ShowWindow(hwnd, SW_MINIMIZE)
    elif act == "restore":
        user32.ShowWindow(hwnd, SW_RESTORE)
        _bring_to_front(hwnd)
    elif act == "close":
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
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
    time.sleep(0.1)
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
