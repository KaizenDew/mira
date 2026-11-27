"""YouTube Data API (salt okunur): arama, aboneliklerden yeni videolar, beğenilenler, oynatma listeleri.

Google bağlantısı `google.py` ile ortaktır. İzleme geçmişi API'de yoktur.
Video açıklamaları (dışarıdan gelen uzun metin) bilerek döndürülmez.
"""

from __future__ import annotations

import asyncio
import html
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from mira.config import Settings
from mira.tools import google

BASE = "https://www.googleapis.com/youtube/v3"
MAX_CHANNELS = 150  # her kanal 1 kota birimi; günlük ücretsiz kota sınırlı


def _url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def _video(video_id: str, snippet: dict[str, Any], published: str = "") -> dict[str, Any]:
    return {
        "title": html.unescape(snippet.get("title", "")),
        "channel": snippet.get("videoOwnerChannelTitle") or snippet.get("channelTitle", ""),
        "published": (published or snippet.get("publishedAt", ""))[:16].replace("T", " "),
        "url": _url(video_id),
    }


def _limit(value: Any, default: int, top: int) -> int:
    try:
        return max(1, min(int(value or default), top))
    except (TypeError, ValueError):
        return default


async def _get(settings: Settings | None, path: str, params: dict[str, Any]) -> tuple[Any, dict[str, Any] | None]:
    return await google._request(settings, "GET", f"{BASE}/{path}", params=params)


async def _pages(
    settings: Settings | None, path: str, params: dict[str, Any], limit: int
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    items: list[dict[str, Any]] = []
    token = ""
    while len(items) < limit:
        data, err = await _get(settings, path, {**params, "maxResults": 50, **({"pageToken": token} if token else {})})
        if err:
            return items, err
        items.extend(data.get("items", []))
        token = data.get("nextPageToken", "")
        if not token:
            break
    return items[:limit], None


async def youtube_search(query: str, max_results: int = 5, settings: Settings | None = None) -> dict[str, Any]:
    query = (query or "").strip()
    if not query:
        return {"ok": False, "error": "Ne aranacağını söyler misin?"}
    data, err = await _get(
        settings, "search", {"part": "snippet", "q": query, "type": "video", "maxResults": _limit(max_results, 5, 10)}
    )
    if err:
        return err
    videos = [_video(i["id"]["videoId"], i.get("snippet", {})) for i in data.get("items", []) if i.get("id", {}).get("videoId")]
    return {"ok": True, "count": len(videos), "videos": videos}


async def youtube_new_videos(days: int = 3, max_results: int = 10, settings: Settings | None = None) -> dict[str, Any]:
    """Abone olunan kanallarda son `days` günde yüklenen videolar (en yeni önce)."""
    days = _limit(days, 3, 30)
    subs, err = await _pages(
        settings, "subscriptions", {"part": "snippet", "mine": "true", "order": "relevance"}, MAX_CHANNELS
    )
    if err:
        return err
    channels = [s["snippet"]["resourceId"]["channelId"] for s in subs if s.get("snippet", {}).get("resourceId")]
    if not channels:
        return {"ok": True, "count": 0, "videos": [], "note": "Abone olduğun kanal bulunamadı."}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    gate = asyncio.Semaphore(10)

    async def uploads(channel_id: str) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        # Her kanalın "yüklemeler" listesi kimliği: UC... -> UU...
        async with gate:
            data, one_err = await _get(
                settings, "playlistItems", {"part": "snippet,contentDetails", "playlistId": "UU" + channel_id[2:], "maxResults": 5}
            )
        return ([] if one_err else data.get("items", [])), one_err

    replies = await asyncio.gather(*[uploads(c) for c in channels])
    # Videosu olmayan kanal 404 döner; kota ya da yetki hatası ise bildirilir
    errors = [e for _, e in replies if e and e.get("status") != 404]
    found = []
    for items, _ in replies:
        for item in items:
            details = item.get("contentDetails", {})
            published = details.get("videoPublishedAt", "")
            if details.get("videoId") and published >= cutoff:
                found.append((published, _video(details["videoId"], item.get("snippet", {}), published)))
    if errors and not found:
        return errors[0]
    found.sort(key=lambda pair: pair[0], reverse=True)
    videos = [v for _, v in found[: _limit(max_results, 10, 25)]]
    result: dict[str, Any] = {
        "ok": True, "days": days, "channels_checked": len(channels), "total_new": len(found),
        "count": len(videos), "videos": videos,
    }
    if errors:
        result["note"] = f"{len(errors)} kanal okunamadı: {errors[0].get('error', '')}"
    return result


async def youtube_liked(max_results: int = 10, settings: Settings | None = None) -> dict[str, Any]:
    data, err = await _get(
        settings, "videos", {"part": "snippet", "myRating": "like", "maxResults": _limit(max_results, 10, 50)}
    )
    if err:
        return err
    videos = [_video(i["id"], i.get("snippet", {})) for i in data.get("items", [])]
    return {"ok": True, "count": len(videos), "videos": videos}


def _normalize(text: str) -> str:
    table = str.maketrans("çğıöşü", "cgiosu")
    return re.sub(r"[^\w]+", "", (text or "").replace("İ", "i").lower().translate(table))


async def _my_playlists(settings: Settings | None) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    return await _pages(settings, "playlists", {"part": "snippet,contentDetails", "mine": "true"}, 200)


async def youtube_my_playlists(settings: Settings | None = None) -> dict[str, Any]:
    items, err = await _my_playlists(settings)
    if err:
        return err
    playlists = [
        {"name": p["snippet"].get("title", ""), "video_count": p.get("contentDetails", {}).get("itemCount", 0)} for p in items
    ]
    return {"ok": True, "count": len(playlists), "playlists": playlists}


async def youtube_playlist_videos(name: str, max_results: int = 10, settings: Settings | None = None) -> dict[str, Any]:
    """Kullanıcının KENDİ oynatma listesindeki videolar; liste yoksa 'yok' der."""
    want = _normalize(name)
    if not want:
        return {"ok": False, "error": "Hangi listenin olduğunu söyler misin?"}
    items, err = await _my_playlists(settings)
    if err:
        return err
    names = [(p, _normalize(p["snippet"].get("title", ""))) for p in items]
    match = next((p for p, n in names if n == want), None) or next((p for p, n in names if want in n), None)
    if not match:
        return {
            "ok": False,
            "found": False,
            "error": f"YouTube hesabında '{name}' adında bir listen yok.",
            "your_playlists": [p["snippet"].get("title", "") for p in items][:30],
        }
    data, err = await _get(
        settings, "playlistItems",
        {"part": "snippet,contentDetails", "playlistId": match["id"], "maxResults": _limit(max_results, 10, 50)},
    )
    if err:
        return err
    videos = [
        _video(i["contentDetails"]["videoId"], i.get("snippet", {}), i["contentDetails"].get("videoPublishedAt", ""))
        for i in data.get("items", [])
        if i.get("contentDetails", {}).get("videoPublishedAt")  # silinmiş/gizli videolarda tarih yoktur
    ]
    return {"ok": True, "playlist": match["snippet"].get("title", ""), "count": len(videos), "videos": videos}
