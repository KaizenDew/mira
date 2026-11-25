from __future__ import annotations

import asyncio
import os
import platform
import shutil
import subprocess
from typing import Any

import psutil

# Yaygın uygulama takma adları (sabit kullanıcı yolu içermez, tüm Windows cihazlarda çalışır)
WINDOWS_APP_MAP: dict[str, list[str]] = {
    "chrome": ["chrome"],
    "google chrome": ["chrome"],
    "edge": ["msedge"],
    "tarayıcı": ["msedge"],
    "notepad": ["notepad"],
    "not defteri": ["notepad"],
    "calc": ["calc"],
    "hesap makinesi": ["calc"],
    "explorer": ["explorer"],
    "dosya gezgini": ["explorer"],
    "paint": ["mspaint"],
    "cmd": ["cmd"],
    "terminal": ["wt", "powershell"],
    "powershell": ["powershell"],
    "vscode": ["code"],
    "vs code": ["code"],
    "visual studio code": ["code"],
    "spotify": ["spotify:"],
    "whatsapp": ["whatsapp:"],
    "ayarlar": ["ms-settings:"],
    "settings": ["ms-settings:"],
    "görev yöneticisi": ["taskmgr"],
    "task manager": ["taskmgr"],
    "word": ["winword"],
    "excel": ["excel"],
    "powerpoint": ["powerpnt"],
    "discord": ["discord:"],
    "steam": ["steam:"],
}


def get_system_status() -> dict[str, Any]:
    cpu = psutil.cpu_percent(interval=0.2)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    battery = psutil.sensors_battery()

    procs: list[dict[str, Any]] = []
    for p in psutil.process_iter(["name", "memory_percent"]):
        try:
            info = p.info
            if info["name"] and (info["memory_percent"] or 0) > 0.5:
                procs.append({"name": info["name"], "ram_pct": round(info["memory_percent"], 1)})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    procs.sort(key=lambda x: x["ram_pct"], reverse=True)

    return {
        "os": f"{platform.system()} {platform.release()}",
        "cpu_percent": round(cpu, 1),
        "ram_percent": round(mem.percent, 1),
        "ram_used_gb": round(mem.used / (1024**3), 1),
        "ram_total_gb": round(mem.total / (1024**3), 1),
        "disk_percent": round(disk.percent, 1),
        "disk_free_gb": round(disk.free / (1024**3), 1),
        "battery_percent": round(battery.percent, 1) if battery else None,
        "battery_plugged": battery.power_plugged if battery else None,
        "top_processes": procs[:5],
    }


def open_app(app_name: str) -> dict[str, Any]:
    raw = app_name.strip()
    key = raw.lower()
    if not key:
        return {"ok": False, "error": "Uygulama adı boş."}

    if platform.system() != "Windows":
        exe = shutil.which(key)
        if exe:
            subprocess.Popen([exe], start_new_session=True)
            return {"ok": True, "opened": raw}
        return {"ok": False, "error": f"'{raw}' bulunamadı."}

    candidates = WINDOWS_APP_MAP.get(key, [raw])
    for target in candidates:
        try:
            if target in {"chrome", "msedge"}:
                from mira.tools.media import _find_browser_exe

                b_exe = _find_browser_exe("chrome" if target == "chrome" else "edge")
                if b_exe:
                    subprocess.Popen([b_exe])
                    return {"ok": True, "opened": raw, "target": b_exe}
            if target.endswith(":"):
                os.startfile(target)  # type: ignore[attr-defined]
                return {"ok": True, "opened": raw, "target": target}
            exe = shutil.which(target)
            if exe:
                subprocess.Popen([exe])
                return {"ok": True, "opened": raw, "target": exe}
            os.startfile(target)  # type: ignore[attr-defined]
            return {"ok": True, "opened": raw, "target": target}
        except OSError:
            continue

    return {"ok": False, "error": f"'{raw}' uygulaması sistemde bulunamadı."}


def close_app(app_name: str) -> dict[str, Any]:
    target = app_name.strip().lower().removesuffix(".exe")
    if not target:
        return {"ok": False, "error": "Kapatılacak uygulama adı boş."}

    closed = 0
    for p in psutil.process_iter(["name"]):
        try:
            pname = (p.info["name"] or "").lower().removesuffix(".exe")
            if pname == target or target in pname:
                p.terminate()
                closed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if closed:
        return {"ok": True, "app": app_name, "terminated_processes": closed}
    return {"ok": False, "error": f"Çalışan '{app_name}' işlemi bulunamadı."}


def set_volume(level: int | None = None, mute: bool | None = None) -> dict[str, Any]:
    if platform.system() != "Windows":
        return {"ok": False, "error": "Ses kontrolü şu an yalnızca Windows'ta destekleniyor."}
    try:
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL, CoInitialize, CoUninitialize
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        CoInitialize()
        try:
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            if mute is not None:
                volume.SetMute(1 if mute else 0, None)
            if level is not None:
                clamped = max(0, min(100, int(level)))
                volume.SetMasterVolumeLevelScalar(clamped / 100.0, None)
            current = round(volume.GetMasterVolumeLevelScalar() * 100)
            is_muted = bool(volume.GetMute())
            return {"ok": True, "volume_percent": current, "muted": is_muted}
        finally:
            CoUninitialize()
    except Exception as exc:
        return {"ok": False, "error": f"Ses ayarlanamadı: {exc}"}


def set_brightness(level: int) -> dict[str, Any]:
    if platform.system() != "Windows":
        return {"ok": False, "error": "Parlaklık kontrolü şu an yalnızca Windows'ta destekleniyor."}
    try:
        import screen_brightness_control as sbc

        clamped = max(0, min(100, int(level)))
        sbc.set_brightness(clamped)
        return {"ok": True, "brightness_percent": clamped}
    except Exception as exc:
        return {"ok": False, "error": f"Parlaklık ayarlanamadı (harici monitör desteklemiyor olabilir): {exc}"}


def power_action(action: str) -> dict[str, Any]:
    act = action.strip().lower()
    if platform.system() != "Windows":
        return {"ok": False, "error": "Güç işlemleri şu an yalnızca Windows'ta destekleniyor."}

    if act == "lock":
        subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"])
        return {"ok": True, "action": "lock"}
    if act == "sleep":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return {"ok": True, "action": "sleep"}
    if act == "shutdown":
        subprocess.Popen(["shutdown", "/s", "/t", "30"])
        return {"ok": True, "action": "shutdown", "note": "30 saniye içinde kapanacak (iptal: shutdown /a)."}
    if act == "restart":
        subprocess.Popen(["shutdown", "/r", "/t", "30"])
        return {"ok": True, "action": "restart", "note": "30 saniye içinde yeniden başlayacak."}
    return {"ok": False, "error": f"Bilinmeyen güç işlemi: {action}. Kullanılabilir: lock, sleep, shutdown, restart"}


async def run_powershell(command: str, timeout: int = 15) -> dict[str, Any]:
    if platform.system() != "Windows":
        return {"ok": False, "error": "PowerShell aracı Windows içindir."}
    if not command.strip():
        return {"ok": False, "error": "Komut boş."}

    proc = await asyncio.create_subprocess_exec(
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return {"ok": False, "error": f"Komut {timeout} saniyede tamamlanamadı ve durduruldu."}

    out = stdout.decode("utf-8", errors="replace").strip()
    err = stderr.decode("utf-8", errors="replace").strip()
    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "stdout": out[:3000],
        "stderr": err[:1500],
    }
