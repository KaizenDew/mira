from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess
import tempfile
import time
from typing import Any

import psutil

# ---- Ghost Type R: Win32 SendInput Unicode klavye enjeksiyonu ----
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_RETURN = 0x0D
VK_TAB = 0x09


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def _send_unicode_char(ch: str) -> None:
    user32 = ctypes.windll.user32
    if ch == "\n":
        down = _INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=VK_RETURN, wScan=0, dwFlags=0)))
        up = _INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=VK_RETURN, wScan=0, dwFlags=KEYEVENTF_KEYUP)),
        )
        arr = (_INPUT * 2)(down, up)
        user32.SendInput(2, arr, ctypes.sizeof(_INPUT))
        return
    if ch == "\t":
        down = _INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=VK_TAB, wScan=0, dwFlags=0)))
        up = _INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=VK_TAB, wScan=0, dwFlags=KEYEVENTF_KEYUP)),
        )
        arr = (_INPUT * 2)(down, up)
        user32.SendInput(2, arr, ctypes.sizeof(_INPUT))
        return

    # UTF-16LE kod birimleri (Türkçe karakterler ve emojiler dahil tam Unicode desteği)
    encoded = ch.encode("utf-16-le")
    for i in range(0, len(encoded), 2):
        code_unit = int.from_bytes(encoded[i : i + 2], "little")
        down = _INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=KEYEVENTF_UNICODE)),
        )
        up = _INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)),
        )
        arr = (_INPUT * 2)(down, up)
        user32.SendInput(2, arr, ctypes.sizeof(_INPUT))


def ghost_type_r(
    text: str,
    speed: str = "human",
    press_enter: bool = False,
    target_window: str = "",
    delay_before: float = 0.35,
) -> dict[str, Any]:
    """
    Ghost Type R: Odaktaki pencereye (veya hedef pencereye odaklanıp) Türkçe Unicode desteğiyle
    gerçek klavye tuş vuruşları gibi metin yazar.
    speed: 'instant' | 'fast' | 'human'
    """
    if platform.system() != "Windows":
        return {"ok": False, "error": "Ghost Type R yalnızca Windows'ta destekleniyor."}
    if not text:
        return {"ok": False, "error": "Yazılacak metin boş."}

    focused_title = ""
    if target_window.strip():
        from mira.tools.windows import manage_window

        res = manage_window(target_window, "focus")
        if not res.get("ok"):
            return res
        focused_title = res.get("window", "")

    if delay_before > 0:
        time.sleep(min(3.0, float(delay_before)))

    mode = (speed or "human").strip().lower()
    clean_text = text.replace("\r\n", "\n")

    for ch in clean_text:
        _send_unicode_char(ch)
        if mode == "human":
            time.sleep(random.uniform(0.022, 0.062))
        elif mode == "fast":
            time.sleep(0.006)
        # instant: gecikme yok

    if press_enter:
        time.sleep(0.04)
        _send_unicode_char("\n")

    return {
        "ok": True,
        "engine": "Ghost Type R",
        "chars_typed": len(clean_text),
        "speed": mode,
        "pressed_enter": bool(press_enter),
        "target_window": focused_title or "aktif pencere",
    }


# ---- Sistem Tanı ve Onarım Yardımcıları ----
def _dir_size_mb(path: Path, max_files: int = 2000) -> float:
    total = 0
    count = 0
    try:
        for p in path.rglob("*"):
            count += 1
            if count > max_files:
                break
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    continue
    except OSError:
        pass
    return round(total / (1024**2), 1)


def diagnose_system() -> dict[str, Any]:
    """Sistem sağlığını (CPU, RAM, disk boşluğu, geçici dosya boyutu, ağ durumu) hızlıca tarar."""
    cpu = psutil.cpu_percent(interval=0.25)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    temp_dir = Path(tempfile.gettempdir())
    temp_mb = _dir_size_mb(temp_dir)

    issues: list[str] = []
    suggestions: list[str] = []

    if cpu > 85:
        issues.append(f"CPU kullanımı çok yüksek (%{cpu:.0f}).")
        suggestions.append("Yoğun işlemleri kontrol edip gereksiz uygulamaları kapatabilirsin.")
    if mem.percent > 85:
        issues.append(f"RAM kullanımı yüksek (%{mem.percent:.0f}).")
        suggestions.append("Tarayıcı sekmelerini veya yüksek bellekli uygulamaları kapatabilirsin.")
    if disk.percent > 90:
        issues.append(f"Sistem diski neredeyse dolu (%{disk.percent:.0f}, {round(disk.free / (1024**3), 1)} GB boş).")
        suggestions.append("İndirilenler temizliği ve geçici dosya temizliği (clean_temp) önerilir.")
    if temp_mb > 500:
        issues.append(f"Geçici klasörde ({temp_dir}) ~{temp_mb} MB birikmiş dosya var.")
        suggestions.append("system_repair(action='clean_temp') ile temizleyebilirsin.")

    from mira.tools.system import get_network_info

    net = get_network_info()
    if not net["connected"]:
        issues.append("Aktif yerel ağ IP bağlantısı algılanamadı.")
        suggestions.append("system_repair(action='flush_dns') veya ağ bağdaştırıcısını kontrol et.")

    return {
        "ok": True,
        "healthy": len(issues) == 0,
        "cpu_percent": round(cpu, 1),
        "ram_percent": round(mem.percent, 1),
        "disk_percent": round(disk.percent, 1),
        "disk_free_gb": round(disk.free / (1024**3), 1),
        "temp_folder_mb": temp_mb,
        "network_connected": net["connected"],
        "issues": issues,
        "suggestions": suggestions,
    }


def _clean_temp_files() -> dict[str, Any]:
    temp_dir = Path(tempfile.gettempdir())
    removed = 0
    skipped = 0
    freed_bytes = 0
    for item in temp_dir.iterdir():
        try:
            if item.is_file() or item.is_symlink():
                sz = item.stat().st_size
                item.unlink()
                freed_bytes += sz
                removed += 1
            elif item.is_dir():
                shutil.rmtree(item)
                removed += 1
        except OSError:
            skipped += 1
            continue
    return {
        "ok": True,
        "action": "clean_temp",
        "removed_items": removed,
        "skipped_in_use": skipped,
        "freed_mb": round(freed_bytes / (1024**2), 2),
    }


async def system_repair(action: str) -> dict[str, Any]:
    """
    Belirli Windows sistem sorunları için güvenli onarım yardımcıları:
    - flush_dns: DNS önbelleğini temizler
    - clean_temp: Kullanıcı geçici (%TEMP%) dosyalarını temizler
    - restart_explorer: Donan görev çubuğu/masaüstü için explorer.exe'yi yeniden başlatır
    - network_refresh: DNS önbelleğini temizler ve ağ bilgilerini yeniler
    - restart_audio: Windows Ses hizmetini yeniden başlatmayı dener
    - sfc_verify: Sistem dosya bütünlüğünü salt-okunur doğrular (sfc /verifyonly)
    """
    if platform.system() != "Windows":
        return {"ok": False, "error": "Sistem onarım yardımcıları yalnızca Windows'ta destekleniyor."}

    act = action.strip().lower()
    if act == "clean_temp":
        return await asyncio.to_thread(_clean_temp_files)

    if act == "flush_dns":
        proc = await asyncio.create_subprocess_exec(
            "ipconfig", "/flushdns", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=10)
        return {
            "ok": proc.returncode == 0,
            "action": "flush_dns",
            "output": (out.decode("utf-8", errors="replace") or err.decode("utf-8", errors="replace")).strip()[:800],
        }

    if act == "network_refresh":
        proc = await asyncio.create_subprocess_exec(
            "cmd", "/c", "ipconfig /flushdns && ipconfig /registerdns",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=15)
        return {
            "ok": proc.returncode == 0,
            "action": "network_refresh",
            "output": (out.decode("utf-8", errors="replace") or err.decode("utf-8", errors="replace")).strip()[:800],
        }

    if act == "restart_explorer":
        subprocess.run(["taskkill", "/f", "/im", "explorer.exe"], capture_output=True, timeout=5)
        await asyncio.sleep(0.6)
        subprocess.Popen(["explorer.exe"])
        return {"ok": True, "action": "restart_explorer", "note": "Windows Explorer yeniden başlatıldı."}

    if act == "restart_audio":
        proc = await asyncio.create_subprocess_exec(
            "powershell", "-NoProfile", "-Command", "Restart-Service -Name Audiosrv -Force",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=15)
        if proc.returncode != 0:
            return {
                "ok": False,
                "action": "restart_audio",
                "error": "Ses hizmetini yeniden başlatmak için yönetici yetkisi gerekebilir: "
                + err.decode("utf-8", errors="replace").strip()[:400],
            }
        return {"ok": True, "action": "restart_audio", "note": "Windows Ses hizmeti yeniden başlatıldı."}

    if act == "sfc_verify":
        proc = await asyncio.create_subprocess_exec(
            "sfc", "/verifyonly", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=45)
        except asyncio.TimeoutError:
            proc.kill()
            return {"ok": False, "action": "sfc_verify", "error": "Doğrulama zaman aşımına uğradı."}
        text_out = (out.decode("utf-16", errors="ignore") or out.decode("utf-8", errors="replace")).strip()
        if not text_out:
            text_out = err.decode("utf-8", errors="replace").strip()
        return {"ok": proc.returncode == 0, "action": "sfc_verify", "output": text_out[:1200]}

    return {
        "ok": False,
        "error": (
            f"Bilinmeyen onarım işlemi: {action}. "
            "Kullanılabilir: flush_dns, clean_temp, restart_explorer, network_refresh, restart_audio, sfc_verify"
        ),
    }
