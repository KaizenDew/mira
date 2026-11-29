from __future__ import annotations

import asyncio

from mira.tools import gdrive, google


def _fake(monkeypatch, pages):
    calls: list[tuple[str, str, dict]] = []
    queue = list(pages)

    async def fake(settings, method, url, *, params=None, json_body=None):
        calls.append((method, url, dict(params or {})))
        return queue.pop(0), None

    monkeypatch.setattr(google, "_request", fake)
    return calls


def _person(name, email="", phone=""):
    return {
        "names": [{"displayName": name}],
        "emailAddresses": [{"value": email}] if email else [],
        "phoneNumbers": [{"value": phone}] if phone else [],
    }


def test_scopes_are_read_only():
    names = [s.rsplit("/", 1)[-1] for s in google.GOOGLE_SCOPES if "contacts" in s or "drive" in s]
    # drive.file: yalnızca Mira'nın kendi yedek dosyaları (Drive'ın geri kalanı salt okunur)
    assert names == ["contacts.readonly", "drive.metadata.readonly", "drive.file"]


def test_contacts_search_pages_and_returns_only_matches(monkeypatch):
    pages = [
        {"connections": [_person("Ayşe Yılmaz", "ayse@example.com"), _person("Mehmet")], "nextPageToken": "n"},
        {"connections": [_person("Işıl Demir", phone="+90 532 111 22 33")]},
    ]
    calls = _fake(monkeypatch, pages)
    res = asyncio.run(gdrive.contacts_search("ayse yilmaz"))
    assert [c["name"] for c in res["contacts"]] == ["Ayşe Yılmaz"] and len(calls) == 2
    _fake(monkeypatch, pages)
    assert asyncio.run(gdrive.contacts_search("532 111"))["contacts"][0]["name"] == "Işıl Demir"
    _fake(monkeypatch, pages)
    assert asyncio.run(gdrive.contacts_search("Zeynep"))["count"] == 0


def test_contacts_search_needs_query(monkeypatch):
    calls = _fake(monkeypatch, [])
    assert asyncio.run(gdrive.contacts_search(" "))["ok"] is False and calls == []


def test_drive_search_escapes_query_and_excludes_trash(monkeypatch):
    file = {"name": "Rapor", "mimeType": "application/pdf", "modifiedTime": "2026-11-01T10:20:00Z", "webViewLink": "u"}
    calls = _fake(monkeypatch, [{"files": [file]}])
    res = asyncio.run(gdrive.drive_search("Ali'nin rapor"))
    assert calls[0][0] == "GET"
    assert calls[0][2]["q"] == "trashed = false and name contains 'Ali\\'nin' and name contains 'rapor'"
    assert res["files"][0] == {"name": "Rapor", "kind": "PDF", "modified": "2026-11-01 10:20", "url": "u"}
