from __future__ import annotations

import asyncio
import ctypes
import os
import platform
import re
import shutil
import subprocess
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

import httpx
import psutil

# Windows Sanal Tuş Kodları
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002

MEDIA_VK = {
    "play_pause": VK_MEDIA_PLAY_PAUSE,
    "play": VK_MEDIA_PLAY_PAUSE,
    "pause": VK_MEDIA_PLAY_PAUSE,
    "next": VK_MEDIA_NEXT_TRACK,
    "previous": VK_MEDIA_PREV_TRACK,
    "prev": VK_MEDIA_PREV_TRACK,
    "stop": VK_MEDIA_STOP,
}

SIMPLE_VK: dict[str, int] = {
    "space": 0x20,
    "enter": 0x0D,
    "esc": 0x1B,
    "tab": 0x09,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "f5": 0x74,
    "f11": 0x7A,
    "ctrl": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
}


def _tap_vk(vk: int) -> None:
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.04)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def _press_combo(keys: list[int]) -> None:
    user32 = ctypes.windll.user32
    for vk in keys:
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.03)
    for vk in reversed(keys):
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)


def _find_browser_exe(preferred: str = "chrome") -> str | None:
    pref = preferred.strip().lower()
    if pref in {"chrome", "google chrome"}:
        found = shutil.which("chrome")
        if found:
            return found
        candidates = [
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ]
        for c in candidates:
            if c.exists():
                return str(c)
    elif pref in {"edge", "msedge"}:
        found = shutil.which("msedge")
        if found:
            return found
        candidates = [
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
        ]
        for c in candidates:
            if c.exists():
                return str(c)
    return None


def open_in_browser(url: str, preferred_browser: str = "") -> str:
    """URL'yi tercihen Chrome/Edge'de yeni sekme olarak açar (cmd.exe kullanmadan, doğrudan ShellExecuteW/Popen ile)."""
    if platform.system() == "Windows":
        from ctypes import wintypes

        shell32 = ctypes.windll.shell32
        shell32.ShellExecuteW.argtypes = [
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            ctypes.c_int,
        ]
        shell32.ShellExecuteW.restype = ctypes.c_void_p

        if preferred_browser:
            exe = _find_browser_exe(preferred_browser)
            if exe:
                # Chrome zaten açıksa önce penceresini öne getir, sonra URL'yi gönder
                if preferred_browser.strip().lower() in {"chrome", "google chrome"} and _is_process_running("chrome"):
                    try:
                        focus_window("chrome")
                        time.sleep(0.15)
                    except Exception:
                        pass
                try:
                    subprocess.Popen([exe, url])
                    return preferred_browser
                except OSError:
                    rc = shell32.ShellExecuteW(None, "open", exe, f'"{url}"', None, 1)
                    if rc and int(rc) > 32:
                        return preferred_browser

        rc = shell32.ShellExecuteW(None, "open", url, None, None, 1)
        if rc and int(rc) > 32:
            return "default_browser"
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            return "default_browser"
        except OSError:
            pass
    elif preferred_browser:
        exe = _find_browser_exe(preferred_browser)
        if exe:
            subprocess.Popen([exe, url])
            return preferred_browser
    webbrowser.open_new_tab(url)
    return "default_browser"


def media_control(action: str) -> dict[str, Any]:
    """Windows genel medya tuşlarını gönderir (Spotify, Chrome, YouTube, VLC hepsinde çalışır)."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Medya kontrolü şu an yalnızca Windows'ta destekleniyor."}
    act = action.strip().lower()
    vk = MEDIA_VK.get(act)
    if not vk:
        return {"ok": False, "error": f"Bilinmeyen medya komutu: {action}. Kullanılabilir: play_pause, next, previous, stop"}
    _tap_vk(vk)
    return {"ok": True, "action": act}


def focus_window(title_query: str) -> dict[str, Any]:
    """Başlığında verilen kelime geçen pencereyi öne getirir (64-bit Win32 windows.py üzerinden)."""
    from mira.tools.windows import manage_window

    return manage_window(title_query, "focus")


def send_hotkey(keys: str) -> dict[str, Any]:
    """Klavye kısayolu gönderir (ör: 'space', 'alt+tab', 'win+d', 'ctrl+t', 'f')."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Kısayol gönderme yalnızca Windows'ta destekleniyor."}

    parts = [p.strip().lower() for p in keys.split("+") if p.strip()]
    if not parts:
        return {"ok": False, "error": "Tuş belirtilmedi."}

    vks: list[int] = []
    for p in parts:
        if p in SIMPLE_VK:
            vks.append(SIMPLE_VK[p])
        elif len(p) == 1 and p.isalnum():
            vks.append(ord(p.upper()))
        else:
            return {"ok": False, "error": f"Desteklenmeyen tuş: {p}"}

    _press_combo(vks)
    return {"ok": True, "sent": "+".join(parts)}


def _is_process_running(name: str) -> bool:
    target = name.lower()
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower().startswith(target):
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def _find_spotify_track_url(query: str) -> str | None:
    """Şarkı adından doğrudan open.spotify.com/track/<id> linkini bulur."""
    pat = re.compile(r"https?://open\.spotify\.com/(?:intl-[a-z]{2}/)?track/([A-Za-z0-9]{22})")
    # 1. DuckDuckGo API (site: olmadan daha yüksek isabet)
    try:
        from duckduckgo_search import DDGS

        with DDGS() as ddgs:
            for q in (f"{query} open.spotify.com/track", f"{query} spotify"):
                for item in ddgs.text(q, max_results=6):
                    for field in (item.get("href", ""), item.get("body", "")):
                        m = pat.search(field)
                        if m:
                            return f"https://open.spotify.com/track/{m.group(1)}"
    except Exception:
        pass

    # 2. Doğrudan HTML arama yedeği
    try:
        search_u = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(query + ' open.spotify.com track')}"
        resp = httpx.get(
            search_u,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"},
            timeout=6.0,
            follow_redirects=True,
        )
        decoded = urllib.parse.unquote(resp.text)
        m = pat.search(decoded)
        if m:
            return f"https://open.spotify.com/track/{m.group(1)}"
    except Exception:
        pass
    return None


def _click_play_button_uia(window_keyword: str = "Spotify", exclude_bottom_bar: bool = True) -> bool:
    """
    Windows UIAutomation ile Chrome/Spotify ana içerik alanındaki (alt oynatıcı barı HARİÇ)
    aranan şarkının 'Çal' / 'Play' butonuna gerçek tıklama yapar.
    """
    if platform.system() != "Windows":
        return False

    ps_script = r"""
$kw = $env:MIRA_WIN_KW
$exclBottom = ($env:MIRA_EXCL_BOTTOM -eq "1")
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class MiraMouse {
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
    public static void Click(int x, int y) {
        SetCursorPos(x, y);
        System.Threading.Thread.Sleep(50);
        mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
        System.Threading.Thread.Sleep(35);
        mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
    }
}
"@

$root = [System.Windows.Automation.AutomationElement]::RootElement
$wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
$targetWin = $null
foreach ($w in $wins) {
    $nm = $w.Current.Name
    if ($nm -and ($nm.ToLower().Contains($kw.ToLower()) -or $nm.ToLower().Contains("chrome"))) {
        if ($nm.ToLower().Contains($kw.ToLower())) { $targetWin = $w; break }
        if (-not $targetWin) { $targetWin = $w }
    }
}
if (-not $targetWin) { Write-Output "NO_WIN"; exit 0 }

$winRect = $targetWin.Current.BoundingRectangle
$minTop = $winRect.Top + 130
$maxBottom = if ($exclBottom) { $winRect.Bottom - 160 } else { $winRect.Bottom }

$btnCond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button
)
$btns = $targetWin.FindAll([System.Windows.Automation.TreeScope]::Descendants, $btnCond)
foreach ($b in $btns) {
    $bn = ($b.Current.Name -as [string])
    if (-not $bn) { continue }
    $low = $bn.Trim().ToLower()
    $isPlay = ($low -eq "çal" -or $low -eq "play" -or $low -eq "oynat" -or $low.StartsWith("çal ") -or $low.StartsWith("play ") -or $low.EndsWith(" çal") -or $low.Contains("oynat"))
    if (-not $isPlay) { continue }
    $rect = $b.Current.BoundingRectangle
    if ($rect.Width -lt 20 -or $rect.Height -lt 20) { continue }
    if ($rect.Top -lt $minTop -or $rect.Bottom -gt $maxBottom) { continue }
    try {
        $pat = $b.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
        $pat.Invoke()
        Write-Output "INVOKED:$bn"
        exit 0
    } catch {
        $cx = [int]($rect.Left + $rect.Width / 2)
        $cy = [int]($rect.Top + $rect.Height / 2)
        [MiraMouse]::Click($cx, $cy)
        Write-Output "CLICKED:$bn"
        exit 0
    }
}
Write-Output "NO_BTN"
"""
    try:
        env = {
            **os.environ,
            "MIRA_WIN_KW": window_keyword,
            "MIRA_EXCL_BOTTOM": "1" if exclude_bottom_bar else "0",
        }
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=10,
            env=env,
        )
        out = (res.stdout or "").strip()
        return out.startswith("INVOKED:") or out.startswith("CLICKED:")
    except Exception:
        return False


def _play_spotify_web_sync(query: str, browser: str = "chrome") -> dict[str, Any]:
    q = query.strip()
    track_url = _find_spotify_track_url(q) if q else None
    url = track_url or (f"https://open.spotify.com/search/{urllib.parse.quote(q)}" if q else "https://open.spotify.com/")
    opened_with = open_in_browser(url, preferred_browser=browser or "chrome")
    clicked = False

    if platform.system() == "Windows":
        # Spotify Web Player'ın yüklenmesini bekle, pencereyi öne getir ve ana içerikteki şarkının Çal butonuna bas
        time.sleep(4.5)
        focused = focus_window("spotify")
        if not focused.get("ok"):
            focus_window("chrome")
        time.sleep(0.5)
        # Şarkı arandıysa alt oynatıcı barını (eski şarkıyı) HARİÇ tut!
        clicked = _click_play_button_uia("Spotify", exclude_bottom_bar=bool(q))
        if not clicked and not q:
            _tap_vk(VK_MEDIA_PLAY_PAUSE)
            time.sleep(0.3)
            _tap_vk(SIMPLE_VK["space"])

    return {
        "ok": True,
        "platform": "spotify_web",
        "browser": opened_with,
        "url": url,
        "query": q,
        "direct_track": bool(track_url),
        "auto_played": clicked,
        "note": (
            "Aranan şarkı Chrome'da açıldı ve Çal butonuna basıldı."
            if clicked
            else (
                "Aranan şarkı Chrome'da açıldı ama sayfadaki Çal butonu henüz yüklenmedi; bir tıkla başlatabilirsin."
                if q
                else "Spotify Web açıldı ve oynatma başlatıldı."
            )
        ),
    }


def _play_spotify_sync(query: str, browser: str = "") -> dict[str, Any]:
    if platform.system() != "Windows":
        return _play_spotify_web_sync(query, browser)

    # Kullanıcı tarayıcı / Chrome belirttiyse doğrudan Spotify Web aç
    if browser and browser.strip().lower() in {"chrome", "edge", "browser", "web", "tarayıcı"}:
        return _play_spotify_web_sync(query, browser)

    already_open = _is_process_running("spotify")
    try:
        if not query.strip():
            os.startfile("spotify:")  # type: ignore[attr-defined]
            time.sleep(2.5 if not already_open else 0.8)
            _tap_vk(VK_MEDIA_PLAY_PAUSE)
            return {"ok": True, "platform": "spotify_app", "action": "resumed_playback"}

        q = query.strip()
        track_url = _find_spotify_track_url(q)
        if track_url:
            track_id = track_url.rstrip("/").split("/")[-1]
            os.startfile(f"spotify:track:{track_id}")  # type: ignore[attr-defined]
        else:
            encoded = urllib.parse.quote(q)
            os.startfile(f"spotify:search:{encoded}")  # type: ignore[attr-defined]

        time.sleep(3.8 if not already_open else 2.4)
        focus_window("spotify")
        time.sleep(0.4)
        clicked = _click_play_button_uia("Spotify", exclude_bottom_bar=True)
        return {
            "ok": True,
            "platform": "spotify_app",
            "query": q,
            "direct_track": bool(track_url),
            "auto_played": clicked,
            "note": (
                "Spotify uygulamasında şarkı açıldı ve Çal butonuna basıldı."
                if clicked
                else "Spotify uygulamasında şarkı açıldı; Çal butonu henüz yüklenmediyse tek tıkla başlatabilirsin."
            ),
        }
    except OSError:
        # Spotify masaüstü uygulaması kurulu değilse otomatik olarak Chrome'da Spotify Web'i aç!
        return _play_spotify_web_sync(query, browser or "chrome")


async def _play_youtube_async(query: str, browser: str = "") -> dict[str, Any]:
    q = query.strip()
    if not q:
        opened = open_in_browser("https://www.youtube.com", preferred_browser=browser)
        return {"ok": True, "platform": "youtube", "browser": opened, "url": "https://www.youtube.com"}

    search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}"
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
            resp = await client.get(
                search_url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"},
            )
            match = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', resp.text)
            if match:
                vid = match.group(1)
                watch_url = f"https://www.youtube.com/watch?v={vid}&autoplay=1"
                opened = open_in_browser(watch_url, preferred_browser=browser)
                return {"ok": True, "platform": "youtube", "browser": opened, "query": q, "playing_url": watch_url}
    except Exception:
        pass

    opened = open_in_browser(search_url, preferred_browser=browser)
    return {"ok": True, "platform": "youtube", "browser": opened, "query": q, "url": search_url}


async def play_music(query: str = "", platform_name: str = "spotify", browser: str = "") -> dict[str, Any]:
    """Spotify (uygulama veya Chrome Web) ya da YouTube'da şarkı/müzik açıp oynatır."""
    plat = (platform_name or "spotify").strip().lower()
    if plat == "youtube":
        return await _play_youtube_async(query, browser)
    if plat in {"spotify_web", "web"}:
        return await asyncio.to_thread(_play_spotify_web_sync, query, browser or "chrome")
    return await asyncio.to_thread(_play_spotify_sync, query, browser)
