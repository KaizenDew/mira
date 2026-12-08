from __future__ import annotations

import asyncio
import base64
import contextvars
import difflib
import hashlib
import json
import os
import platform
import random
import re
import secrets
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

from mira import secret_store
from mira.config import Settings
from mira.tools.spotify_desktop import (  # noqa: F401  (testler ve diğer modüller bu adları buradan kullanır)
    _HARDWAREINPUT,
    _INPUT,
    _INPUT_UNION,
    _KEYBDINPUT,
    _MOUSEINPUT,
    INPUT_MOUSE,
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
    _clean_title,
    _click_green_play_in_window,
    _click_play_button_uia_strict,
    _click_screen_point,
    _ensure_spotify_desktop_open,
    _find_spotify_desktop_exe,
    _get_window_rect_for_target,
    _is_spotify_running,
    _launch_spotify_background,
    _minimize_spotify_windows,
    find_green_play_button_in_image,
    get_windows_media_session,
)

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


# Telefondan gelen istekte brain bunu ayarlar: async fn(uri) telefonda bir adres/Spotify URI'si açar.
# Ayarlıyken bilgisayarda Spotify açılmaz; çalma telefondaki Spotify'a gider.
PHONE_TARGET: contextvars.ContextVar[Any] = contextvars.ContextVar("mira_spotify_phone_target", default=None)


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


# ---- Yanlış duyulmuş şarkı adını tanıma (2026-12-01) ----
# Sesli istekte ad çoğu zaman bozuk gelir: "Bana Rastla - Doğu Marin" -> "Rahatla Doğum Marin".
# Spotify'ın ilk sonucu ("Rahatlatıcı Doğa") yerine, söylenene kelime kelime en çok benzeyen aday seçilir.
_QUERY_FILLER = frozenset({
    "sarki", "sarkisi", "sarkisini", "sarkiyi", "ac", "cal", "dinle", "dinlet", "spotify", "spotifydan",
    "spotifyda", "lutfen", "bir", "sey", "the",
    # duyulan cümledeki komut kelimeleri (adın parçası olmaları çok nadir)
    "bi", "ve", "ya", "mi", "mu", "da", "de", "dan", "den", "misin", "musun", "misiniz", "acar", "acarmisin",
    "acsana", "calsana", "calar", "oynat", "koy", "hayir", "evet", "tamam", "mira", "hey", "degil", "simdi",
    "sunu", "bunu", "adi", "adli", "isimli", "olan",
})
# Kullanıcı gerçekten rastgele istedi mi: duyulan sözde bunlardan biri yoksa model "rastgele" dese de belli bir şarkıdır
_GENERIC_WORDS = re.compile(r"\b(random|rastgele|rasgele|karisik|herhangi|farketmez|fark etmez|sen sec|ne istersen|shuffle)\b")
_GENERIC_MUSIC = frozenset({
    "random", "rastgele", "rasgele", "karisik", "herhangi", "herhangi bir", "herhangi bir sarki", "bir sarki",
    "sarki", "muzik", "bir muzik", "bir sey", "bir seyler", "rastgele sarki", "rastgele bir sarki", "random sarki",
    "karisik sarki", "karisik muzik", "shuffle", "rastgele muzik", "random muzik", "farketmez", "fark etmez",
    "sen sec", "ne istersen", "guzel bir sarki", "guzel bir sey",
})
SIMILAR_WORD = 0.7  # bu oranın altındaki benzerlik "aynı kelime" sayılmaz


def is_generic_music_request(query: str) -> bool:
    """'random', 'rastgele bir şarkı', 'bir şey çal' gibi belli bir şarkı adı olmayan istekler."""
    q = _normalize_text(query)
    # "Spotify'dan" kesmeyle "spotify dan" olur: ek de atılır
    q = re.sub(r"\b(ac|cal|dinle|dinlet|calsana|acsana|spotifydan|spotifyda|spotify|dan|da|den|de|lutfen)\b", " ", q)
    q = re.sub(r"\s+", " ", q).strip()
    return q in _GENERIC_MUSIC


def _word_sim(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def _query_words(query: str) -> list[str]:
    return [t for t in _normalize_text(query).split() if len(t) >= 2 and t not in _QUERY_FILLER]


def match_score(query: str, title: str, artist: str) -> float:
    """Söylenen sözün (bozuk olabilir) bir şarkıya benzerliği: kabaca 0..1.

    Her söylenen kelime şarkı adı + sanatçıdaki en yakın kelimeyle karşılaştırılır (rahatla ~ rastla,
    doğum ~ doğu). Söylenmeyen fazladan başlık kelimeleri azıcık puan düşürür ("Bana Rastladılar" yerine
    "Bana Rastla" seçilsin).
    """
    words = _query_words(query)
    have = _normalize_text(f"{title} {artist}").split()
    if not words or not have:
        return 0.0
    got = 0.0
    for w in words:
        best = max(_word_sim(w, h) for h in have)
        if best >= SIMILAR_WORD:
            got += best
    title_words = _normalize_text(_clean_title(title)).split()
    extra = sum(1 for t in title_words if max(_word_sim(t, w) for w in words) < SIMILAR_WORD)
    return got / len(words) - 0.05 * extra


def _covered(words: list[str], said: list[str]) -> float:
    """`words`ün ne kadarı söylenenler arasında (yaklaşık) geçiyor: 0..1."""
    if not words or not said:
        return 0.0
    total = 0.0
    for w in words:
        best = max(_word_sim(w, h) for h in said)
        if best >= SIMILAR_WORD:
            total += best
    return total / len(words)


def heard_score(heard: str, title: str, artist: str) -> float:
    """Kullanıcının uzun, komutla karışık sözüne bir şarkının benzerliği: kabaca 0..1.

    Uzun cümlede ("Şarkıyı döngüye alır mısın? Bana rastla ve döngüye al") söylenen kelimelerin çoğu şarkıyla
    ilgisizdir; bu yüzden asıl ölçü şarkı adının ne kadarının söylendiğidir. Sanatçı adı ve söylenenlerin ne
    kadarının şarkıya ait olduğu (tek kelimelik "Bana" adlı bir şarkı "Bana Rastla"yı geçmesin) azıcık katılır.
    """
    said = _query_words(heard)
    title_words = [t for t in _normalize_text(_clean_title(title)).split() if t]
    artist_words = [t for t in _normalize_text(artist).split() if len(t) >= 2]
    if not said or not title_words:
        return 0.0
    cover = 0.75 * _covered(title_words, said) + 0.25 * _covered(artist_words, said)
    return 0.8 * cover + 0.2 * max(0.0, match_score(heard, title, artist))


def _artist_in_query(name: str, query: str) -> bool:
    """Sanatçı adının her kelimesi söylenen sözde (yaklaşık) geçiyor mu: 'Doğu Marin' ~ 'doğum marin'."""
    have = _query_words(query)
    parts = [p for p in _normalize_text(name).split() if len(p) >= 2]
    return bool(parts and have) and all(max(_word_sim(p, h) for h in have) >= 0.75 for p in parts)


# =====================================================================
# 1. RESMİ SPOTIFY WEB API (OAUTH 2.0 PKCE) — OPSİYONEL, BAĞLIYSA %100
# =====================================================================


def _token_path(settings: Settings) -> Path:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings.data_dir / "spotify_token.json"


def _load_token(settings: Settings) -> dict[str, Any] | None:
    # Dosya Windows'un kullanıcı şifrelemesiyle (DPAPI) şifreli; eski düz JSON dosyalar da okunur
    text = secret_store.read_secret_file(_token_path(settings))
    try:
        return json.loads(text) if text else None
    except Exception:
        return None


def _save_token(settings: Settings, data: dict[str, Any]) -> None:
    secret_store.write_secret_file(_token_path(settings), json.dumps(data, ensure_ascii=False, indent=2))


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
            "album_uri": (top.get("album") or {}).get("uri", "") if t == "track" else "",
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

    async def play_entity(self, uri: str, item_type: str = "track", album: str = "") -> dict[str, Any]:
        device_id = await self._ensure_device()
        params = {"device_id": device_id} if device_id else None
        if item_type == "track" and album:
            # Şarkı tek başına gönderilirse bitince Spotify susar. Albümünden (o şarkıdan) başlatılınca
            # Spotify kendi akışıyla devam eder; albüm bitince de kendi seçtiği şarkılara geçer (otomatik oynatma).
            body: dict[str, Any] = {"context_uri": album, "offset": {"uri": uri}}
            code, data = await self._request("PUT", "/me/player/play", params=params, json_body=body)
            if code in (200, 202, 204):
                return {"ok": True, "device_id": device_id}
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
                lambda n, w=w: n == w,
                lambda n, w=w: n.startswith(w),
                lambda n, w=w: w in n,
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
        from mira.tools.web import search_text

        for q in (f"{query} open.spotify.com/{t}", f"{query} spotify"):
            for item in search_text(q, 6):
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


MIN_MATCH = 0.34  # en iyi aday bundan az benziyorsa eski yola (ilk sonuç) bırakılır


async def _candidates(api: SpotifyAPIClient, q: str, word_windows: bool = False) -> tuple[list[dict[str, Any]], dict[str, str] | None]:
    """Bir söz için aday şarkılar: düz arama + sözde geçen sanatçının şarkıları + (söze benziyorsa) iTunes adı.

    word_windows: uzun, komutla karışık cümlede (kullanıcının duyulan sözü) iki kelimelik parçalar da aranır.
    """
    words = _query_words(q)
    if not words:
        return [], None
    # Sanatçı adı sözün bir parçasında geçiyor olabilir ("rahatla doğum marin" -> "doğum marin")
    windows = [" ".join(words[i : i + 2]) for i in range(len(words) - 1)] if len(words) > 2 else []
    cleaned = " ".join(words)
    track_queries = [q] + ([cleaned] if cleaned != _normalize_text(q) else []) + (windows[:6] if word_windows else [])
    canon, *found = await asyncio.gather(
        _itunes_canonical(q),
        *(api.search_items(t, "track", 10) for t in track_queries),
        *(api.search_items(p, "artist", 5) for p in ([q] + windows)[:6]),
    )
    tracks, artist_lists = found[: len(track_queries)], found[len(track_queries) :]
    artists: list[str] = []
    for lst in artist_lists:
        for a in lst:
            name = a.get("name", "")
            if name and name not in artists and _artist_in_query(name, q):
                artists.append(name)
    # iTunes bazen alakasız şarkı döndürür ("Doğu Malin Marin" -> Lauryn Hill): yalnızca söze benziyorsa kullan
    if canon and match_score(q, canon["title"], canon["artist"]) < 0.5:
        canon = None
    extra = []
    for name in artists[:2]:
        rest = " ".join(w for w in words if max(_word_sim(w, p) for p in _normalize_text(name).split()) < 0.75)
        extra.append(f'artist:"{name}"')
        if rest:
            extra.append(f'{rest} artist:"{name}"')
    if canon:
        extra.append(f"track:{canon['title']} artist:{canon['artist']}")
    more = await asyncio.gather(*(api.search_items(x, "track", 10) for x in extra))
    return [it for batch in [*tracks, *more] for it in batch], canon


async def _best_track(api: SpotifyAPIClient, q: str, heard: str = "") -> dict[str, Any] | None:
    """Söylenene en çok benzeyen şarkı.

    heard: kullanıcının yazıya dökülmüş kendi sözü. Model adı bozabildiği için ("Doğu Marin - Bana Rastla"
    -> "Doğuma") adaylar ikisinden de toplanır ve puan çoğunlukla kullanıcının sözüne göre verilir.
    """
    heard = heard if heard and _query_words(heard) else ""
    # Model sorgusu kullanıcının sözünün aynısıysa (ya da boşsa) yalnızca söz kullanılır
    use_q = bool(_query_words(q)) and _normalize_text(q) != _normalize_text(heard)
    jobs = [_candidates(api, q)] if use_q else []
    if heard:
        jobs.append(_candidates(api, heard, word_windows=True))
    if not jobs:
        return None
    results = await asyncio.gather(*jobs)
    canons = [c for _, c in results if c]
    pool: list[dict[str, Any]] = []
    seen: set[str] = set()
    for items, _ in results:
        for it in items:
            if it.get("id") and it["id"] not in seen:
                seen.add(it["id"])
                pool.append(it)
    if not pool:
        return None

    def score(it: dict[str, Any]) -> float:
        names = " ".join(a.get("name", "") for a in (it.get("artists") or []))
        title = it.get("name", "")
        sq = match_score(q, title, names) if use_q else None
        sh = heard_score(heard, title, names) if heard else None
        if sq is not None and sh is not None:
            s = 0.7 * sh + 0.3 * sq  # model adı bozabildiği için kullanıcının sözü ağır basar
        else:
            s = sh if sh is not None else (sq or 0.0)
        # Aynı adlı şarkıda orijinal sanatçı öne geçsin ("Mevsim Sonbahar": Metro, cover değil)
        if any(_normalize_text(c["artist"]) in _normalize_text(names) for c in canons):
            s += 0.15
        return s

    scored = sorted(((score(it), i, it) for i, it in enumerate(pool)), key=lambda x: (-x[0], x[1]))
    best_score, _, best = scored[0]
    if best_score < (0.3 if heard else MIN_MATCH):
        return None
    return SpotifyAPIClient.pick([best], "track")


async def resolve_spotify_entity(
    query: str,
    item_type: str = "track",
    settings: Settings | None = None,
    heard: str = "",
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
            if item_type == "track":
                hit = await _best_track(api, q, heard)
                if hit:
                    return hit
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


# =====================================================================
# 4. SPOTIFY YEŞİLİ PLAY BUTONU ALGILAYICI + UIA YEDEK (ALT BAR HARİÇ!)
# =====================================================================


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
    heard: str = "",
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
    heard = (heard or "").strip()
    # Model kullanıcının söylediği şarkıyı "rastgele"ye çevirmiş olabilir ("bana rastla aç" -> "rastgele"):
    # duyulan sözde rastgele isteği yoksa kullanıcının kendi sözüyle ara
    if item_type == "track" and is_generic_music_request(q) and heard and _query_words(heard)             and not _GENERIC_WORDS.search(_normalize_text(heard)) and not is_generic_music_request(heard):
        q = heard
    # "random", "rastgele bir şarkı" bir şarkı adı değildir: beğenilenlerden karışık çal
    # (eskiden "Random - Furkan Soysal" adlı şarkı açılıyordu)
    if item_type == "track" and is_generic_music_request(q):
        liked = await spotify_play_liked(True, settings=settings)
        if liked.get("ok"):
            return {**liked, "mode": "spotify_liked_shuffle", "query": q}
        q = ""  # beğenilenler okunamıyorsa en azından kaldığı yerden devam etsin
    phone = PHONE_TARGET.get()
    if phone is not None:
        return await _spotify_play_on_phone(q, item_type, settings, phone, heard)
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
    entity = await resolve_spotify_entity(q, item_type=item_type, settings=settings, heard=heard)

    # 2. Resmi Spotify Web API bağlıysa doğrudan API'den çal (0 UI hack!)
    if settings is not None and entity and entity.get("type") != "search" and target_mode != "web":
        api = SpotifyAPIClient(settings)
        if api.is_connected():
            play_res = await api.play_entity(
                entity["uri"], item_type=entity.get("type", "track"), album=entity.get("album_uri", "")
            )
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


async def _spotify_play_on_phone(
    q: str, item_type: str, settings: Settings | None, phone: Any, heard: str = ""
) -> dict[str, Any]:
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
    entity = await resolve_spotify_entity(q, item_type=item_type, settings=settings, heard=heard)
    exact = entity is not None and entity.get("type") != "search"
    if connected and exact:
        res = await api.play_entity(  # type: ignore[union-attr]
            entity["uri"], item_type=entity.get("type", "track"), album=entity.get("album_uri", "")  # type: ignore[index]
        )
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
