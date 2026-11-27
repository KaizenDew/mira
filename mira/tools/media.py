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

from mira.tools import _winproc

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


_MODIFIERS = {"ctrl", "alt", "shift", "win"}
# Onaysız gönderilebilen kısayollar: gezinme ve oynatıcı tuşları. Geri kalan her kombinasyon
# (ör. win+l kilitler, win+r çalıştır penceresi açar, ctrl+w sekme kapatır, enter bir
# iletişim kutusunu onaylar) onay ister; kapatma/kilitleme araçlarının onayı böyle aşılamaz.
_SAFE_COMBOS = {
    frozenset({"alt", "tab"}),
    frozenset({"alt", "shift", "tab"}),
    frozenset({"win", "d"}),
    frozenset({"ctrl", "t"}),
    frozenset({"ctrl", "tab"}),
    frozenset({"ctrl", "shift", "tab"}),
    frozenset({"shift", "n"}),  # YouTube: sonraki video
    frozenset({"shift", "p"}),  # YouTube: önceki video
    frozenset({"shift", "left"}),
    frozenset({"shift", "right"}),
}
_RISKY_SINGLE_KEYS = {"enter"}


def hotkey_is_risky(keys: str) -> bool:
    """Kısayol bir şeyi kapatabilir, kilitleyebilir, onaylayabilir ya da komut penceresi açabilir mi?"""
    parts = [p.strip().lower() for p in str(keys or "").split("+") if p.strip()]
    if not parts:
        return False  # boş istek zaten hata döner
    combo = frozenset(parts)
    if len(parts) == 1:
        return parts[0] in _RISKY_SINGLE_KEYS or parts[0] in _MODIFIERS
    return combo not in _SAFE_COMBOS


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
    return _winproc.is_running(name)


async def resolve_youtube_url(query: str) -> str:
    """İlk videonun izleme adresi; bulunamazsa arama sayfası. Hiçbir şey açmaz."""
    q = query.strip()
    if not q:
        return "https://www.youtube.com"
    search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}"
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
            resp = await client.get(search_url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"})
            match = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', resp.text)
            if match:
                return f"https://www.youtube.com/watch?v={match.group(1)}"
    except Exception:
        pass
    return search_url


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


async def play_music(
    query: str = "",
    platform_name: str = "spotify",
    browser: str = "",
    settings: Any = None,
) -> dict[str, Any]:
    """Spotify (yeni iki katmanlı spotify.py motoru) ya da YouTube'da şarkı/müzik açıp oynatır."""
    plat = (platform_name or "spotify").strip().lower()
    if plat == "youtube":
        return await _play_youtube_async(query, browser)

    from mira.tools.spotify import spotify_play

    mode = "web" if plat in {"spotify_web", "web"} else "desktop"
    return await spotify_play(
        query=query,
        item_type="track",
        mode=mode,
        browser=browser or ("chrome" if mode == "web" else ""),
        settings=settings,
    )
