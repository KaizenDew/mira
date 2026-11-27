from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from mira.tools import google, youtube


def _iso(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fake(monkeypatch, route):
    calls: list[tuple[str, str, dict]] = []

    async def fake(settings, method, url, *, params=None, json_body=None):
        path = url.rsplit("/", 1)[-1]
        calls.append((method, path, params or {}))
        return route(path, params or {})

    monkeypatch.setattr(google, "_request", fake)
    return calls


def _upload(vid: str, days_ago: int):
    return {"snippet": {"title": vid, "channelTitle": "K"}, "contentDetails": {"videoId": vid, "videoPublishedAt": _iso(days_ago)}}


def test_youtube_scope_is_read_only():
    assert [s.rsplit("/", 1)[-1] for s in google.GOOGLE_SCOPES if "youtube" in s] == ["youtube.readonly"]


def test_new_videos_filters_sorts_and_ignores_empty_channels(monkeypatch):
    def route(path, params):
        if path == "subscriptions":
            return {"items": [{"snippet": {"resourceId": {"channelId": c}}} for c in ("UCa", "UCb", "UCbos")]}, None
        if params["playlistId"] == "UUbos":
            return None, {"ok": False, "status": 404, "error": "yok"}
        if params["playlistId"] == "UUa":
            return {"items": [_upload("eski", 10), _upload("dun", 1)]}, None
        return {"items": [_upload("bugun", 0)]}, None

    calls = _fake(monkeypatch, route)
    res = asyncio.run(youtube.youtube_new_videos(days=3))
    assert [v["title"] for v in res["videos"]] == ["bugun", "dun"] and "note" not in res
    assert res["videos"][0]["url"] == "https://www.youtube.com/watch?v=bugun"
    assert {m for m, _, _ in calls} == {"GET"}


def test_new_videos_reports_quota_error(monkeypatch):
    def route(path, params):
        if path == "subscriptions":
            return {"items": [{"snippet": {"resourceId": {"channelId": "UCa"}}}]}, None
        return None, {"ok": False, "status": 403, "error": "quota"}

    _fake(monkeypatch, route)
    assert asyncio.run(youtube.youtube_new_videos())["ok"] is False


def test_playlist_only_own_and_says_missing(monkeypatch):
    def route(path, params):
        if path == "playlists":
            return {"items": [{"id": "PL1", "snippet": {"title": "Ders Çalışma"}}]}, None
        return {"items": [_upload("v1", 100), {"snippet": {"title": "Deleted video"}, "contentDetails": {"videoId": "x"}}]}, None

    calls = _fake(monkeypatch, route)
    res = asyncio.run(youtube.youtube_playlist_videos("ders calisma"))
    assert res["ok"] and [v["title"] for v in res["videos"]] == ["v1"]
    n = len(calls)
    missing = asyncio.run(youtube.youtube_playlist_videos("Yemek"))
    assert missing["found"] is False and len(calls) == n + 1  # yalnızca liste adları okundu


def test_search_requires_query(monkeypatch):
    calls = _fake(monkeypatch, lambda p, q: ({"items": []}, None))
    assert asyncio.run(youtube.youtube_search(" "))["ok"] is False and calls == []
