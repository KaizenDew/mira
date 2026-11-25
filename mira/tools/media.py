from __future__ import annotations

import asyncio
import ctypes
import os
import platform
import re
import time
import urllib.parse
import webbrowser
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

# Güvenli kısayol tuşları -> SendKeys veya VK eşlemesi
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


def media_control(action: str) -> dict[str, Any]:
    """Windows genel medya tuşlarını gönderir (Spotify, YouTube, VLC, tarayıcı hepsinde çalışır)."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Medya kontrolü şu an yalnızca Windows'ta destekleniyor."}
    act = action.strip().lower()
    vk = MEDIA_VK.get(act)
    if not vk:
        return {"ok": False, "error": f"Bilinmeyen medya komutu: {action}. Kullanılabilir: play_pause, next, previous, stop"}
    _tap_vk(vk)
    return {"ok": True, "action": act}


def focus_window(title_query: str) -> dict[str, Any]:
    """Başlığında verilen kelime geçen pencereyi öne getirir."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Pencere odaklama yalnızca Windows'ta destekleniyor."}
    q = title_query.strip().lower()
    if not q:
        return {"ok": False, "error": "Pencere adı boş."}

    user32 = ctypes.windll.user32
    matched: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def enum_cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value
                if q in title.lower():
                    matched.append((hwnd, title))
        return True

    user32.EnumWindows(enum_cb, 0)
    if not matched:
        return {"ok": False, "error": f"'{title_query}' başlıklı açık pencere bulunamadı."}

    hwnd, title = matched[0]
    SW_RESTORE = 9
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    return {"ok": True, "focused": title}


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


def _play_spotify_sync(query: str) -> dict[str, Any]:
    if platform.system() != "Windows":
        return {"ok": False, "error": "Spotify kontrolü yalnızca Windows'ta destekleniyor."}

    already_open = _is_process_running("spotify")

    if not query.strip():
        os.startfile("spotify:")  # type: ignore[attr-defined]
        time.sleep(2.5 if not already_open else 0.8)
        _tap_vk(VK_MEDIA_PLAY_PAUSE)
        return {"ok": True, "platform": "spotify", "action": "resumed_playback"}

    encoded = urllib.parse.quote(query.strip())
    os.startfile(f"spotify:search:{encoded}")  # type: ignore[attr-defined]
    # Spotify'ın arama sonuçlarını yüklemesini bekle
    time.sleep(3.5 if not already_open else 2.2)

    focus_window("spotify")
    time.sleep(0.35)

    # Spotify masaüstü uygulamasında "En İyi Sonuç" kartını oynatmak için Enter/Tab akışı
    # Not: Spotify UI düzenine göre ilk Enter arama kutusundaysa sonuçlara iner,
    # bu yüzden önce kısa bekleme + Tab/Enter denemesi ve ardından medya oynat tuşu güvenli olur.
    for _ in range(3):
        _tap_vk(SIMPLE_VK["tab"])
        time.sleep(0.12)
    _tap_vk(SIMPLE_VK["enter"])
    time.sleep(0.6)
    _tap_vk(SIMPLE_VK["enter"])

    return {
        "ok": True,
        "platform": "spotify",
        "query": query.strip(),
        "note": "Spotify'da arama açıldı ve ilk sonucu oynatma komutu gönderildi.",
    }


async def _play_youtube_async(query: str) -> dict[str, Any]:
    q = query.strip()
    if not q:
        webbrowser.open("https://www.youtube.com")
        return {"ok": True, "platform": "youtube", "url": "https://www.youtube.com"}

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
                webbrowser.open(watch_url)
                return {"ok": True, "platform": "youtube", "query": q, "playing_url": watch_url}
    except Exception:
        pass

    webbrowser.open(search_url)
    return {"ok": True, "platform": "youtube", "query": q, "url": search_url}


async def play_music(query: str = "", platform_name: str = "spotify") -> dict[str, Any]:
    """Spotify veya YouTube'da şarkı/müzik arayıp doğrudan oynatır."""
    plat = (platform_name or "spotify").strip().lower()
    if plat == "youtube":
        return await _play_youtube_async(query)
    return await asyncio.to_thread(_play_spotify_sync, query)
