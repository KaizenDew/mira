from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil

from mira.tools import _proc, _winproc

if TYPE_CHECKING:
    from mira.memory import MemoryStore

# Yaygın uygulama takma adları (sabit kullanıcı yolu içermez, tüm Windows cihazlarda çalışır)
WINDOWS_APP_MAP: dict[str, list[str]] = {
    "chrome": ["chrome"],
    "google chrome": ["chrome"],
    "edge": ["msedge"],
    "microsoft edge": ["msedge"],
    "tarayıcı": ["chrome", "msedge"],
    "firefox": ["firefox"],
    "brave": ["brave"],
    "opera": ["opera"],
    "notepad": ["notepad"],
    "not defteri": ["notepad"],
    "calc": ["calc"],
    "hesap makinesi": ["calc"],
    "explorer": ["explorer"],
    "dosya gezgini": ["explorer"],
    "paint": ["mspaint"],
    "snipping tool": ["ms-screenclip:"],
    "ekran alıntısı": ["ms-screenclip:"],
    "cmd": ["cmd"],
    "komut istemi": ["cmd"],
    "terminal": ["wt", "powershell"],
    "windows terminal": ["wt"],
    "powershell": ["powershell"],
    "vscode": ["code"],
    "vs code": ["code"],
    "visual studio code": ["code"],
    "spotify": ["spotify:"],
    "whatsapp": ["whatsapp:"],
    "telegram": ["telegram:", "Telegram"],
    "ayarlar": ["ms-settings:"],
    "settings": ["ms-settings:"],
    "denetim masası": ["control"],
    "control panel": ["control"],
    "görev yöneticisi": ["taskmgr"],
    "task manager": ["taskmgr"],
    "aygıt yöneticisi": ["devmgmt.msc"],
    "word": ["winword"],
    "excel": ["excel"],
    "powerpoint": ["powerpnt"],
    "outlook": ["outlook"],
    "discord": ["discord:"],
    "steam": ["steam:"],
    "slack": ["slack:"],
    "teams": ["msteams:"],
    "zoom": ["zoommtg:", "Zoom"],
    "vlc": ["vlc"],
    "obs": ["obs64"],
    "notion": ["notion:"],
    "postman": ["postman"],
}

TR_WEEKDAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


# ---- Pahalı ölçümler için önbellek ----
# HUD her 4 sn'de bir durum ister (her açık sekme ayrı ayrı); aynı ölçüm tekrarlanmasın.
_cache: dict[str, tuple[float, Any]] = {}
_cache_locks: dict[str, threading.Lock] = {}
_cache_guard = threading.Lock()


def _cached(key: str, ttl: float, fn: Any) -> Any:
    """Aynı anda gelen istekler hesabı tekrarlamaz: biri hesaplar, diğerleri onu bekler."""
    with _cache_guard:
        lock = _cache_locks.setdefault(key, threading.Lock())
    with lock:
        hit = _cache.get(key)
        now = time.monotonic()
        if hit and now - hit[0] < ttl:
            return hit[1]
        val = fn()
        _cache[key] = (time.monotonic(), val)
        return val


def peek_cached(key: str, ttl: float) -> Any:
    """Taze önbellek değeri varsa kilitsiz ve iş parçacığı açmadan döner, yoksa None.
    Sık yoklanan /api/status her istekte iş parçacığı havuzunu beklemesin diye."""
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    return None


def _top_processes(limit: int = 5) -> list[dict[str, Any]]:
    total = psutil.virtual_memory().total
    procs = [{"name": p.name, "ram_pct": round(p.rss / total * 100, 1)} for p in _winproc.list_processes()]
    procs = [p for p in procs if p["ram_pct"] > 0.5]
    procs.sort(key=lambda x: x["ram_pct"], reverse=True)
    return procs[:limit]


psutil.cpu_percent(interval=None)  # ilk ölçümü hazırla; sonraki çağrılar beklemeden döner


def _get_wifi_ssid() -> str | None:
    return _cached("wifi_ssid", 300.0, _read_wifi_ssid)  # netsh pahalı, ağ adı nadiren değişir


def _read_wifi_ssid() -> str | None:
    if platform.system() != "Windows":
        return None
    try:
        res = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        for line in (res.stdout or "").splitlines():
            m = re.match(r"^\s*SSID\s*:\s*(.+)$", line)
            if m:
                ssid = m.group(1).strip()
                if ssid:
                    return ssid
    except Exception:
        pass
    return None


def get_network_info() -> dict[str, Any]:
    """Bilgisayarın ağ arayüzleri, yerel IP adresleri, Wi-Fi SSID ve veri kullanımını döner."""
    hostname = socket.gethostname()
    interfaces: list[dict[str, Any]] = []
    addrs = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    primary_ip = ""

    for name, addr_list in addrs.items():
        st = stats.get(name)
        is_up = bool(st.isup) if st else False
        ipv4 = ""
        mac = ""
        for a in addr_list:
            if a.family == socket.AF_INET and not a.address.startswith("127."):
                ipv4 = a.address
            elif getattr(psutil, "AF_LINK", -1) == a.family:
                mac = a.address
        if ipv4:
            if is_up and not primary_ip:
                primary_ip = ipv4
            interfaces.append(
                {
                    "name": name,
                    "ip": ipv4,
                    "mac": mac,
                    "up": is_up,
                    "speed_mbps": st.speed if st else 0,
                }
            )

    counters = psutil.net_io_counters()
    wifi_ssid = _get_wifi_ssid()
    return {
        "ok": True,
        "hostname": hostname,
        "primary_ip": primary_ip or "Bağlantı yok",
        "wifi_ssid": wifi_ssid,
        "connected": bool(primary_ip),
        "sent_mb": round(counters.bytes_sent / (1024**2), 1) if counters else 0.0,
        "recv_mb": round(counters.bytes_recv / (1024**2), 1) if counters else 0.0,
        "interfaces": interfaces[:6],
    }


def get_system_status() -> dict[str, Any]:
    return _cached("system_status", 2.5, _read_system_status)


def _read_cpu_percent() -> float:
    """Anlık CPU yüzdesi. Beklemesiz ölçüm, sunucu açıldıktan sonraki ilk çağrıda (iş parçacığından)
    0.0 dönüyordu ve Mira "işlemci yüzde sıfır" diyordu; 0.0 gelirse kısa bir örnek alınır."""
    cpu = psutil.cpu_percent(interval=None)
    if cpu <= 0.0:
        cpu = psutil.cpu_percent(interval=0.2)
    return cpu


def _read_system_status() -> dict[str, Any]:
    cpu = _read_cpu_percent()
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    battery = psutil.sensors_battery()
    now = datetime.now()
    uptime_hours = round((now.timestamp() - psutil.boot_time()) / 3600.0, 1)
    procs = _cached("top_processes", 15.0, _top_processes)

    net = get_network_info()

    return {
        "os": f"{platform.system()} {platform.release()}",
        "date": now.strftime("%d.%m.%Y"),
        "time": now.strftime("%H:%M:%S"),
        "weekday": TR_WEEKDAYS[now.weekday()],
        "uptime_hours": uptime_hours,
        "cpu_percent": round(cpu, 1),
        "ram_percent": round(mem.percent, 1),
        "ram_used_gb": round(mem.used / (1024**3), 1),
        "ram_total_gb": round(mem.total / (1024**3), 1),
        "disk_percent": round(disk.percent, 1),
        "disk_free_gb": round(disk.free / (1024**3), 1),
        "battery_percent": round(battery.percent, 1) if battery else None,
        "battery_plugged": battery.power_plugged if battery else None,
        # Ses seviyesi de burada: "ses kaç?" sorusunda model eski bir cevabı kopyalamasın
        **_volume_fields(),
        "network": {
            "primary_ip": net["primary_ip"],
            "wifi_ssid": net["wifi_ssid"],
            "connected": net["connected"],
            "sent_mb": net["sent_mb"],
            "recv_mb": net["recv_mb"],
        },
        "top_processes": procs,
    }


def _find_start_menu_shortcut(query: str) -> str | None:
    """Başlat Menüsü kısayolları (.lnk) içinde uygulama adını arar (her Windows PC'de çalışır)."""
    if platform.system() != "Windows":
        return None
    q = query.strip().lower()
    if len(q) < 2:
        return None
    roots = [
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
        Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
    ]
    for root in roots:
        if not root.exists():
            continue
        try:
            for lnk in root.rglob("*.lnk"):
                if q in lnk.stem.lower():
                    return str(lnk)
        except Exception:
            continue
    return None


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

    # Son çare: Başlat Menüsü kısayollarında ara
    shortcut = _find_start_menu_shortcut(raw)
    if shortcut:
        try:
            os.startfile(shortcut)  # type: ignore[attr-defined]
            return {"ok": True, "opened": raw, "target": shortcut}
        except OSError:
            pass

    return {"ok": False, "error": f"'{raw}' uygulaması sistemde bulunamadı."}


def launch_work_profile(memory: MemoryStore, profile_name: str) -> dict[str, Any]:
    """Kayıtlı bir çalışma profilindeki tüm uygulamaları ve web adreslerini açar."""
    profile = memory.get_profile(profile_name)
    if not profile:
        available = [p["name"] for p in memory.list_profiles()]
        return {
            "ok": False,
            "error": f"'{profile_name}' adlı çalışma profili bulunamadı.",
            "available_profiles": available,
        }

    opened_apps: list[str] = []
    failed_apps: list[str] = []
    for app in profile["apps"]:
        res = open_app(app)
        if res.get("ok"):
            opened_apps.append(app)
        else:
            failed_apps.append(app)

    opened_urls: list[str] = []
    if profile["urls"]:
        from mira.tools.media import open_in_browser

        for url in profile["urls"]:
            u = url if url.startswith(("http://", "https://")) else f"https://{url}"
            open_in_browser(u, preferred_browser="chrome")
            opened_urls.append(u)

    return {
        "ok": True,
        "profile": profile["name"],
        "opened_apps": opened_apps,
        "failed_apps": failed_apps,
        "opened_urls": opened_urls,
    }


def close_app(app_name: str) -> dict[str, Any]:
    target = app_name.strip().lower().removesuffix(".exe")
    if not target:
        return {"ok": False, "error": "Kapatılacak uygulama adı boş."}

    closed = 0
    for proc in _winproc.list_processes():
        try:
            pname = proc.name.lower().removesuffix(".exe")
            if pname == target or target in pname:
                psutil.Process(proc.pid).terminate()
                closed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if closed:
        return {"ok": True, "app": app_name, "terminated_processes": closed}
    return {"ok": False, "error": f"Çalışan '{app_name}' işlemi bulunamadı."}


def _volume_fields() -> dict[str, Any]:
    if platform.system() != "Windows":
        return {}
    v = set_volume()  # argümansız: yalnızca okur
    return {"volume_percent": v["volume_percent"], "volume_muted": v["muted"]} if v.get("ok") else {}


def _endpoint_volume(device: Any, cast: Any, pointer: Any, iface: Any, clsctx: Any) -> Any:
    """pycaw 2025+ GetSpeakers() bir AudioDevice sarmalayıcısı döner (Activate yok, EndpointVolume var);
    eski sürümler ham IMMDevice döner. İkisiyle de çalışır."""
    endpoint = getattr(device, "EndpointVolume", None)
    if endpoint is not None:
        return endpoint
    return cast(device.Activate(iface._iid_, clsctx, None), pointer(iface))


def set_volume(level: int | None = None, mute: bool | None = None, change: int | None = None) -> dict[str, Any]:
    """level: kesin yüzde; change: mevcut sese göre artış/azalış (+10, -15). Hiçbiri verilmezse
    hiçbir şeyi değiştirmez, yalnızca mevcut ses seviyesini okur."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Ses kontrolü şu an yalnızca Windows'ta destekleniyor."}
    try:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL, CoInitialize, CoUninitialize
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        CoInitialize()
        try:
            volume = _endpoint_volume(AudioUtilities.GetSpeakers(), cast, POINTER, IAudioEndpointVolume, CLSCTX_ALL)
            before = round(volume.GetMasterVolumeLevelScalar() * 100)
            if mute is not None:
                volume.SetMute(1 if mute else 0, None)
            if level is None and change:
                level = before + int(change)
                if change > 0 and volume.GetMute():
                    volume.SetMute(0, None)  # sessizdeyken "sesi aç" sesi de açsın
            if level is not None:
                clamped = max(0, min(100, int(level)))
                volume.SetMasterVolumeLevelScalar(clamped / 100.0, None)
            current = round(volume.GetMasterVolumeLevelScalar() * 100)
            is_muted = bool(volume.GetMute())
            out: dict[str, Any] = {"ok": True, "volume_percent": current, "previous_percent": before, "muted": is_muted}
            if level is None and mute is None:
                # Model bu okumayı "yükselttim" diye anlatıyordu (2026-12-01)
                out["note"] = "Yalnızca okundu, ses DEĞİŞMEDİ. Değiştirmek için level ya da change ver."
            elif change and current == before:
                out["note"] = "Ses zaten sınırda (0 ya da 100), değişmedi."
            return out
        finally:
            CoUninitialize()
    except Exception as exc:
        return {"ok": False, "error": f"Ses ayarlanamadı: {exc}"}


def list_audio_apps() -> dict[str, Any]:
    """Şu an ses oturumu açık olan Windows uygulamalarını ve ses seviyelerini listeler."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Uygulama sesi kontrolü yalnızca Windows'ta destekleniyor."}
    try:
        from comtypes import CoInitialize, CoUninitialize
        from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume

        CoInitialize()
        try:
            sessions = AudioUtilities.GetAllSessions()
            apps: list[dict[str, Any]] = []
            seen: set[str] = set()
            for s in sessions:
                if not s.Process:
                    continue
                name = s.Process.name()
                if name.lower() in seen:
                    continue
                seen.add(name.lower())
                vol = s._ctl.QueryInterface(ISimpleAudioVolume)
                apps.append(
                    {
                        "app": name,
                        "volume_percent": round(vol.GetMasterVolume() * 100),
                        "muted": bool(vol.GetMute()),
                    }
                )
            return {"ok": True, "count": len(apps), "apps": apps}
        finally:
            CoUninitialize()
    except Exception as exc:
        return {"ok": False, "error": f"Ses oturumları okunamadı: {exc}"}


def set_app_volume(app_name: str, level: int | None = None, mute: bool | None = None) -> dict[str, Any]:
    """Belirli bir uygulamanın (ör. Chrome, Spotify, Discord) ses seviyesini veya sessiz durumunu ayarlar."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Uygulama sesi kontrolü yalnızca Windows'ta destekleniyor."}
    target = app_name.strip().lower().removesuffix(".exe")
    if not target:
        return {"ok": False, "error": "Uygulama adı boş."}

    try:
        from comtypes import CoInitialize, CoUninitialize
        from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume

        CoInitialize()
        try:
            sessions = AudioUtilities.GetAllSessions()
            matched: list[str] = []
            final_vol: int | None = None
            final_mute: bool | None = None
            for s in sessions:
                if not s.Process:
                    continue
                pname = s.Process.name().lower().removesuffix(".exe")
                if target == pname or target in pname:
                    vol = s._ctl.QueryInterface(ISimpleAudioVolume)
                    if level is not None:
                        clamped = max(0, min(100, int(level)))
                        vol.SetMasterVolume(clamped / 100.0, None)
                    if mute is not None:
                        vol.SetMute(1 if mute else 0, None)
                    final_vol = round(vol.GetMasterVolume() * 100)
                    final_mute = bool(vol.GetMute())
                    matched.append(s.Process.name())

            if not matched:
                return {
                    "ok": False,
                    "error": f"'{app_name}' için aktif ses oturumu bulunamadı (uygulama şu an ses üretmiyor olabilir).",
                }
            return {
                "ok": True,
                "app": matched[0],
                "sessions_updated": len(matched),
                "volume_percent": final_vol,
                "muted": final_mute,
            }
        finally:
            CoUninitialize()
    except Exception as exc:
        return {"ok": False, "error": f"Uygulama sesi ayarlanamadı: {exc}"}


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

    code, stdout, stderr = await _proc.run(_proc.powershell_args(command), timeout=timeout)
    if code is None:
        return {"ok": False, "error": f"Komut {timeout} saniyede tamamlanamadı ve durduruldu."}

    out = stdout.decode("utf-8", errors="replace").strip()
    err = stderr.decode("utf-8", errors="replace").strip()
    return {
        "ok": code == 0,
        "exit_code": code,
        "stdout": out[:3000],
        "stderr": err[:1500],
    }
