from __future__ import annotations

import asyncio
import urllib.parse
import webbrowser
from typing import Any

import httpx
from bs4 import BeautifulSoup


def _ddg_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    try:
        from ddgs import DDGS  # paketin yeni adı
    except ImportError:  # eski kurulumlar için geriye dönük
        from duckduckgo_search import DDGS

    results: list[dict[str, str]] = []
    with DDGS() as ddgs:
        for item in ddgs.text(query, region="tr-tr", max_results=max_results) or []:
            results.append(
                {
                    "title": item.get("title", ""),
                    "url": item.get("href", ""),
                    "snippet": item.get("body", ""),
                }
            )
    return results


async def web_search(query: str, max_results: int = 5) -> dict[str, Any]:
    if not query.strip():
        return {"ok": False, "error": "Arama sorgusu boş."}
    try:
        items = await asyncio.to_thread(_ddg_search, query.strip(), max(1, min(8, int(max_results))))
        return {"ok": True, "query": query, "results": items}
    except Exception as exc:
        return {"ok": False, "error": f"Web araması başarısız: {exc}"}


async def fetch_webpage(url: str) -> dict[str, Any]:
    u = url.strip()
    if not (u.startswith("http://") or u.startswith("https://")):
        return {"ok": False, "error": "Geçerli bir http/https URL'si verin."}
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            resp = await client.get(u, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Mira/1.0"})
            resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "nav", "footer"]):
            tag.decompose()
        title = (soup.title.string or "").strip() if soup.title else ""
        text = " ".join(soup.get_text(" ", strip=True).split())
        return {"ok": True, "url": u, "title": title, "content": text[:5000]}
    except Exception as exc:
        return {"ok": False, "error": f"Sayfa okunamadı: {exc}"}


def build_url(target: str, platform: str = "browser") -> str:
    """open_url'ün açacağı adres: link aynen, YouTube araması ya da Google araması."""
    t = target.strip()
    if (platform or "").lower() == "youtube":
        return f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(t)}"
    if t.startswith(("http://", "https://")):
        return t
    return f"https://www.google.com/search?q={urllib.parse.quote_plus(t)}"


def open_url(target: str, platform: str = "browser") -> dict[str, Any]:
    from mira.tools.media import open_in_browser

    t = target.strip()
    if not t:
        return {"ok": False, "error": "Hedef boş."}

    url = build_url(t, platform)
    used = open_in_browser(url, preferred_browser="chrome")
    return {"ok": True, "opened_url": url, "browser": used}
