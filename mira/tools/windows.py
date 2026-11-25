from __future__ import annotations

import ctypes
from ctypes import wintypes
import platform
import subprocess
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


def _get_work_area() -> tuple[int, int, int, int]:
    """Görev çubuğu hariç kullanılabilir masaüstü çalışma alanını (left, top, right, bottom) döner."""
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
        if not title or title in {"Program Manager", "Windows Input Experience"}:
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
                "bounds": {
                    "x": rect.left,
                    "y": rect.top,
                    "width": max(0, rect.right - rect.left),
                    "height": max(0, rect.bottom - rect.top),
                },
            }
        )
        return True

    user32.EnumWindows(enum_cb, 0)
    return results


def _find_window(query: str) -> dict[str, Any] | None:
    q = query.strip().lower()
    if not q:
        return None
    wins = _enumerate_windows()
    # Önce tam/başlık eşleşmesi, sonra süreç adı eşleşmesi
    for w in wins:
        if q in w["title"].lower():
            return w
    for w in wins:
        if q in (w["process"] or "").lower():
            return w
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


def _snap_hwnd(hwnd: int, position: str) -> None:
    user32 = ctypes.windll.user32
    left, top, right, bottom = _get_work_area()
    w = right - left
    h = bottom - top
    hw = w // 2
    hh = h // 2

    user32.ShowWindow(hwnd, SW_RESTORE)
    if position == "snap_left":
        user32.MoveWindow(hwnd, left, top, hw, h, True)
    elif position == "snap_right":
        user32.MoveWindow(hwnd, left + hw, top, w - hw, h, True)
    elif position == "snap_top_left":
        user32.MoveWindow(hwnd, left, top, hw, hh, True)
    elif position == "snap_top_right":
        user32.MoveWindow(hwnd, left + hw, top, w - hw, hh, True)
    elif position == "snap_bottom_left":
        user32.MoveWindow(hwnd, left, top + hh, hw, h - hh, True)
    elif position == "snap_bottom_right":
        user32.MoveWindow(hwnd, left + hw, top + hh, w - hw, h - hh, True)
    elif position == "center":
        cw = int(w * 0.72)
        ch = int(h * 0.78)
        cx = left + (w - cw) // 2
        cy = top + (h - ch) // 2
        user32.MoveWindow(hwnd, cx, cy, cw, ch, True)
    user32.SetForegroundWindow(hwnd)


def manage_window(title_query: str, action: str) -> dict[str, Any]:
    """Pencereyi odaklar, büyütür, küçültür, geri yükler, ekrana yaslar (sol/sağ/köşe/orta) veya kapatır."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Pencere yönetimi yalnızca Windows'ta destekleniyor."}

    act = action.strip().lower()
    if act in {"minimize_all", "show_desktop"}:
        return minimize_all_windows()

    win = _find_window(title_query)
    if not win:
        return {"ok": False, "error": f"'{title_query}' ile eşleşen açık pencere bulunamadı."}

    hwnd = win["hwnd"]
    user32 = ctypes.windll.user32

    if act == "focus":
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
    elif act == "maximize":
        user32.ShowWindow(hwnd, SW_MAXIMIZE)
        user32.SetForegroundWindow(hwnd)
    elif act == "minimize":
        user32.ShowWindow(hwnd, SW_MINIMIZE)
    elif act == "restore":
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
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
    """İki açık pencereyi ekranın sol ve sağ yarısına yan yana yerleştirir."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Ekran bölme yalnızca Windows'ta destekleniyor."}

    w_left = _find_window(left_window)
    w_right = _find_window(right_window)
    if not w_left:
        return {"ok": False, "error": f"Sol pencere bulunamadı: '{left_window}'"}
    if not w_right:
        return {"ok": False, "error": f"Sağ pencere bulunamadı: '{right_window}'"}

    _snap_hwnd(w_left["hwnd"], "snap_left")
    _snap_hwnd(w_right["hwnd"], "snap_right")
    return {
        "ok": True,
        "left": w_left["title"],
        "right": w_right["title"],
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
