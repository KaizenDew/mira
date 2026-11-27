from __future__ import annotations

import asyncio
from typing import Any

from mira.config import Settings
from mira.tools import spotify
from mira.tools.spotify import SPOTIFY_SCOPES, SpotifyAPIClient

PLS = [
    {"name": "Spor", "id": "p1", "uri": "spotify:playlist:p1"},
    {"name": "Lo-fi Çalışma", "id": "p2", "uri": "spotify:playlist:p2"},
    {"name": "Yol Şarkıları", "id": "p3", "uri": "spotify:playlist:p3"},
]


def test_scopes_include_library_and_playlist_write():
    for sc in ("user-library-modify", "playlist-modify-private", "playlist-modify-public"):
        assert sc in SPOTIFY_SCOPES.split()


def test_match_playlist_only_own_lists():
    m = SpotifyAPIClient.match_playlist
    assert m(PLS, "spor")["id"] == "p1"
    assert m(PLS, "Spor listem")["id"] == "p1"
    assert m(PLS, "lofi calisma")["id"] == "p2"  # Türkçe/ascii farkı
    assert m(PLS, "yol")["id"] == "p3"
    assert m(PLS, "Rock Klasikleri") is None
    assert m([{"name": "A", "id": "x"}], "rock klasikleri") is None  # kısa ad yanlış eşleşmesin
    assert m(PLS, "") is None


class _FakeAPI(SpotifyAPIClient):
    def __init__(self) -> None:
        self.played: list[dict[str, Any]] = []
        self.added: list[tuple[str, list[str]]] = []

    def is_connected(self) -> bool:
        return True

    async def my_playlists(self):
        return PLS

    async def play_context_or_uris(self, **kw):
        self.played.append(kw)
        return {"ok": True}

    async def add_to_playlist(self, playlist_id, uris):
        self.added.append((playlist_id, uris))
        return {"ok": True}

    async def now_playing(self):
        return {"ok": True, "playing": True, "uri": "spotify:track:abc", "title": "T", "artist": "A"}


def _patch(monkeypatch, api):
    monkeypatch.setattr(spotify, "SpotifyAPIClient", lambda settings: api)


def test_missing_playlist_says_no_and_plays_nothing(monkeypatch):
    api = _FakeAPI()
    _patch(monkeypatch, api)
    res = asyncio.run(spotify.spotify_play_my_playlist("Rock Klasikleri", settings=object()))
    assert res["ok"] is False and res["found"] is False
    assert "Spor" in res["your_playlists"]
    assert api.played == []


def test_existing_playlist_plays_context(monkeypatch):
    api = _FakeAPI()
    _patch(monkeypatch, api)
    res = asyncio.run(spotify.spotify_play_my_playlist("spor", shuffle=True, settings=object()))
    assert res["ok"] is True
    assert api.played == [{"context_uri": "spotify:playlist:p1", "shuffle": True}]


def test_add_current_track_to_missing_playlist_does_nothing(monkeypatch):
    api = _FakeAPI()
    _patch(monkeypatch, api)
    res = asyncio.run(spotify.spotify_add_to_playlist("Yok Böyle Liste", settings=object()))
    assert res["ok"] is False and api.added == []
    res = asyncio.run(spotify.spotify_add_to_playlist("spor", settings=object()))
    assert res["ok"] is True and api.added == [("p1", ["spotify:track:abc"])]


class _NthAPI(_FakeAPI):
    def __init__(self, context_uri: str = "spotify:playlist:p1") -> None:
        super().__init__()
        self.context_uri = context_uri
        self.jumped: list[tuple[str, int]] = []

    async def now_playing(self):
        return {"ok": True, "playing": True, "uri": "spotify:track:abc", "context_uri": self.context_uri}

    async def context_track(self, context_uri, position):
        return {"title": f"Sarki{position + 1}", "artist": "X"} if position < 3 else None

    async def play_context_at(self, context_uri, position):
        self.jumped.append((context_uri, position))
        return {"ok": True}


def test_play_nth_from_current_list(monkeypatch):
    api = _NthAPI()
    _patch(monkeypatch, api)
    res = asyncio.run(spotify.spotify_play_nth(2, settings=object()))
    assert res["ok"] is True and res["title"] == "Sarki2"
    assert api.jumped == [("spotify:playlist:p1", 1)]


def test_play_nth_named_list_and_errors(monkeypatch):
    api = _NthAPI()
    _patch(monkeypatch, api)
    assert asyncio.run(spotify.spotify_play_nth(3, "lofi", settings=object()))["ok"] is True
    assert api.jumped[-1] == ("spotify:playlist:p2", 2)
    assert asyncio.run(spotify.spotify_play_nth(9, "spor", settings=object()))["ok"] is True  # okunamasa da çalmayı dener
    missing = asyncio.run(spotify.spotify_play_nth(1, "Olmayan Liste", settings=object()))
    assert missing["found"] is False and len(api.jumped) == 2  # yeni bir şey çalınmadı
    assert asyncio.run(spotify.spotify_play_nth(0, settings=object()))["ok"] is False


def test_play_nth_without_list_context(monkeypatch):
    api = _NthAPI(context_uri="")
    _patch(monkeypatch, api)
    res = asyncio.run(spotify.spotify_play_nth(2, settings=object()))
    assert res["ok"] is False and api.jumped == []


def test_play_nth_respects_known_total(monkeypatch):
    class _Sized(_NthAPI):
        async def my_playlists(self):
            return [{"name": "Kisa", "id": "k", "uri": "spotify:playlist:k", "items": {"total": 4}}]

    api = _Sized()
    _patch(monkeypatch, api)
    assert asyncio.run(spotify.spotify_play_nth(5, "kisa", settings=object()))["ok"] is False
    assert api.jumped == []
    assert asyncio.run(spotify.spotify_play_nth(4, "kisa", settings=object()))["ok"] is True


class _LikedAPI(_FakeAPI):
    def __init__(self, n: int) -> None:
        super().__init__()
        self.n = n

    async def liked_tracks(self, limit: int = 500):
        return [{"uri": f"spotify:track:{i:022d}"} for i in range(self.n)][:limit]


def _played_uris(api):
    return api.played[-1]["uris"]


def test_liked_over_100_samples_and_is_honest(monkeypatch):
    api = _LikedAPI(128)
    _patch(monkeypatch, api)
    res = asyncio.run(spotify.spotify_play_liked(settings=object()))
    assert res["ok"] and res["total_liked"] == 128 and res["playing"] == 100
    assert _played_uris(api) == [f"spotify:track:{i:022d}" for i in range(100)]  # sıralı: en yeni 100
    assert "128" in res["note"]
    res = asyncio.run(spotify.spotify_play_liked(shuffle=True, settings=object()))
    got = _played_uris(api)
    assert len(got) == 100 and len(set(got)) == 100  # tekrarsız rastgele örnek


def test_liked_under_100_plays_all(monkeypatch):
    api = _LikedAPI(40)
    _patch(monkeypatch, api)
    res = asyncio.run(spotify.spotify_play_liked(shuffle=True, settings=object()))
    assert res["playing"] == 40 and sorted(_played_uris(api)) == sorted(f"spotify:track:{i:022d}" for i in range(40))


class _EditAPI(_NthAPI):
    def __init__(self) -> None:
        super().__init__()
        self.removed: list[tuple[str, list[str]]] = []
        self.created: list[str] = []

    async def remove_from_playlist(self, playlist_id, uris):
        self.removed.append((playlist_id, uris))
        return {"ok": True}

    async def create_playlist(self, name, description="", public=False):
        self.created.append(name)
        return {"ok": True, "id": "new1", "uri": "spotify:playlist:new1", "name": name}


def test_remove_only_from_existing_list(monkeypatch):
    api = _EditAPI()
    _patch(monkeypatch, api)
    assert asyncio.run(spotify.spotify_remove_from_playlist("Olmayan", settings=object()))["found"] is False
    assert api.removed == []
    assert asyncio.run(spotify.spotify_remove_from_playlist("spor", settings=object()))["ok"] is True
    assert api.removed == [("p1", ["spotify:track:abc"])]


def test_create_playlist_rules(monkeypatch):
    api = _EditAPI()
    _patch(monkeypatch, api)
    assert asyncio.run(spotify.spotify_create_playlist("", settings=object()))["ok"] is False
    dup = asyncio.run(spotify.spotify_create_playlist("SPOR", settings=object()))  # zaten var (büyük/küçük harf fark etmez)
    assert dup["ok"] is False and dup["exists"] is True and api.created == []
    res = asyncio.run(spotify.spotify_create_playlist("Yeni Liste", add_current=True, settings=object()))
    assert res["ok"] and api.created == ["Yeni Liste"] and api.added == [("new1", ["spotify:track:abc"])]
