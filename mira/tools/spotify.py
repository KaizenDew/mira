from __future__ import annotations

import asyncio
import contextvars
import base64
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import platform
import random
import re
import secrets
import subprocess
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx
import psutil

from mira.config import Settings

SPOTIFY_AUTH_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_API_BASE = "https://api.spotify.com/v1"
SPOTIFY_SCOPES = (
    "user-read-playback-state "
    "user-modify-playback-state "
    "user-read-currently-playing "
    "playlist-read-private "
    "playlist-read-collaborative "
    "user-library-read "
    "user-library-modify "
    "playlist-modify-private "
    "playlist-modify-public"
)

# OAuth PKCE state -> code_verifier (sunucu bellek içi)
_PKCE_PENDING: dict[str, tuple[str, float]] = {}

# Win32 SendInput fare sabitleri
INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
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
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


# Telefondan gelen istekte brain bunu ayarlar: async fn(uri) telefonda bir adres/Spotify URI'si açar.
# Ayarlıyken bilgisayarda Spotify açılmaz; çalma telefondaki Spotify'a gider.
PHONE_TARGET: contextvars.ContextVar[Any] = contextvars.ContextVar("mira_spotify_phone_target", default=None)

def _click_screen_point(x: int, y: int) -> None:
    """64-bit Win32 SendInput ile belirtilen ekran koordinatına gerçek sol tıklama gönderir."""
    if platform.system() != "Windows":
        return
    user32 = ctypes.windll.user32
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.SetCursorPos.restype = wintypes.BOOL
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    # Kullanıcının imlecini kaybetmemek için tıklamadan önceki yeri hatırla, sonra geri koy
    before = wintypes.POINT()
    had_pos = bool(user32.GetCursorPos(ctypes.byref(before)))

    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.04)

    down = _INPUT(type=INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTDOWN)))
    up = _INPUT(type=INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTUP)))
    arr = (_INPUT * 2)(down, up)
    user32.SendInput(2, arr, ctypes.sizeof(_INPUT))

    if had_pos:
        time.sleep(0.05)
        user32.SetCursorPos(int(before.x), int(before.y))


def _is_spotify_running() -> bool:
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower().startswith("spotify"):
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def _find_spotify_desktop_exe() -> str | None:
    """Windows'ta Spotify masaüstü uygulamasının çalıştırılabilir dosyasını bulur."""
    if platform.system() != "Windows":
        return None
    import shutil

    found = shutil.which("spotify") or shutil.which("Spotify.exe")
    if found:
        return found
    candidates = [
        Path(os.environ.get("APPDATA", "")) / "Spotify" / "Spotify.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "Spotify.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Spotify" / "Spotify.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Spotify" / "Spotify.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Spotify" / "Spotify.exe",
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def _launch_spotify_background() -> bool:
    """Spotify masaüstünü pencereyi öne getirmeden, simge durumunda başlatır (API'nin çalacağı cihaz için)."""
    if _is_spotify_running():
        return True
    exe = _find_spotify_desktop_exe()
    if exe:
        try:
            si = subprocess.STARTUPINFO()  # type: ignore[attr-defined]
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW  # type: ignore[attr-defined]
            si.wShowWindow = 7  # SW_SHOWMINNOACTIVE
            subprocess.Popen([exe, "--minimized"], startupinfo=si)
            return True
        except OSError:
            pass
    try:
        os.startfile("spotify:")  # type: ignore[attr-defined]
        return True
    except OSError:
        return False


def _minimize_spotify_windows() -> None:
    """Az önce başlatılan Spotify penceresi yine de açıldıysa odağı çalmadan simge durumuna küçültür."""
    if platform.system() != "Windows":
        return
    import ctypes

    from mira.tools.windows import _enumerate_windows

    for w in _enumerate_windows():
        if (w.get("process") or "").lower().startswith("spotify") and w.get("state") != "minimized":
            try:
                ctypes.windll.user32.ShowWindowAsync(int(w["hwnd"]), 7)  # SW_SHOWMINNOACTIVE
            except Exception:
                pass


def _ensure_spotify_desktop_open(wait_timeout: float = 12.0) -> tuple[bool, bool]:
    """
    Spotify masaüstü uygulaması kapalıysa önce uygulamayı başlatır ve
    ana penceresi görünür olana kadar bekler.
    Dönüş: (acik_mi, yeni_mi_baslatildi)
    """
    if platform.system() != "Windows":
        return False, False

    from mira.tools.windows import _enumerate_windows, manage_window

    def _has_spotify_window() -> bool:
        for w in _enumerate_windows():
            proc = (w.get("process") or "").lower()
            title = (w.get("title") or "").lower()
            if proc.startswith("spotify") or "spotify" in title:
                if "chrome" not in proc and "msedge" not in proc and "firefox" not in proc:
                    return True
        return False

    already_running = _is_spotify_running()
    if already_running and _has_spotify_window():
        manage_window("spotify", "restore")
        manage_window("spotify", "focus")
        return True, False

    # Masaüstü uygulamasını başlat (EXE -> spotify: protokolü -> Store AppsFolder)
    launched = False
    exe = _find_spotify_desktop_exe()
    if exe:
        try:
            subprocess.Popen([exe])
            launched = True
        except OSError:
            pass
    if not launched:
        try:
            os.startfile("spotify:")  # type: ignore[attr-defined]
            launched = True
        except OSError:
            pass
    if not launched:
        try:
            subprocess.Popen(["explorer.exe", r"shell:AppsFolder\SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"])
            launched = True
        except OSError:
            return False, False

    # Pencere gerçekten açılıp görünür olana kadar bekle
    deadline = time.time() + wait_timeout
    while time.time() < deadline:
        if _has_spotify_window():
            # Soğuk açılışta CEF/UI bileşenlerinin oturması için kısa ek bekleme
            time.sleep(1.8)
            manage_window("spotify", "focus")
            return True, True
        time.sleep(0.4)

    # Süreç başladıysa ama pencere gizliyse yine de devam et
    return _is_spotify_running(), True


def _normalize_text(text: str) -> str:
    s = (text or "").lower()
    tr_map = str.maketrans("çğıöşü", "cgiosu")
    s = s.translate(tr_map)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _matches_expected(
    actual_title: str, actual_artist: str, expected_title: str, expected_query: str, expected_artist: str = ""
) -> bool:
    """GSMTC'den okunan aktif şarkının aranan şarkıyla eşleşip eşleşmediğini kontrol eder.

    Sanatçı biliniyorsa o da tutmalı: "Mevsim Sonbahar - Emir", Metro'nun orijinali yerine kabul edilmez.
    """
    actual = _normalize_text(f"{actual_title} {actual_artist}")
    if not actual:
        return False
    want_artist = [t for t in _normalize_text(expected_artist).split() if len(t) >= 2]
    if want_artist:
        have_artist = _normalize_text(actual_artist)
        if not any(t in have_artist for t in want_artist):
            return False
    for ref in (expected_title, expected_query):
        norm_ref = _normalize_text(ref)
        if not norm_ref:
            continue
        tokens = [t for t in norm_ref.split() if len(t) >= 2]
        if not tokens:
            continue
        hits = sum(1 for t in tokens if t in actual)
        if hits >= max(1, (len(tokens) + 1) // 2):
            return True
    return False


# =====================================================================
# 1. RESMİ SPOTIFY WEB API (OAUTH 2.0 PKCE) — OPSİYONEL, BAĞLIYSA %100
# =====================================================================


def _token_path(settings: Settings) -> Path:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings.data_dir / "spotify_token.json"


def _load_token(settings: Settings) -> dict[str, Any] | None:
    p = _token_path(settings)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_token(settings: Settings, data: dict[str, Any]) -> None:
    p = _token_path(settings)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def disconnect_spotify_api(settings: Settings) -> dict[str, Any]:
    p = _token_path(settings)
    if p.exists():
        p.unlink()
    return {"ok": True, "connected": False}


def spotify_client_id(settings: Settings) -> str:
    """Client ID: HUD'dan çalışırken kaydedilen değer önce gelir (yeniden başlatma gerekmez).

    os.environ açılışta .env'den doldurulur ve HUD her kayıtta günceller; bu yüzden her zaman en
    güncel değerdir. Ayar nesnesi (frozen) yalnızca ortam değişkeni yoksa kullanılır.
    """
    return (os.environ.get("SPOTIFY_CLIENT_ID", "") or settings.spotify_client_id).strip()


def build_pkce_auth_url(settings: Settings) -> dict[str, Any]:
    """Spotify OAuth 2.0 PKCE yetkilendirme URL'si üretir."""
    client_id = spotify_client_id(settings)
    if not client_id:
        return {
            "ok": False,
            "error": "SPOTIFY_CLIENT_ID .env dosyasında tanımlı değil. developer.spotify.com'dan ücretsiz oluşturup .env'ye ekleyebilirsin.",
        }

    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
    state = secrets.token_urlsafe(24)
    _PKCE_PENDING[state] = (verifier, time.time())

    # 15 dakikadan eski bekleyen state'leri temizle
    cutoff = time.time() - 900
    for k in [k for k, (_, ts) in _PKCE_PENDING.items() if ts < cutoff]:
        _PKCE_PENDING.pop(k, None)

    params = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": settings.spotify_redirect_uri,
        "scope": SPOTIFY_SCOPES,
        "state": state,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
    }
    return {"ok": True, "auth_url": f"{SPOTIFY_AUTH_URL}?{urllib.parse.urlencode(params)}", "state": state}


async def exchange_pkce_code(settings: Settings, code: str, state: str) -> dict[str, Any]:
    entry = _PKCE_PENDING.pop(state, None)
    if not entry:
        return {"ok": False, "error": "OAuth state geçersiz veya süresi dolmuş. Lütfen tekrar giriş yap."}
    verifier, _ = entry

    payload = {
        "client_id": spotify_client_id(settings),
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": settings.spotify_redirect_uri,
        "code_verifier": verifier,
    }
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post(SPOTIFY_TOKEN_URL, data=payload)
        if resp.status_code != 200:
            return {"ok": False, "error": f"Spotify token alınamadı ({resp.status_code}): {resp.text[:200]}"}
        tok = resp.json()

    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600))
    _save_token(settings, tok)
    return {"ok": True, "connected": True}


_HTTP_CLIENTS: dict[int, httpx.AsyncClient] = {}


def _api_http() -> httpx.AsyncClient:
    """Olay döngüsü başına açık tutulan HTTP istemcisi: her istekte yeni TLS el sıkışması ~1 sn sürüyordu."""
    loop = asyncio.get_running_loop()
    client = _HTTP_CLIENTS.get(id(loop))
    if client is None or client.is_closed:
        for key in [k for k, c in _HTTP_CLIENTS.items() if c.is_closed]:
            _HTTP_CLIENTS.pop(key, None)
        client = httpx.AsyncClient(timeout=12.0)
        _HTTP_CLIENTS[id(loop)] = client
    return client


class SpotifyAPIClient:
    """Resmi Spotify Web API istemcisi (otomatik token yenilemeli)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_connected(self) -> bool:
        tok = _load_token(self.settings)
        return bool(tok and (tok.get("access_token") or tok.get("refresh_token")) and spotify_client_id(self.settings))

    async def _get_access_token(self) -> str | None:
        tok = _load_token(self.settings)
        if not tok:
            return None
        if tok.get("access_token") and float(tok.get("expires_at", 0)) > time.time() + 60:
            return str(tok["access_token"])

        refresh = tok.get("refresh_token")
        client_id = spotify_client_id(self.settings)
        if not refresh or not client_id:
            return None

        payload = {
            "client_id": client_id,
            "grant_type": "refresh_token",
            "refresh_token": refresh,
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(SPOTIFY_TOKEN_URL, data=payload)
            if resp.status_code != 200:
                return None
            new_tok = resp.json()
        tok["access_token"] = new_tok["access_token"]
        if new_tok.get("refresh_token"):
            tok["refresh_token"] = new_tok["refresh_token"]
        tok["expires_at"] = time.time() + int(new_tok.get("expires_in", 3600))
        _save_token(self.settings, tok)
        return str(tok["access_token"])

    async def _request(self, method: str, path: str, *, params: dict[str, Any] | None = None, json_body: Any = None) -> tuple[int, Any]:
        token = await self._get_access_token()
        if not token:
            return 401, {"error": "Spotify API bağlı değil."}
        headers = {"Authorization": f"Bearer {token}"}
        resp = await _api_http().request(
            method,
            f"{SPOTIFY_API_BASE}{path}",
            headers=headers,
            params=params,
            json=json_body,
        )
        if resp.status_code == 204 or not resp.content:
            return resp.status_code, {}
        try:
            return resp.status_code, resp.json()
        except Exception:
            return resp.status_code, {"raw": resp.text[:300]}

    async def search_items(self, query: str, item_type: str = "track", limit: int = 5) -> list[dict[str, Any]]:
        t = item_type if item_type in {"track", "album", "artist", "playlist"} else "track"
        code, data = await self._request("GET", "/search", params={"q": query, "type": t, "limit": limit, "market": "TR"})
        if code != 200 or not isinstance(data, dict):
            return []
        return [i for i in ((data.get(f"{t}s") or {}).get("items") or []) if i]

    async def search(
        self, query: str, item_type: str = "track", limit: int = 5, expected_artist: str = ""
    ) -> dict[str, Any] | None:
        items = await self.search_items(query, item_type, limit)
        return self.pick(items, item_type, expected_artist=expected_artist)

    @staticmethod
    def pick(
        items: list[dict[str, Any]], item_type: str = "track", expected_artist: str = "", expected_title: str = ""
    ) -> dict[str, Any] | None:
        """Sonuçlardan beklenen sanatçı (ve varsa şarkı adı) tutanı, yoksa ilkini entity'ye çevirir."""
        if not items:
            return None
        t = item_type if item_type in {"track", "album", "artist", "playlist"} else "track"
        top = items[0]
        want = _normalize_text(expected_artist)
        want_title = _normalize_text(expected_title)
        if want:
            for it in items:
                names = " ".join(_normalize_text(a.get("name", "")) for a in (it.get("artists") or []))
                if want in names and (not want_title or want_title in _normalize_text(it.get("name", ""))):
                    top = it
                    break
            else:
                if want_title:
                    return None
        artists = ", ".join(a.get("name", "") for a in (top.get("artists") or []) if a.get("name"))
        return {
            "type": t,
            "id": top.get("id", ""),
            "uri": top.get("uri", ""),
            "url": (top.get("external_urls") or {}).get("spotify", ""),
            "title": top.get("name", ""),
            "artist": artists or (top.get("owner") or {}).get("display_name", ""),
            "source": "spotify_api",
        }

    async def get_devices(self) -> list[dict[str, Any]]:
        code, data = await self._request("GET", "/me/player/devices")
        if code != 200 or not isinstance(data, dict):
            return []
        return list(data.get("devices") or [])

    async def _ensure_device(self) -> str | None:
        phone = PHONE_TARGET.get()
        if phone is not None:
            return await self._phone_device(phone)
        devices = await self.get_devices()
        for d in devices:
            if d.get("is_active") and d.get("id"):
                return str(d["id"])
        if devices and devices[0].get("id"):
            return str(devices[0]["id"])
        # Hiç cihaz yoksa Windows'ta Spotify'ı arka planda (simge durumunda) başlatıp cihaz olarak bekle
        if platform.system() == "Windows" and await asyncio.to_thread(_launch_spotify_background):
            deadline = time.time() + 15.0
            while time.time() < deadline:
                await asyncio.sleep(1.0)
                devices = await self.get_devices()
                for d in devices:
                    if d.get("id"):
                        await asyncio.to_thread(_minimize_spotify_windows)
                        return str(d["id"])
        return None

    async def _phone_device(self, open_on_phone: Any) -> str | None:
        """Telefondan istendi: telefondaki Spotify'ı seç; kapalıysa telefonda açıp cihaz olarak bekle."""

        def pick(devices: list[dict[str, Any]]) -> str | None:
            phones = [d for d in devices if d.get("id") and str(d.get("type", "")).lower() == "smartphone"]
            phones.sort(key=lambda d: not d.get("is_active"))
            return str(phones[0]["id"]) if phones else None

        found = pick(await self.get_devices())
        if found:
            return found
        await open_on_phone("spotify:")
        deadline = time.time() + 12.0
        while time.time() < deadline:
            await asyncio.sleep(1.0)
            found = pick(await self.get_devices())
            if found:
                return found
        return None

    async def play_entity(self, uri: str, item_type: str = "track") -> dict[str, Any]:
        device_id = await self._ensure_device()
        params = {"device_id": device_id} if device_id else None
        body = {"uris": [uri]} if item_type == "track" else {"context_uri": uri}
        code, data = await self._request("PUT", "/me/player/play", params=params, json_body=body)
        if code in (200, 202, 204):
            return {"ok": True, "device_id": device_id}
        msg = (data.get("error") or {}).get("message") if isinstance(data, dict) else str(data)
        return {"ok": False, "status": code, "error": msg or f"HTTP {code}"}

    async def queue_uri(self, uri: str) -> dict[str, Any]:
        device_id = await self._ensure_device()
        params: dict[str, Any] = {"uri": uri}
        if device_id:
            params["device_id"] = device_id
        code, data = await self._request("POST", "/me/player/queue", params=params)
        if code in (200, 202, 204):
            return {"ok": True, "queued_uri": uri}
        msg = (data.get("error") or {}).get("message") if isinstance(data, dict) else str(data)
        return {"ok": False, "error": msg or f"HTTP {code}"}

    async def now_playing(self) -> dict[str, Any]:
        # additional_types: liste içindeki podcast bölümleri de görünsün (yoksa Spotify item'ı boş döner)
        code, data = await self._request("GET", "/me/player", params={"additional_types": "track,episode"})
        if code == 204 or not isinstance(data, dict) or not data.get("item"):
            return {"ok": True, "playing": False, "source": "spotify_api", "note": "Şu an Spotify'da aktif çalan parça yok."}
        item = data["item"]
        artists = ", ".join(a.get("name", "") for a in (item.get("artists") or []) if a.get("name"))
        if item.get("type") == "episode":  # podcast bölümü: sanatçı yerine program adı
            artists = (item.get("show") or {}).get("name", "") or artists
        prog_s = int((data.get("progress_ms") or 0) // 1000)
        dur_s = int((item.get("duration_ms") or 0) // 1000)
        return {
            "ok": True,
            "source": "spotify_api",
            "playing": bool(data.get("is_playing")),
            "title": item.get("name", ""),
            "artist": artists,
            "album": (item.get("album") or {}).get("name", ""),
            "progress": f"{prog_s // 60}:{prog_s % 60:02d}",
            "duration": f"{dur_s // 60}:{dur_s % 60:02d}",
            "device": (data.get("device") or {}).get("name", ""),
            "volume": (data.get("device") or {}).get("volume_percent"),
            "uri": item.get("uri", ""),
            "kind": item.get("type", "track"),
            "context_uri": (data.get("context") or {}).get("uri", ""),
        }

    # ---- Kullanıcının kendi kitaplığı: çalma listeleri, beğenilenler ----

    @staticmethod
    def _err(code: int, data: Any) -> dict[str, Any]:
        if code in (401, 403):
            return {
                "ok": False,
                "status": code,
                "error": "Spotify bu işlemi reddetti (403). Liste sana ait değilse ya da bağlantı izinleri eskiyse olur; liste senin değilse onu değiştiremem, izinler eskiyse Spotify bağlantısını yeniden kur (/api/spotify/login).",
            }
        err = data.get("error") if isinstance(data, dict) else None
        msg = err.get("message") if isinstance(err, dict) else str(data)[:200]
        return {"ok": False, "status": code, "error": msg or f"HTTP {code}"}

    async def my_playlists(self) -> list[dict[str, Any]]:
        """Kullanıcının kendi ve takip ettiği tüm çalma listeleri (sayfalı)."""
        out: list[dict[str, Any]] = []
        offset = 0
        while offset < 500:
            code, data = await self._request("GET", "/me/playlists", params={"limit": 50, "offset": offset})
            if code != 200 or not isinstance(data, dict):
                break
            items = [i for i in (data.get("items") or []) if i]
            out.extend(items)
            if not data.get("next") or not items:
                break
            offset += 50
        return out

    @staticmethod
    def match_playlist(playlists: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
        """Kullanıcının listeleri arasında ada göre eşleşeni bulur: tam > başlıyor > içeriyor. Bulamazsa None."""
        want = _normalize_text(name)
        want = re.sub(r"\b(listem|listemi|listesi|playlist|calma)\b", " ", want)
        want = re.sub(r"\s+", " ", want).strip()
        if not want:
            return None
        # "lofi" ile "Lo-fi" gibi boşluk/tire farklarını da eşleştirmek için boşluksuz hâl de denenir
        for squash in (False, True):
            w = want.replace(" ", "") if squash else want
            norm = [
                (pl, _normalize_text(pl.get("name", "")).replace(" ", "") if squash else _normalize_text(pl.get("name", "")))
                for pl in playlists
            ]
            for pred in (
                lambda n: n == w,
                lambda n: n.startswith(w),
                lambda n: w in n,
            ):
                for pl, n in norm:
                    if pred(n):
                        return pl
        return None

    async def play_context_or_uris(
        self, *, context_uri: str = "", uris: list[str] | None = None, shuffle: bool | None = None
    ) -> dict[str, Any]:
        device_id = await self._ensure_device()
        params = {"device_id": device_id} if device_id else {}
        if shuffle is not None:
            await self._request("PUT", "/me/player/shuffle", params={**params, "state": "true" if shuffle else "false"})
        body: dict[str, Any] = {"context_uri": context_uri} if context_uri else {"uris": uris or []}
        code, data = await self._request("PUT", "/me/player/play", params=params or None, json_body=body)
        if code in (200, 202, 204):
            return {"ok": True, "device_id": device_id}
        return self._err(code, data)

    async def play_context_at(self, context_uri: str, position: int) -> dict[str, Any]:
        """Bir liste/albümün belirli sırasındaki (0 tabanlı) parçadan başlatır; sıra karışmasın diye shuffle'ı kapatır."""
        device_id = await self._ensure_device()
        params = {"device_id": device_id} if device_id else {}
        await self._request("PUT", "/me/player/shuffle", params={**params, "state": "false"})
        body = {"context_uri": context_uri, "offset": {"position": position}}
        code, data = await self._request("PUT", "/me/player/play", params=params or None, json_body=body)
        if code in (200, 202, 204):
            return {"ok": True}
        return self._err(code, data)

    async def context_track(self, context_uri: str, position: int) -> dict[str, Any] | None:
        """Listedeki (0 tabanlı) sıradaki parçanın adı; çalma sonrası doğrulama/bildirim için."""
        kind, _, cid = context_uri.partition(":")[2].partition(":")
        path = {"playlist": f"/playlists/{cid}/tracks", "album": f"/albums/{cid}/tracks"}.get(kind)
        if not path:
            return None
        code, data = await self._request("GET", path, params={"limit": 1, "offset": position})
        if code in (404, 410) and kind == "playlist":
            code, data = await self._request("GET", f"/playlists/{cid}/items", params={"limit": 1, "offset": position})
        if code != 200 or not isinstance(data, dict) or not data.get("items"):
            return None
        it = data["items"][0] or {}
        tr = it.get("track") or it.get("item") or it
        return {"title": tr.get("name", ""), "artist": ", ".join(a.get("name", "") for a in (tr.get("artists") or []))}

    async def liked_tracks(self, limit: int = 500) -> list[dict[str, Any]]:
        """Beğenilen şarkılar (en yeniden eskiye), sayfalayarak en fazla `limit` tane."""
        out: list[dict[str, Any]] = []
        offset = 0
        while len(out) < limit:
            code, data = await self._request("GET", "/me/tracks", params={"limit": 50, "offset": offset})
            if code != 200 or not isinstance(data, dict):
                break
            items = [i["track"] for i in (data.get("items") or []) if i and i.get("track")]
            out.extend(items)
            if not data.get("next") or not (data.get("items") or []):
                break
            offset += 50
        return out[:limit]

    async def save_tracks(self, uris: list[str], remove: bool = False) -> dict[str, Any]:
        """Beğenilenlere ekle/çıkar. Spotify kitaplık uç noktalarını taşıdı: önce yeni /me/library, olmazsa eski /me/tracks."""
        method = "DELETE" if remove else "PUT"
        code, data = await self._request(method, "/me/library", params={"uris": ",".join(uris)})
        if code not in (200, 201, 204):
            ids = ",".join(u.split(":")[-1] for u in uris)
            code2, data2 = await self._request(method, "/me/tracks", params={"ids": ids})
            if code2 in (200, 201, 204):
                return {"ok": True}
            # iki uç nokta da reddettiyse asıl (yeni) hatayı göster
            return self._err(code, data)
        return {"ok": True}

    async def add_to_playlist(self, playlist_id: str, uris: list[str]) -> dict[str, Any]:
        """Önce yeni /playlists/{id}/items, olmazsa eski /tracks."""
        code, data = await self._request("POST", f"/playlists/{playlist_id}/items", json_body={"uris": uris})
        if code not in (200, 201, 204):
            code2, data2 = await self._request("POST", f"/playlists/{playlist_id}/tracks", json_body={"uris": uris})
            if code2 in (200, 201, 204):
                return {"ok": True}
            return self._err(code, data)
        return {"ok": True}

    async def remove_from_playlist(self, playlist_id: str, uris: list[str]) -> dict[str, Any]:
        """Önce yeni /playlists/{id}/items, olmazsa eski /tracks. Yalnızca kullanıcının kendi (veya ortak) listesinde olur."""
        code, data = await self._request("DELETE", f"/playlists/{playlist_id}/items", json_body={"items": [{"uri": u} for u in uris]})
        if code not in (200, 201, 204):
            code2, _ = await self._request("DELETE", f"/playlists/{playlist_id}/tracks", json_body={"tracks": [{"uri": u} for u in uris]})
            if code2 in (200, 201, 204):
                return {"ok": True}
            return self._err(code, data)
        return {"ok": True}

    async def create_playlist(self, name: str, description: str = "", public: bool = False) -> dict[str, Any]:
        body = {"name": name, "public": public, "description": description}
        code, data = await self._request("POST", "/me/playlists", json_body=body)
        if code not in (200, 201):
            code2, me = await self._request("GET", "/me")
            if code2 == 200 and isinstance(me, dict) and me.get("id"):
                code, data = await self._request("POST", f"/users/{me['id']}/playlists", json_body=body)
        if code in (200, 201) and isinstance(data, dict) and data.get("id"):
            return {"ok": True, "id": data["id"], "uri": data.get("uri", ""), "name": data.get("name", name)}
        return self._err(code, data)

    async def control(self, action: str, value: Any = None) -> dict[str, Any]:
        act = action.strip().lower()
        device_id = await self._ensure_device()
        params = {"device_id": device_id} if device_id else {}
        if act in {"pause", "duraklat", "durdur"}:
            code, _ = await self._request("PUT", "/me/player/pause", params=params)
        elif act in {"resume", "play", "devam", "çal"}:
            code, _ = await self._request("PUT", "/me/player/play", params=params)
        elif act in {"next", "sonraki", "atla"}:
            code, _ = await self._request("POST", "/me/player/next", params=params)
        elif act in {"previous", "prev", "önceki"}:
            code, _ = await self._request("POST", "/me/player/previous", params=params)
        elif act == "shuffle":
            state = "true" if str(value).lower() not in {"false", "0", "off", "kapalı"} else "false"
            code, _ = await self._request("PUT", "/me/player/shuffle", params={**params, "state": state})
        elif act == "repeat":
            state = str(value or "context").lower()
            if state not in {"track", "context", "off"}:
                state = "context"
            code, _ = await self._request("PUT", "/me/player/repeat", params={**params, "state": state})
        elif act == "volume":
            vol = max(0, min(100, int(value if value is not None else 50)))
            code, _ = await self._request("PUT", "/me/player/volume", params={**params, "volume_percent": vol})
        else:
            return {"ok": False, "error": f"Bilinmeyen Spotify komutu: {action}"}
        return {"ok": code in (200, 202, 204), "action": act, "source": "spotify_api", "status": code}


# =====================================================================
# 2. ÇOK KAYNAKLI KESİN TRACK / ENTITY ÇÖZÜMLEYİCİ (API GEREKTİRMEZ!)
# =====================================================================


async def _itunes_canonical(query: str) -> dict[str, str] | None:
    """iTunes araması ile şarkının orijinal adını ve sanatçısını bulur (anahtarsız, resmi JSON).

    Ör. "mevsim sonbahar" -> {"title": "Mevsim Sonbahar", "artist": "Metro"}. Spotify bağlantısına
    çeviren Songlink'in ücretsiz API'si 2026'da kapandığı için Spotify kimliği burada çözülmez.
    """
    try:
        async with httpx.AsyncClient(timeout=7.0, follow_redirects=True) as client:
            resp = await client.get(
                "https://itunes.apple.com/search",
                params={"term": query, "media": "music", "entity": "song", "limit": 1, "country": "TR"},
            )
            if resp.status_code != 200:
                return None
            results = (resp.json() or {}).get("results") or []
            if not results:
                return None
            item = results[0]
            title, artist = item.get("trackName", ""), item.get("artistName", "")
            if not title:
                return None
            return {"title": title, "artist": artist}
    except Exception:
        return None


def _resolve_via_ddg_sync(query: str, item_type: str = "track", expected_title: str = "") -> dict[str, Any] | None:
    """Yedek: DuckDuckGo API + HTML üzerinden open.spotify.com/<type>/<id> bulur.

    expected_title verilirse yalnız başlığında bu ad geçen sonuç kabul edilir ve başlıksız HTML yedeği
    atlanır: DDG "Mevsim Sonbahar Metro" için Metro'nun başka bir şarkısının bağlantısını döndürebiliyor.
    """
    want = _normalize_text(expected_title)
    t = item_type if item_type in {"track", "album", "artist", "playlist"} else "track"
    pat = re.compile(rf"https?://open\.spotify\.com/(?:intl-[a-z]{{2}}/)?({t})/([A-Za-z0-9]{{22}})")
    try:
        from duckduckgo_search import DDGS

        with DDGS() as ddgs:
            for q in (f"{query} open.spotify.com/{t}", f"{query} spotify"):
                for item in ddgs.text(q, max_results=6):
                    if want and want not in _normalize_text(item.get("title") or ""):
                        continue
                    for field in (item.get("href", ""), item.get("body", "")):
                        m = pat.search(field)
                        if m:
                            kind, sid = m.group(1), m.group(2)
                            return {
                                "type": kind,
                                "id": sid,
                                "uri": f"spotify:{kind}:{sid}",
                                "url": f"https://open.spotify.com/{kind}/{sid}",
                                "title": (item.get("title") or "").split("|")[0].strip(),
                                "artist": "",
                                "source": "ddg",
                            }
    except Exception:
        pass

    if want:
        return None
    try:
        search_u = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(f'{query} open.spotify.com {t}')}"
        resp = httpx.get(
            search_u,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"},
            timeout=6.0,
            follow_redirects=True,
        )
        m = pat.search(urllib.parse.unquote(resp.text))
        if m:
            kind, sid = m.group(1), m.group(2)
            return {
                "type": kind,
                "id": sid,
                "uri": f"spotify:{kind}:{sid}",
                "url": f"https://open.spotify.com/{kind}/{sid}",
                "title": query,
                "artist": "",
                "source": "ddg_html",
            }
    except Exception:
        pass
    return None


async def resolve_spotify_entity(
    query: str,
    item_type: str = "track",
    settings: Settings | None = None,
) -> dict[str, Any] | None:
    """Şarkı/sanatçı/albüm/playlist adından kesin Spotify URI + URL çözer."""
    q = query.strip()
    if not q:
        return None

    # Doğrudan Spotify URL veya URI verilmişse hemen parse et
    direct_url = re.search(r"open\.spotify\.com/(?:intl-[a-z]{2}/)?(track|album|artist|playlist)/([A-Za-z0-9]{22})", q)
    if direct_url:
        kind, sid = direct_url.group(1), direct_url.group(2)
        return {
            "type": kind,
            "id": sid,
            "uri": f"spotify:{kind}:{sid}",
            "url": f"https://open.spotify.com/{kind}/{sid}",
            "title": q,
            "artist": "",
            "source": "direct",
        }
    direct_uri = re.search(r"spotify:(track|album|artist|playlist):([A-Za-z0-9]{22})", q)
    if direct_uri:
        kind, sid = direct_uri.group(1), direct_uri.group(2)
        return {
            "type": kind,
            "id": sid,
            "uri": f"spotify:{kind}:{sid}",
            "url": f"https://open.spotify.com/{kind}/{sid}",
            "title": q,
            "artist": "",
            "source": "direct",
        }

    # 1. Resmi Spotify Web API bağlıysa en güvenilir kaynak o
    if settings is not None:
        api = SpotifyAPIClient(settings)
        if api.is_connected():
            # iTunes (orijinal ad + sanatçı) ve Spotify araması aynı anda yapılır
            if item_type == "track":
                canon, items = await asyncio.gather(_itunes_canonical(q), api.search_items(q, item_type, 10))
            else:
                canon, items = None, await api.search_items(q, item_type, 5)
            if canon:
                hit = api.pick(items, item_type, expected_artist=canon["artist"], expected_title=canon["title"])
                if not hit:  # düz aramada orijinal yoksa ad + sanatçıyla kesin ara
                    hit = await api.search(
                        f"track:{canon['title']} artist:{canon['artist']}", item_type, expected_artist=canon["artist"]
                    )
                if hit:
                    return hit
            hit = api.pick(items, item_type)
            if hit:
                return hit

    # 2. Şarkıysa iTunes ile orijinal ad + sanatçıyı bul, sonra Spotify kimliğini o ikisiyle ara.
    #    Kimlik bulunamasa da Spotify'da "ad + sanatçı" araması açılır; böylece aynı adlı başka
    #    bir şarkı yerine orijinali en üstte çıkar.
    if item_type == "track":
        canon = await _itunes_canonical(q)
        if canon:
            full = f"{canon['title']} {canon['artist']}".strip()
            hit = await asyncio.to_thread(_resolve_via_ddg_sync, full, item_type, canon["title"])
            if hit:
                hit.update(title=canon["title"], artist=canon["artist"], source="itunes+ddg")
                return hit
            return {
                "type": "search",
                "id": "",
                "uri": f"spotify:search:{urllib.parse.quote(full)}",
                "url": f"https://open.spotify.com/search/{urllib.parse.quote(full)}",
                "title": canon["title"],
                "artist": canon["artist"],
                "source": "itunes+spotify_search",
            }

    # 3. DuckDuckGo yedeği
    return await asyncio.to_thread(_resolve_via_ddg_sync, q, item_type)


# =====================================================================
# 3. WINDOWS GSMTC (ANLIK ÇALAN ŞARKI OKUYUCU & DOĞRULAYICI)
# =====================================================================


def get_windows_media_session(prefer_spotify: bool = True) -> dict[str, Any]:
    """
    Windows 10/11 Global System Media Transport Controls (GSMTC) üzerinden
    Spotify (veya aktif medya oynatıcının) şu an çaldığı şarkıyı ve durumunu okur.
    """
    if platform.system() != "Windows":
        return {"ok": False, "error": "GSMTC yalnızca Windows'ta desteklenir."}

    ps_script = r"""
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(3000) | Out-Null
    return $netTask.Result
}
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
if (-not $mgr) { Write-Output '{}'; exit 0 }
$sessions = $mgr.GetSessions()
$chosen = $null
foreach ($s in $sessions) {
    $aid = ($s.SourceAppUserModelId -as [string])
    if ($aid -and $aid.ToLower().Contains("spotify")) { $chosen = $s; break }
}
if (-not $chosen) { $chosen = $mgr.GetCurrentSession() }
if (-not $chosen) { Write-Output '{}'; exit 0 }
$props = Await ($chosen.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
$pb = $chosen.GetPlaybackInfo()
$out = [ordered]@{
    ok = $true
    app_id = ($chosen.SourceAppUserModelId -as [string])
    title = ($props.Title -as [string])
    artist = ($props.Artist -as [string])
    album = ($props.AlbumTitle -as [string])
    status = ($pb.PlaybackStatus.ToString())
    playing = ($pb.PlaybackStatus.ToString() -eq "Playing")
}
$out | ConvertTo-Json -Compress
"""
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=6,
        )
        raw = (res.stdout or "").strip()
        if not raw or raw == "{}":
            return {"ok": False, "playing": False, "note": "Aktif Windows medya oturumu bulunamadı."}
        data = json.loads(raw)
        if not isinstance(data, dict) or not data.get("ok"):
            return {"ok": False, "playing": False}
        data["source"] = "windows_gsmtc"
        return data
    except Exception as exc:
        return {"ok": False, "playing": False, "error": str(exc)}


# =====================================================================
# 4. SPOTIFY YEŞİLİ PLAY BUTONU ALGILAYICI + UIA YEDEK (ALT BAR HARİÇ!)
# =====================================================================


def find_green_play_button_in_image(img: Any) -> tuple[int, int] | None:
    """
    Verilen PIL Image (Spotify penceresinin ana içerik kırpması) içinde
    Spotify'ın parlak yeşil yuvarlak Çal/Play butonunun (#1ED760 / #1DB954)
    görüntü içi (x, y) merkez koordinatını döner.
    Alt oynatıcı barı bu fonksiyona hiç gönderilmediği için eski şarkıyı tıklama riski SIFIRDIR.
    """
    rgb = img.convert("RGB")
    w, h = rgb.size
    if w < 40 or h < 40:
        return None

    # Hız için 2x küçült (1000x700 -> 500x350, ~10ms'de taranır)
    step = 2
    sw, sh = max(1, w // step), max(1, h // step)
    small = rgb.resize((sw, sh))
    px = small.load()

    # 4x4 hücreli ızgarada yeşil yoğunluğu haritası çıkar
    cell = 4
    gw, gh = sw // cell, sh // cell
    if gw < 3 or gh < 3:
        return None

    grid = [[False] * gw for _ in range(gh)]
    for gy in range(gh):
        y0 = gy * cell
        for gx in range(gw):
            x0 = gx * cell
            green_hits = 0
            for dy in range(cell):
                for dx in range(cell):
                    r, g, b = px[x0 + dx, y0 + dy]
                    if 15 <= r <= 85 and 160 <= g <= 250 and 55 <= b <= 145 and (g - r) >= 95 and (g - b) >= 60:
                        green_hits += 1
            if green_hits >= 6:  # 16 pikselden en az 6'sı Spotify yeşili
                grid[gy][gx] = True

    # Bağlı bileşenler (BFS) ile en uygun dairesel yeşil butonu bul
    visited = [[False] * gw for _ in range(gh)]
    best_score = -1.0
    best_center: tuple[int, int] | None = None

    for gy in range(gh):
        for gx in range(gw):
            if not grid[gy][gx] or visited[gy][gx]:
                continue
            stack = [(gx, gy)]
            visited[gy][gx] = True
            cells: list[tuple[int, int]] = []
            while stack:
                cx, cy = stack.pop()
                cells.append((cx, cy))
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < gw and 0 <= ny < gh and grid[ny][nx] and not visited[ny][nx]:
                        visited[ny][nx] = True
                        stack.append((nx, ny))

            xs = [c[0] for c in cells]
            ys = [c[1] for c in cells]
            bw = (max(xs) - min(xs) + 1) * cell * step
            bh = (max(ys) - min(ys) + 1) * cell * step
            # Gerçek Spotify Play butonu genellikle 36px..96px çapında yuvarlaktır
            if bw < 26 or bh < 26 or bw > 140 or bh > 140:
                continue
            ratio = bw / max(1, bh)
            if not (0.62 <= ratio <= 1.6):
                continue
            # Üst-orta alandaki büyük ana Play butonunu tercih et
            area_score = len(cells) * (1.0 - abs(1.0 - ratio) * 0.5)
            # Sayfanın daha yukarısındaki (track header) butona hafif öncelik ver
            top_bonus = max(0.5, 1.4 - (min(ys) / max(1, gh)))
            score = area_score * top_bonus
            if score > best_score:
                best_score = score
                mid_x = int(((min(xs) + max(xs) + 1) / 2.0) * cell * step)
                mid_y = int(((min(ys) + max(ys) + 1) / 2.0) * cell * step)
                best_center = (mid_x, mid_y)

    return best_center


def _get_window_rect_for_target(process_prefix: str, title_keyword: str = "") -> tuple[int, int, int, int] | None:
    """Hedef uygulama penceresinin (left, top, right, bottom) ekran koordinatlarını döner."""
    if platform.system() != "Windows":
        return None
    from mira.tools.windows import _enumerate_windows

    wins = _enumerate_windows()
    pref = process_prefix.lower()
    kw = title_keyword.lower()

    chosen_hwnd = None
    for w in wins:
        proc = (w.get("process") or "").lower()
        title = (w.get("title") or "").lower()
        if pref and proc.startswith(pref):
            if not kw or kw in title:
                chosen_hwnd = int(w["hwnd"])
                break
            if chosen_hwnd is None:
                chosen_hwnd = int(w["hwnd"])
    if chosen_hwnd is None and kw:
        for w in wins:
            if kw in (w.get("title") or "").lower():
                chosen_hwnd = int(w["hwnd"])
                break
    if chosen_hwnd is None:
        return None

    rect = wintypes.RECT()
    user32 = ctypes.windll.user32
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    if not user32.GetWindowRect(wintypes.HWND(chosen_hwnd), ctypes.byref(rect)):
        return None
    if rect.right - rect.left < 200 or rect.bottom - rect.top < 200:
        return None
    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


def _click_green_play_in_window(process_prefix: str, title_keyword: str = "") -> tuple[bool, tuple[int, int] | None]:
    """Hedef pencerenin ana içerik alanından (alt 155px ve sol sidebar HARİÇ) yeşil Play butonunu bulup tıklar."""
    if platform.system() != "Windows":
        return False, None
    rect = _get_window_rect_for_target(process_prefix, title_keyword)
    if not rect:
        return False, None
    left, top, right, bottom = rect
    width = right - left
    height = bottom - top

    crop_left = left + min(220, int(width * 0.16))
    crop_top = top + 110
    crop_right = right - 20
    crop_bottom = bottom - 155
    if crop_right - crop_left < 120 or crop_bottom - crop_top < 120:
        return False, None

    try:
        import mss
        from PIL import Image

        with mss.mss() as sct:
            mon = {
                "left": crop_left,
                "top": crop_top,
                "width": crop_right - crop_left,
                "height": crop_bottom - crop_top,
            }
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.rgb)
    except Exception:
        return False, None

    local_pt = find_green_play_button_in_image(img)
    if not local_pt:
        return False, None
    sx = crop_left + local_pt[0]
    sy = crop_top + local_pt[1]
    _click_screen_point(sx, sy)
    return True, (sx, sy)


def _clean_title(title: str) -> str:
    """Arama sonucundan gelen başlığı sadeleştirir: 'Dans Et - song and lyrics by Hayko Cepkin' -> 'Dans Et'."""
    t = (title or "").strip()
    t = re.split(r"\s+[-–|]\s+(?:song and lyrics by|song by|şarkı sözleri|spotify)\b", t, maxsplit=1, flags=re.IGNORECASE)[0]
    return t.strip()


def _click_play_button_uia_strict(
    process_prefix: str,
    title_keyword: str = "Spotify",
    exclude_bottom_bar: bool = True,
    expected_title: str = "",
    expected_artist: str = "",
) -> bool:
    """Yalnızca hedef uygulamanın (Spotify veya Chrome) ana içerik alanındaki Çal/Play butonuna UIA ile tıklar."""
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
public class MiraMouse2 {
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
    [StructLayout(LayoutKind.Sequential)] public struct PT { public int X; public int Y; }
    [DllImport("user32.dll")] public static extern bool GetCursorPos(out PT p);
    public static void Click(int x, int y) {
        PT before; bool had = GetCursorPos(out before);
        SetCursorPos(x, y);
        System.Threading.Thread.Sleep(40);
        mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
        System.Threading.Thread.Sleep(35);
        mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
        System.Threading.Thread.Sleep(40);
        if (had) { SetCursorPos(before.X, before.Y); }
    }
}
"@

$root = [System.Windows.Automation.AutomationElement]::RootElement
$targetWin = $null
# Önce işlem adına göre bul: Spotify çalarken pencere başlığı "Sanatçı - Şarkı" olur, "Spotify" geçmez
$procName = $env:MIRA_WIN_PROC
if ($procName) {
    foreach ($p in (Get-Process -Name $procName -ErrorAction SilentlyContinue)) {
        if ($p.MainWindowHandle -ne 0) {
            $targetWin = [System.Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
            if ($targetWin) { break }
        }
    }
}
$wins = if ($targetWin) { @() } else { $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition) }
foreach ($w in $wins) {
    $nm = $w.Current.Name
    if ($nm -and $nm.ToLower().Contains($kw.ToLower())) {
        $targetWin = $w
        break
    }
}
if (-not $targetWin) { Write-Output "NO_WIN"; exit 0 }

$winRect = $targetWin.Current.BoundingRectangle
$minLeft = $winRect.Left + 180
$minTop = $winRect.Top + 120
$maxBottom = if ($exclBottom) { $winRect.Bottom - 155 } else { $winRect.Bottom }

$btnCond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button
)
$expect = ([string]$env:MIRA_EXPECT).Trim().ToLower()
$artist = ([string]$env:MIRA_ARTIST).Trim().ToLower()
# 1) Arama/şarkı listesi satırları: satır adı = şarkı adı, satırdaki bağlantılarda sanatçı geçmeli.
#    Spotify en üstteki satırın butonunu "Çal: <ad>" yerine yalnız "Çal" diye adlandırır; bu yüzden
#    eski buton taraması Metro'nun orijinalini atlayıp aynı adlı başka sanatçının şarkısına basıyordu.
if ($expect -and $artist) {
    $rowCond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::DataItem
    )
    $linkCond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Hyperlink
    )
    $rowHit = $null; $rowTop = [double]::MaxValue
    foreach ($row in $targetWin.FindAll([System.Windows.Automation.TreeScope]::Descendants, $rowCond)) {
        $rn = ([string]$row.Current.Name).Trim().ToLower()
        # Arama sayfasında satır adı = şarkı adı; albüm sayfasında "Çal <ad> <sanatçı> <dinlenme> ..." gelir
        if ($rn -ne $expect -and -not (" $rn ").Contains(" $expect ")) { continue }
        $rr = $row.Current.BoundingRectangle
        if ($rr.Top -lt $minTop -or $rr.Bottom -gt $maxBottom) { continue }
        $links = ($row.FindAll([System.Windows.Automation.TreeScope]::Descendants, $linkCond) | ForEach-Object { ([string]$_.Current.Name).ToLower() }) -join " | "
        if (-not $links.Contains($artist) -and -not $rn.Contains($artist)) { continue }
        if ($rr.Top -lt $rowTop) { $rowHit = $row; $rowTop = $rr.Top }
    }
    if ($rowHit) {
        $playBtn = $null
        foreach ($b in $rowHit.FindAll([System.Windows.Automation.TreeScope]::Descendants, $btnCond)) {
            $bl = ([string]$b.Current.Name).Trim().ToLower()
            if ($bl -eq "çal" -or $bl -eq "play" -or $bl.StartsWith("çal:") -or $bl.StartsWith("play:")) { $playBtn = $b; break }
            if ($bl.StartsWith("duraklat") -or $bl.StartsWith("pause")) { Write-Output "ALREADY:$($rowHit.Current.Name)"; exit 0 }
        }
        $target = if ($playBtn) { $playBtn } else { $rowHit }
        if ($env:MIRA_DRY -eq "1") { Write-Output "WOULD_ROW:$($rowHit.Current.Name) [$artist]"; exit 0 }
        try {
            $target.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
            Write-Output "INVOKED_ROW:$($rowHit.Current.Name)"
            exit 0
        } catch { }
    }
}

# Sanatçı biliniyorsa ama satır henüz yoksa (sayfa yükleniyor) rastgele bir Çal butonuna basma:
# aynı adlı başka sanatçının şarkısı çalardı. Çağıran taraf kısa bir süre sonra tekrar dener.
if ($expect -and $artist) { Write-Output "NO_ROW"; exit 0 }
$btns = $targetWin.FindAll([System.Windows.Automation.TreeScope]::Descendants, $btnCond)
# 2) Satır bulunamazsa buton adına göre seç: "Çal: <şarkı>" tam eşleşme > adı içeren > sayfanın tek büyük "Çal" butonu.
# Eskiden bölgedeki İLK Çal butonuna basılıyordu; arama sayfasında bu yanlış şarkı demekti.
$best = $null; $bestScore = 0; $bestTop = [double]::MaxValue
foreach ($b in $btns) {
    $bn = ($b.Current.Name -as [string])
    if (-not $bn) { continue }
    $low = $bn.Trim().ToLower()
    $score = 0
    if ($low -eq "çal" -or $low -eq "play" -or $low -eq "oynat") { $score = 1 }
    elseif ($expect -and ($low.StartsWith("çal:") -or $low.StartsWith("play:"))) {
        $label = $low.Substring($low.IndexOf(":") + 1).Trim()
        if ($label -eq $expect) { $score = 3 }
        elseif ($label.Contains($expect) -or $expect.Contains($label)) { $score = 2 }
    }
    if ($score -eq 0) { continue }
    $rect = $b.Current.BoundingRectangle
    if ($rect.Width -lt 24 -or $rect.Height -lt 24) { continue }
    if ($rect.Left -lt $minLeft -or $rect.Top -lt $minTop -or $rect.Bottom -gt $maxBottom) { continue }
    if ($score -gt $bestScore -or ($score -eq $bestScore -and $rect.Top -lt $bestTop)) {
        $best = $b; $bestScore = $score; $bestTop = $rect.Top
    }
}
if ($best) {
    $bn = $best.Current.Name
    if ($env:MIRA_DRY -eq "1") { Write-Output "WOULD:$bn"; exit 0 }
    try {
        $pat = $best.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
        $pat.Invoke()
        Write-Output "INVOKED:$bn"
        exit 0
    } catch {
        $rect = $best.Current.BoundingRectangle
        [MiraMouse2]::Click([int]($rect.Left + $rect.Width / 2), [int]($rect.Top + $rect.Height / 2))
        Write-Output "CLICKED:$bn"
        exit 0
    }
}
Write-Output "NO_BTN"
"""
    try:
        env = {
            **os.environ,
            "MIRA_WIN_KW": title_keyword or process_prefix,
            # Tarayıcıda (chrome/msedge) aynı işlemde onlarca pencere olabilir; işlemle arama yalnız uygulama için
            "MIRA_WIN_PROC": process_prefix if process_prefix.lower() == "spotify" else "",
            "MIRA_EXCL_BOTTOM": "1" if exclude_bottom_bar else "0",
            "MIRA_EXPECT": _clean_title(expected_title),
            "MIRA_ARTIST": (expected_artist or "").strip(),
        }
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=8,
            env=env,
        )
        out = (res.stdout or "").strip()
        return out.startswith(("INVOKED", "CLICKED", "ALREADY"))
    except Exception:
        return False


def _trigger_and_verify_local_playback(
    process_prefix: str,
    title_keyword: str,
    expected_title: str,
    expected_query: str,
    initial_wait: float = 2.4,
    max_attempts: int = 5,
    expected_artist: str = "",
) -> dict[str, Any]:
    """
    Sayfa/uygulama açıldıktan sonra:
    1. Pencereyi öne getirir.
    2. Her denemede önce GSMTC ile zaten aranan şarkı çalıyor mu bakar.
    3. Değilse Spotify Yeşili Play Butonu algılayıcısını (alt bar hariç) dener.
    4. Bulamazsa UIAutomation ile ana içerikteki Çal/Play butonunu dener.
    5. Tıklama sonrası GSMTC ile gerçekten aranan şarkının çaldığını doğrular.
    """
    from mira.tools.windows import manage_window

    time.sleep(initial_wait)
    manage_window(title_keyword or process_prefix, "focus")
    time.sleep(0.35)

    method_used = "opened_only"
    clicked_any = False

    for attempt in range(max_attempts):
        sess = get_windows_media_session(prefer_spotify=True)
        if sess.get("playing") and _matches_expected(
            sess.get("title", ""), sess.get("artist", ""), expected_title, expected_query, expected_artist
        ):
            return {
                "auto_played": True,
                "verified_playing": True,
                "method": method_used if clicked_any else "already_playing",
                "now_playing": {"title": sess.get("title", ""), "artist": sess.get("artist", "")},
            }

        # 1) UI Automation Invoke: butona fareyi hiç kullanmadan basar (tercih edilen yol)
        if _click_play_button_uia_strict(
            process_prefix,
            title_keyword,
            exclude_bottom_bar=True,
            expected_title=expected_title or expected_query,
            expected_artist=expected_artist,
        ):
            clicked_any = True
            method_used = "uia"
            time.sleep(1.0)
            sess_after = get_windows_media_session(prefer_spotify=True)
            if sess_after.get("playing") and _matches_expected(
                sess_after.get("title", ""), sess_after.get("artist", ""), expected_title, expected_query, expected_artist
            ):
                return {
                    "auto_played": True,
                    "verified_playing": True,
                    "method": "uia",
                    "now_playing": {"title": sess_after.get("title", ""), "artist": sess_after.get("artist", "")},
                }
        else:
            # 2) Son çare: yeşil Play butonunu ekranda bulup tıkla (imleç tıklamadan sonra eski yerine döner)
            clicked, _pt = _click_green_play_in_window(process_prefix, title_keyword)
            if clicked:
                clicked_any = True
                method_used = "green_button"
                time.sleep(1.0)
                sess_after = get_windows_media_session(prefer_spotify=True)
                if sess_after.get("playing") and _matches_expected(
                    sess_after.get("title", ""), sess_after.get("artist", ""), expected_title, expected_query, expected_artist
                ):
                    return {
                        "auto_played": True,
                        "verified_playing": True,
                        "method": "green_button",
                        "now_playing": {"title": sess_after.get("title", ""), "artist": sess_after.get("artist", "")},
                    }
                if sess_after.get("playing") and attempt >= 1:
                    return {
                        "auto_played": True,
                        "verified_playing": False,
                        "method": "green_button",
                        "now_playing": {"title": sess_after.get("title", ""), "artist": sess_after.get("artist", "")},
                    }

        time.sleep(0.8)

    final_sess = get_windows_media_session(prefer_spotify=True)
    verified = bool(
        final_sess.get("playing")
        and _matches_expected(final_sess.get("title", ""), final_sess.get("artist", ""), expected_title, expected_query, expected_artist)
    )
    return {
        "auto_played": clicked_any or verified,
        "verified_playing": verified,
        "method": method_used,
        "now_playing": (
            {"title": final_sess.get("title", ""), "artist": final_sess.get("artist", "")}
            if final_sess.get("ok")
            else {}
        ),
    }


# =====================================================================
# 5. YÜKSEK SEVİYE SPOTIFY ARAÇLARI (MIRA TOOLS TARAFINDAN ÇAĞRILIR)
# =====================================================================


def _desktop_note(entity: dict[str, Any] | None, q: str, ver: dict[str, Any]) -> str:
    """Modele dürüst durum bildirir: doğrulanmadıysa gerçekte neyin çaldığını söyler."""
    want = (entity or {}).get("title") or q
    artist = (entity or {}).get("artist") or ""
    label = f"{want} - {artist}" if artist else want
    if ver.get("verified_playing"):
        return f"Spotify'da '{label}' çalıyor (doğrulandı)."
    now = ver.get("now_playing") or {}
    if now.get("title"):
        return (
            f"'{label}' istendi ama Spotify'da şu an '{now.get('title')} - {now.get('artist', '')}' çalıyor; "
            "istenen kayıt doğrulanamadı. Kullanıcıya bunu açıkça söyle."
        )
    return f"Spotify'da '{label}' açıldı ama çalmaya başladığı doğrulanamadı."


async def spotify_play(
    query: str = "",
    *,
    item_type: str = "track",
    mode: str = "desktop",  # desktop | auto | web
    browser: str = "",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """
    Sıfırdan tasarlanmış iki katmanlı Spotify oynatıcı:
    1) Resmi Spotify Web API bağlıysa doğrudan API üzerinden %100 kesin oynatır.
    2) Varsayılan olarak Spotify Masaüstü uygulamasını kullanır; kapalıysa önce masaüstü
       uygulamasını açıp penceresinin hazır olmasını bekler, sonra kesin şarkı URI'sini
       açıp Spotify Yeşili Play butonu + UIA ile başlatır ve Windows GSMTC ile doğrular.
    3) Yalnızca mode='web' istendiğinde (veya masaüstü uygulaması hiç kurulu değilse) Chrome Web açar.
    """
    from mira.tools.media import VK_MEDIA_PLAY_PAUSE, _tap_vk, open_in_browser

    q = (query or "").strip()
    phone = PHONE_TARGET.get()
    if phone is not None:
        return await _spotify_play_on_phone(q, item_type, settings, phone)
    target_mode = (mode or "desktop").strip().lower()
    if browser and browser.strip().lower() in {"chrome", "edge", "browser", "web", "tarayıcı"} and target_mode != "desktop":
        target_mode = "web"

    # Sorgu boşsa mevcut oynatmayı devam ettir (masaüstü kapalıysa önce aç!)
    if not q:
        if settings is not None:
            api = SpotifyAPIClient(settings)
            if api.is_connected():
                res = await api.control("resume")
                if res.get("ok"):
                    return {"ok": True, "mode": "spotify_api", "action": "resumed", "note": "Spotify oynatması devam ettirildi."}
        if target_mode == "web" or platform.system() != "Windows":
            opened = open_in_browser("https://open.spotify.com/", preferred_browser=browser or "chrome")
            return {"ok": True, "mode": "spotify_web", "browser": opened, "note": "Spotify Web açıldı."}
        ok_open, newly = await asyncio.to_thread(_ensure_spotify_desktop_open, 12.0)
        if not ok_open:
            opened = open_in_browser("https://open.spotify.com/", preferred_browser=browser or "chrome")
            return {"ok": True, "mode": "spotify_web", "browser": opened, "note": "Spotify masaüstü bulunamadı, Spotify Web açıldı."}
        await asyncio.sleep(0.8 if newly else 0.4)
        _tap_vk(VK_MEDIA_PLAY_PAUSE)
        return {
            "ok": True,
            "mode": "spotify_desktop",
            "launched_desktop": newly,
            "action": "resumed",
            "note": "Spotify masaüstü uygulaması açıldı ve oynatma başlatıldı.",
        }

    # 1. Kesin Spotify Entity (URI + URL + başlık/sanatçı) çöz
    entity = await resolve_spotify_entity(q, item_type=item_type, settings=settings)

    # 2. Resmi Spotify Web API bağlıysa doğrudan API'den çal (0 UI hack!)
    if settings is not None and entity and entity.get("type") != "search" and target_mode != "web":
        api = SpotifyAPIClient(settings)
        if api.is_connected():
            play_res = await api.play_entity(entity["uri"], item_type=entity.get("type", "track"))
            if play_res.get("ok"):
                now: dict[str, Any] = {}
                for _ in range(4):
                    await asyncio.sleep(0.4)
                    now = await api.now_playing()
                    if now.get("playing") and now.get("uri") == entity["uri"]:
                        break
                return {
                    "ok": True,
                    "mode": "spotify_api",
                    "query": q,
                    "title": entity.get("title", ""),
                    "artist": entity.get("artist", ""),
                    "uri": entity["uri"],
                    "url": entity["url"],
                    "verified_playing": bool(now.get("playing")),
                    "now_playing": {k: now.get(k) for k in ("title", "artist", "device")},
                    "auto_played": True,
                    "physical_clicks": [],
                    "note": f"Spotify API üzerinden '{(entity or {}).get('title') or q}' arka planda çalınıyor.",
                }
            # API çalamadıysa (cihaz yok, 403 vb.) aşağıdaki masaüstü yoluna düşülür

    # 3. Yerel Spotify Web modu (yalnızca açıkça web/Chrome istendiyse)
    if target_mode == "web" or platform.system() != "Windows":
        url = entity["url"] if entity else f"https://open.spotify.com/search/{urllib.parse.quote(q)}"
        opened_with = open_in_browser(url, preferred_browser=browser or "chrome")
        if platform.system() == "Windows":
            ver = await asyncio.to_thread(
                _trigger_and_verify_local_playback,
                "chrome" if "chrome" in (browser or "chrome").lower() else "msedge",
                "Spotify",
                entity.get("title", "") if entity else "",
                q,
                3.6,
                5,
                (entity or {}).get("artist", ""),
            )
        else:
            ver = {"auto_played": False, "verified_playing": False, "method": "opened_only", "now_playing": {}}
        return {
            "ok": True,
            "mode": "spotify_web",
            "browser": opened_with,
            "query": q,
            "title": entity.get("title", "") if entity else "",
            "artist": entity.get("artist", "") if entity else "",
            "url": url,
            "resolved_via": entity.get("source", "search") if entity else "search",
            **ver,
            "note": (
                f"'{(entity or {}).get('title') or q}' Chrome'da Spotify Web'de açıldı ve çalıyor."
                if ver.get("verified_playing") or ver.get("auto_played")
                else "Şarkı Spotify Web'de açıldı; tarayıcı otomatik oynatmayı engellediyse yeşil Çal butonuna basabilirsin."
            ),
        }

    # 4. Yerel Spotify Masaüstü Uygulaması modu:
    # ÖNCE masaüstü uygulamasının açık olduğundan emin ol; kapalıysa aç ve penceresini bekle!
    desktop_ready, launched_desktop = await asyncio.to_thread(_ensure_spotify_desktop_open, 12.0)
    if not desktop_ready:
        # Spotify masaüstü uygulaması kurulu değilse otomatik Chrome Spotify Web'e düş
        return await spotify_play(q, item_type=item_type, mode="web", browser=browser or "chrome", settings=settings)

    # Uygulama kesinlikle açık ve hazır -> şimdi şarkı URI'sini gönder (soğuk açılışta URI yutulmaz!)
    # Şarkı için masaüstünde kesin URI yerine "ad + sanatçı" araması açılır: track URI masaüstünde
    # albüm sayfasını açar, şarkının satırı ekran dışında kalınca albümün 1. şarkısı çalıyordu.
    # Arama sayfasında aranan satır en üstte çıkar ve satır sanatçısıyla doğrulanarak seçilir.
    if entity and entity.get("type") in {"track", "search"} and entity.get("title") and entity.get("artist"):
        target_uri = f"spotify:search:{urllib.parse.quote(_clean_title(entity['title']) + ' ' + entity['artist'])}"
    else:
        target_uri = entity["uri"] if entity else f"spotify:search:{urllib.parse.quote(q)}"
    try:
        os.startfile(target_uri)  # type: ignore[attr-defined]
    except OSError:
        return await spotify_play(q, item_type=item_type, mode="web", browser=browser or "chrome", settings=settings)

    ver = await asyncio.to_thread(
        _trigger_and_verify_local_playback,
        "spotify",
        "Spotify",
        entity.get("title", "") if entity else "",
        q,
        2.2,
        6,
        (entity or {}).get("artist", ""),
    )
    return {
        "ok": True,
        "mode": "spotify_desktop",
        "launched_desktop": launched_desktop,
        "query": q,
        "title": entity.get("title", "") if entity else "",
        "artist": entity.get("artist", "") if entity else "",
        "uri": target_uri,
        "url": entity["url"] if entity else "",
        "resolved_via": entity.get("source", "search") if entity else "search",
        **ver,
        "note": _desktop_note(entity, q, ver),
    }


async def _spotify_play_on_phone(q: str, item_type: str, settings: Settings | None, phone: Any) -> dict[str, Any]:
    """Telefondan istendi: bilgisayarda hiçbir şey açmadan telefondaki Spotify'da çal."""
    api = SpotifyAPIClient(settings) if settings is not None else None
    connected = bool(api and api.is_connected())
    if not q:
        if connected:
            res = await api.control("resume")  # type: ignore[union-attr]
            if res.get("ok"):
                return {"ok": True, "device": "phone", "action": "resumed", "note": "Telefonunda Spotify devam ediyor."}
        await phone("spotify:")
        return {"ok": True, "opened_on": "phone", "note": "Telefonunda Spotify açıldı."}
    entity = await resolve_spotify_entity(q, item_type=item_type, settings=settings)
    exact = entity is not None and entity.get("type") != "search"
    if connected and exact:
        res = await api.play_entity(entity["uri"], item_type=entity.get("type", "track"))  # type: ignore[union-attr,index]
        if res.get("ok"):
            return {
                "ok": True,
                "device": "phone",
                "title": entity.get("title", ""),  # type: ignore[union-attr]
                "artist": entity.get("artist", ""),  # type: ignore[union-attr]
                "uri": entity["uri"],  # type: ignore[index]
                "note": f"'{entity.get('title') or q}' telefonundaki Spotify'da çalıyor.",  # type: ignore[union-attr]
            }
    target = entity["uri"] if exact else f"spotify:search:{q}"  # type: ignore[index]
    await phone(target)
    return {
        "ok": True,
        "opened_on": "phone",
        "title": (entity or {}).get("title", ""),
        "artist": (entity or {}).get("artist", ""),
        "note": "Spotify telefonda bu şarkıyla açıldı; çalmaya başlamadıysa kullanıcının oynat'a dokunması gerekebilir.",
    }


async def spotify_now_playing(settings: Settings | None = None) -> dict[str, Any]:
    """Şu an Spotify'da hangi şarkının çaldığını döner (önce API, yoksa Windows GSMTC)."""
    if settings is not None:
        api = SpotifyAPIClient(settings)
        if api.is_connected():
            return await api.now_playing()
    return await asyncio.to_thread(get_windows_media_session, True)


async def spotify_control(action: str, value: Any = None, settings: Settings | None = None) -> dict[str, Any]:
    """Spotify oynatmasını kontrol eder: pause, resume, next, previous, shuffle, repeat, volume."""
    if settings is not None:
        api = SpotifyAPIClient(settings)
        if api.is_connected():
            res = await api.control(action, value=value)
            if res.get("ok"):
                return res

    # Yerel yedek: Windows medya tuşları veya uygulama bazlı ses
    act = action.strip().lower()
    if act == "volume" and value is not None:
        from mira.tools.system import set_app_volume

        return await asyncio.to_thread(set_app_volume, "spotify", int(value), None)

    from mira.tools.media import media_control

    mapping = {
        "pause": "play_pause",
        "duraklat": "play_pause",
        "resume": "play_pause",
        "play": "play_pause",
        "devam": "play_pause",
        "next": "next",
        "sonraki": "next",
        "previous": "previous",
        "prev": "previous",
        "önceki": "previous",
        "stop": "stop",
    }
    mapped = mapping.get(act)
    if not mapped:
        return {
            "ok": False,
            "error": f"'{action}' komutu için Spotify API bağlantısı gerekli (http://127.0.0.1:8765/api/spotify/login).",
        }
    res = await asyncio.to_thread(media_control, mapped)
    return {**res, "source": "windows_media_keys"}


async def spotify_queue(query: str, settings: Settings | None = None) -> dict[str, Any]:
    """Aranan şarkıyı Spotify sırasına (queue) ekler (Spotify API gerektirir)."""
    if settings is None:
        return {"ok": False, "error": "Ayarlar yüklenemedi."}
    api = SpotifyAPIClient(settings)
    if not api.is_connected():
        return {
            "ok": False,
            "error": "Sıraya şarkı eklemek (queue) için Spotify API bağlantısı gerekli. .env'ye SPOTIFY_CLIENT_ID ekleyip /api/spotify/login üzerinden bağlanabilirsin.",
        }
    entity = await resolve_spotify_entity(query, item_type="track", settings=settings)
    if not entity:
        return {"ok": False, "error": f"'{query}' için Spotify parçası bulunamadı."}
    res = await api.queue_uri(entity["uri"])
    if res.get("ok"):
        return {
            "ok": True,
            "title": entity.get("title", ""),
            "artist": entity.get("artist", ""),
            "uri": entity["uri"],
            "note": f"'{entity.get('title') or query}' Spotify sırasına eklendi.",
        }
    return res


def _need_api(settings: Settings | None) -> tuple[SpotifyAPIClient | None, dict[str, Any] | None]:
    if settings is None:
        return None, {"ok": False, "error": "Ayarlar yüklenemedi."}
    api = SpotifyAPIClient(settings)
    if not api.is_connected():
        return None, {
            "ok": False,
            "error": "Bu özellik için Spotify API bağlantısı gerekli (http://127.0.0.1:8765/api/spotify/login).",
        }
    return api, None


async def spotify_my_playlists(settings: Settings | None = None) -> dict[str, Any]:
    """Kullanıcının kendi çalma listelerinin adlarını döner."""
    api, err = _need_api(settings)
    if err or api is None:
        return err or {"ok": False}
    pls = await api.my_playlists()
    if not pls:
        return {"ok": False, "error": "Spotify hesabında çalma listesi bulunamadı ya da liste okuma izni yok. Bağlantıyı yeniden kurmayı dene."}
    return {"ok": True, "count": len(pls), "playlists": [p.get("name", "") for p in pls]}


async def spotify_play_my_playlist(
    name: str, shuffle: bool | None = None, settings: Settings | None = None
) -> dict[str, Any]:
    """SADECE kullanıcının kendi listelerinden çalar; bulamazsa genel aramaya düşmez, 'yok' der."""
    api, err = _need_api(settings)
    if err or api is None:
        return err or {"ok": False}
    pls = await api.my_playlists()
    pl = api.match_playlist(pls, name)
    if not pl:
        return {
            "ok": False,
            "found": False,
            "error": f"Spotify hesabında '{name}' adında bir çalma listen yok. Hiçbir şey çalmadım.",
            "your_playlists": [p.get("name", "") for p in pls][:30],
        }
    res = await api.play_context_or_uris(context_uri=pl.get("uri", ""), shuffle=shuffle)
    if res.get("ok"):
        return {"ok": True, "playlist": pl.get("name", ""), "note": f"'{pl.get('name', '')}' listen çalıyor."}
    return res


async def spotify_play_nth(number: int, playlist: str = "", settings: Settings | None = None) -> dict[str, Any]:
    """Listedeki N. şarkıyı (1 tabanlı) açar. playlist boşsa şu an çalan liste/albüm kullanılır."""
    api, err = _need_api(settings)
    if err or api is None:
        return err or {"ok": False}
    try:
        n = int(number)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Kaçıncı şarkı olduğunu anlayamadım."}
    if n < 1:
        return {"ok": False, "error": "Şarkı sırası 1 veya daha büyük olmalı."}

    list_name = ""
    pl_total: int | None = None
    if (playlist or "").strip():
        pls = await api.my_playlists()
        pl = api.match_playlist(pls, playlist)
        if not pl:
            return {
                "ok": False,
                "found": False,
                "error": f"Spotify hesabında '{playlist}' adında bir çalma listen yok. Hiçbir şey çalmadım.",
                "your_playlists": [p.get("name", "") for p in pls][:30],
            }
        context_uri, list_name = pl.get("uri", ""), pl.get("name", "")
        info = pl.get("items") or pl.get("tracks") or {}
        pl_total = info.get("total") if isinstance(info, dict) else None
    else:
        np = await api.now_playing()
        context_uri = np.get("context_uri", "")
        if not context_uri or not context_uri.split(":")[1:2] or context_uri.split(":")[1] not in {"playlist", "album"}:
            return {
                "ok": False,
                "error": "Şu an bir liste ya da albümden çalmıyor. Hangi listenin olduğunu söyler misin? (ör. 'Spor listemin 2. şarkısı')",
            }
        list_name = "çalan liste"

    # Takip edilen (başkasının) listelerin içeriğini Spotify okutmaz (403) ama çalmaya izin verir:
    # bu yüzden önce çalıp sonra çalan şarkıya bakılır; toplam şarkı sayısı biliniyorsa sınır kontrolü yapılır.
    total = None
    if pl_total is not None:
        total = pl_total
        if n > total:
            return {"ok": False, "error": f"{list_name} listesinde {total} şarkı var; {n}. şarkı yok."}
    track = await api.context_track(context_uri, n - 1)
    res = await api.play_context_at(context_uri, n - 1)
    if not res.get("ok"):
        return res
    if track is None:
        await asyncio.sleep(1.5)
        np = await api.now_playing()
        if np.get("title"):
            track = {"title": np["title"], "artist": np.get("artist", ""), "kind": np.get("kind", "track")}
    if track is None:
        return {"ok": True, "note": f"{list_name}: {n}. öğe açıldı."}
    word = "podcast bölümü" if track.get("kind") == "episode" else "şarkı"
    return {
        "ok": True,
        "title": track["title"],
        "artist": track["artist"],
        "kind": track.get("kind", "track"),
        "note": f"{list_name}: {n}. {word} '{track['title']}' ({track['artist']}) açıldı.",
    }


async def spotify_play_liked(shuffle: bool | None = None, settings: Settings | None = None) -> dict[str, Any]:
    """Beğenilen Şarkılar'dan çalar. Spotify tek istekte en fazla 100 şarkı kabul eder:
    karışıkta tüm beğenilenlerden rastgele 100, sıralıda en yeni 100 çalınır."""
    api, err = _need_api(settings)
    if err or api is None:
        return err or {"ok": False}
    tracks = [t for t in await api.liked_tracks(500) if t.get("uri", "").startswith("spotify:track:")]
    if not tracks:
        return {"ok": False, "error": "Beğenilen şarkı bulunamadı ya da kitaplık okuma izni yok."}
    total = len(tracks)
    if total > 100:
        picked = random.sample(tracks, 100) if shuffle else tracks[:100]
    else:
        picked = list(tracks)
        if shuffle:
            random.shuffle(picked)
    res = await api.play_context_or_uris(uris=[t["uri"] for t in picked], shuffle=False)
    if not res.get("ok"):
        return res
    how = "rastgele seçilmiş" if (shuffle and total > 100) else ("karıştırılmış" if shuffle else "en yeni")
    note = f"Beğenilenlerinden {how} {len(picked)} şarkı çalıyor."
    if total > 100 and not shuffle:
        note += f" (Toplam {total} beğenin var; Spotify bir seferde 100 şarkıya izin verir. 'Karışık çal' dersen hepsinden seçerim.)"
    return {"ok": True, "total_liked": total, "playing": len(picked), "note": note}


async def _target_track(
    api: SpotifyAPIClient, query: str, settings: Settings | None
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """query boşsa şu an çalan parça, doluysa aranan parça."""
    if (query or "").strip():
        ent = await resolve_spotify_entity(query, item_type="track", settings=settings)
        if not ent or not ent.get("uri", "").startswith("spotify:track:"):
            return None, {"ok": False, "error": f"'{query}' için Spotify parçası bulunamadı."}
        return {"uri": ent["uri"], "title": ent.get("title", ""), "artist": ent.get("artist", "")}, None
    np = await api.now_playing()
    if np.get("kind") == "episode":
        return None, {"ok": False, "error": f"Şu an çalan '{np.get('title', '')}' bir podcast bölümü, şarkı değil; beğenilemez ya da listeye eklenemez."}
    if not str(np.get("uri", "")).startswith("spotify:track:"):
        return None, {"ok": False, "error": "Şu an çalan bir Spotify şarkısı yok; hangi şarkı olduğunu söyler misin?"}
    return {"uri": np["uri"], "title": np.get("title", ""), "artist": np.get("artist", "")}, None


async def spotify_like(query: str = "", remove: bool = False, settings: Settings | None = None) -> dict[str, Any]:
    """Çalan (veya adı verilen) şarkıyı Beğenilenler'e ekler ya da kaldırır."""
    api, err = _need_api(settings)
    if err or api is None:
        return err or {"ok": False}
    track, err = await _target_track(api, query, settings)
    if err or track is None:
        return err or {"ok": False}
    res = await api.save_tracks([track["uri"]], remove=remove)
    if res.get("ok"):
        verb = "beğenilenlerden kaldırıldı" if remove else "beğenilenlere eklendi"
        return {"ok": True, "title": track["title"], "artist": track["artist"], "note": f"'{track['title']}' {verb}."}
    return res


async def spotify_add_to_playlist(playlist: str, query: str = "", settings: Settings | None = None) -> dict[str, Any]:
    """Çalan (veya adı verilen) şarkıyı kullanıcının kendi listesine ekler; liste yoksa eklemez."""
    api, err = _need_api(settings)
    if err or api is None:
        return err or {"ok": False}
    pls = await api.my_playlists()
    pl = api.match_playlist(pls, playlist)
    if not pl:
        return {
            "ok": False,
            "found": False,
            "error": f"Spotify hesabında '{playlist}' adında bir çalma listen yok. Hiçbir şey eklemedim.",
            "your_playlists": [p.get("name", "") for p in pls][:30],
        }
    track, err = await _target_track(api, query, settings)
    if err or track is None:
        return err or {"ok": False}
    res = await api.add_to_playlist(pl["id"], [track["uri"]])
    if res.get("ok"):
        return {"ok": True, "note": f"'{track['title']}' → '{pl.get('name', '')}' listesine eklendi."}
    return res


async def spotify_remove_from_playlist(playlist: str, query: str = "", settings: Settings | None = None) -> dict[str, Any]:
    """Çalan (veya adı verilen) şarkıyı kullanıcının kendi listesinden çıkarır; liste yoksa hiçbir şey yapmaz."""
    api, err = _need_api(settings)
    if err or api is None:
        return err or {"ok": False}
    pls = await api.my_playlists()
    pl = api.match_playlist(pls, playlist)
    if not pl:
        return {
            "ok": False,
            "found": False,
            "error": f"Spotify hesabında '{playlist}' adında bir çalma listen yok. Hiçbir şey çıkarmadım.",
            "your_playlists": [p.get("name", "") for p in pls][:30],
        }
    track, err = await _target_track(api, query, settings)
    if err or track is None:
        return err or {"ok": False}
    res = await api.remove_from_playlist(pl["id"], [track["uri"]])
    if res.get("ok"):
        return {"ok": True, "note": f"'{track['title']}' → '{pl.get('name', '')}' listesinden çıkarıldı."}
    return res


async def spotify_create_playlist(
    name: str, add_current: bool = False, public: bool = False, settings: Settings | None = None
) -> dict[str, Any]:
    """Yeni (varsayılan gizli) çalma listesi oluşturur; istenirse çalan şarkıyı içine ekler."""
    api, err = _need_api(settings)
    if err or api is None:
        return err or {"ok": False}
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "Liste için bir ad söyler misin?"}
    existing = [p for p in await api.my_playlists() if _normalize_text(p.get("name", "")) == _normalize_text(name)]
    if existing:
        return {"ok": False, "error": f"'{name}' adında bir listen zaten var; yenisini oluşturmadım.", "exists": True}
    res = await api.create_playlist(name, public=public)
    if not res.get("ok"):
        return res
    note = f"'{res['name']}' listesi oluşturuldu ({'herkese açık' if public else 'gizli'})."
    if add_current:
        track, terr = await _target_track(api, "", settings)
        if terr or track is None:
            note += f" Çalan şarkıyı ekleyemedim: {(terr or {}).get('error', '')}"
        else:
            add = await api.add_to_playlist(res["id"], [track["uri"]])
            note += f" '{track['title']}' eklendi." if add.get("ok") else " Şarkıyı eklerken hata oldu."
    return {"ok": True, "playlist": res["name"], "note": note}


async def spotify_status(settings: Settings) -> dict[str, Any]:
    """Spotify entegrasyon durumunu (API bağlı mı, uygulama açık mı, ne çalıyor) döner."""
    api = SpotifyAPIClient(settings)
    connected = api.is_connected()
    running = await asyncio.to_thread(_is_spotify_running)
    np_info = await spotify_now_playing(settings)
    devices = await api.get_devices() if connected else []
    return {
        "ok": True,
        "api_configured": bool(spotify_client_id(settings)),
        "api_connected": connected,
        "desktop_running": running,
        "devices": [{"name": d.get("name"), "type": d.get("type"), "active": d.get("is_active")} for d in devices],
        "now_playing": np_info,
    }
