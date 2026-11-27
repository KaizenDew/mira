"""Google Kişiler ve Drive (salt okunur). Drive'da yalnızca dosya ADI ve bilgileri görülür, içerik okunmaz."""

from __future__ import annotations

import re
from typing import Any

from mira.config import Settings
from mira.tools import google

PEOPLE_URL = "https://people.googleapis.com/v1/people/me/connections"
DRIVE_URL = "https://www.googleapis.com/drive/v3/files"
MAX_CONTACTS = 5000

_KINDS = {
    "application/vnd.google-apps.folder": "klasör",
    "application/vnd.google-apps.document": "Google Dokümanlar",
    "application/vnd.google-apps.spreadsheet": "Google E-Tablolar",
    "application/vnd.google-apps.presentation": "Google Slaytlar",
    "application/pdf": "PDF",
}


def _normalize(text: str) -> str:
    table = str.maketrans("çğıöşü", "cgiosu")
    return re.sub(r"\s+", " ", (text or "").replace("İ", "i").lower().translate(table)).strip()


def _contact_view(person: dict[str, Any]) -> dict[str, Any]:
    names = person.get("names") or []
    return {
        "name": names[0].get("displayName", "") if names else "",
        "emails": [e.get("value", "") for e in person.get("emailAddresses") or []],
        "phones": [p.get("value", "") for p in person.get("phoneNumbers") or []],
    }


async def contacts_search(query: str, settings: Settings | None = None) -> dict[str, Any]:
    """Rehberde ad, e-posta ya da telefonla arar. Rehberin tamamı modele verilmez, yalnızca eşleşenler."""
    want = _normalize(query)
    if len(want) < 2:
        return {"ok": False, "error": "Kimi aradığını söyler misin?"}
    digits = re.sub(r"\D", "", query)
    matches: list[dict[str, Any]] = []
    token, seen = "", 0
    while seen < MAX_CONTACTS:
        params = {"personFields": "names,emailAddresses,phoneNumbers", "pageSize": 1000}
        if token:
            params["pageToken"] = token
        data, err = await google._request(settings, "GET", PEOPLE_URL, params=params)
        if err:
            return err
        people = data.get("connections", [])
        seen += len(people)
        for person in people:
            view = _contact_view(person)
            text = _normalize(" ".join([view["name"], *view["emails"]]))
            by_phone = len(digits) >= 4 and any(digits in re.sub(r"\D", "", p) for p in view["phones"])
            if by_phone or all(word in text for word in want.split()):
                matches.append(view)
        token = data.get("nextPageToken", "")
        if not token or not people:
            break
    if not matches:
        return {"ok": True, "count": 0, "contacts": [], "note": f"Rehberde '{query}' ile eşleşen kimse yok."}
    return {"ok": True, "count": len(matches), "contacts": matches[:10]}


async def drive_search(query: str = "", max_results: int = 10, settings: Settings | None = None) -> dict[str, Any]:
    """Dosya adına göre arar (en son değişen önce). Sorgu boşsa son değişen dosyalar."""
    try:
        limit = max(1, min(int(max_results or 10), 25))
    except (TypeError, ValueError):
        limit = 10
    clauses = ["trashed = false"]
    for word in (query or "").split():
        safe = word.replace("\\", "\\\\").replace("'", "\\'")
        clauses.append(f"name contains '{safe}'")
    params = {
        "q": " and ".join(clauses),
        "pageSize": limit,
        "orderBy": "modifiedTime desc",
        "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
    }
    data, err = await google._request(settings, "GET", DRIVE_URL, params=params)
    if err:
        return err
    files = [
        {
            "name": f.get("name", ""),
            "kind": _KINDS.get(f.get("mimeType", ""), f.get("mimeType", "")),
            "modified": str(f.get("modifiedTime", ""))[:16].replace("T", " "),
            "url": f.get("webViewLink", ""),
        }
        for f in data.get("files", [])
    ]
    return {"ok": True, "query": query, "count": len(files), "files": files}
