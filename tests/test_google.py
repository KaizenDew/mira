from __future__ import annotations

import asyncio
import urllib.parse
from types import SimpleNamespace
from typing import Any

from mira.tools import approval_text, google, needs_confirmation


def _settings(tmp_path, cid="cid", secret="sec"):
    return SimpleNamespace(google_client_id=cid, google_client_secret=secret, port=8765, data_dir=tmp_path)


def _fake_request(monkeypatch, reply: Any = None):
    calls: list[dict[str, Any]] = []

    async def fake(settings, method, url, *, params=None, json_body=None):
        calls.append({"method": method, "url": url, "params": params, "body": json_body})
        return (reply if reply is not None else {}), None

    monkeypatch.setattr(google, "_request", fake)
    return calls


def test_auth_url_uses_narrow_scopes_pkce_and_loopback(tmp_path):
    assert google.build_auth_url(_settings(tmp_path, cid="", secret=""))["ok"] is False
    res = google.build_auth_url(_settings(tmp_path))
    q = urllib.parse.parse_qs(urllib.parse.urlparse(res["auth_url"]).query)
    assert q["redirect_uri"] == ["http://127.0.0.1:8765/api/google/callback"]
    assert q["code_challenge_method"] == ["S256"] and q["access_type"] == ["offline"]
    assert set(q["scope"][0].split()) == set(google.GOOGLE_SCOPES)
    assert "sec" not in res["auth_url"].split("client_id")[0] and "client_secret" not in q


def test_callback_rejects_unknown_state(tmp_path):
    res = asyncio.run(google.exchange_code(_settings(tmp_path), "code", "yanlis-state"))
    assert res["ok"] is False


def test_not_connected_returns_clear_error(tmp_path):
    res = asyncio.run(google.calendar_list_events(settings=_settings(tmp_path)))
    assert res["ok"] is False and "bağlı değil" in res["error"]
    assert google.google_status(_settings(tmp_path))["connected"] is False


def test_list_events_range_and_view(monkeypatch):
    calls = _fake_request(
        monkeypatch,
        {"items": [{"id": "e1", "summary": "Toplantı", "start": {"dateTime": "2026-11-27T10:00:00+03:00"}, "end": {}}]},
    )
    res = asyncio.run(google.calendar_list_events("2026-11-27", 2))
    assert res["events"][0]["event_id"] == "e1" and res["events"][0]["all_day"] is False
    p = calls[0]["params"]
    assert p["timeMin"].startswith("2026-11-27T00:00:00") and p["timeMax"].startswith("2026-11-29T00:00:00")
    assert asyncio.run(google.calendar_list_events("yarin"))["ok"] is False


def test_add_timed_and_all_day_events(monkeypatch):
    calls = _fake_request(monkeypatch)
    asyncio.run(google.calendar_add_event("A", "2026-11-27T15:00:00"))
    body = calls[0]["body"]
    assert body["start"]["dateTime"].startswith("2026-11-27T15:00:00")
    assert body["end"]["dateTime"].startswith("2026-11-27T16:00:00")  # varsayılan 60 dk
    asyncio.run(google.calendar_add_event("B", "2026-11-27"))
    assert calls[1]["body"]["end"] == {"date": "2026-11-28"}
    for bad in (("", "2026-11-27"), ("C", "cuma"), ("C", "2026-11-27T15:00:00", "2026-11-27T14:00:00")):
        assert asyncio.run(google.calendar_add_event(*bad))["ok"] is False
    assert len(calls) == 2


def test_tasks_add_list_and_ids(monkeypatch):
    calls = _fake_request(monkeypatch, {"items": [{"id": "b", "title": "B"}, {"id": "a", "title": "A", "due": "2026-11-27T00:00:00.000Z"}]})
    res = asyncio.run(google.tasks_list())
    assert [t["task_id"] for t in res["tasks"]] == ["a", "b"] and res["tasks"][0]["due"] == "2026-11-27"
    asyncio.run(google.tasks_add("Fatura", "2026-11-30"))
    assert calls[-1]["body"] == {"title": "Fatura", "due": "2026-11-30T00:00:00.000Z"}
    n = len(calls)
    assert asyncio.run(google.tasks_delete(""))["ok"] is False
    assert asyncio.run(google.calendar_delete_event(" "))["ok"] is False
    assert len(calls) == n


def test_deletes_require_confirmation():
    for name in ("calendar_delete_event", "google_tasks_delete"):
        assert needs_confirmation(name, "balanced") == (True, "")
    assert needs_confirmation("calendar_list_events", "balanced") == (False, "")


def test_health_gets_its_own_token_with_only_health_scopes(tmp_path, monkeypatch):
    sent: list[list[str]] = []

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, data):
            sent.append(data["scope"].split())
            token = f"t{len(sent)}"
            return SimpleNamespace(status_code=200, json=lambda: {"access_token": token, "expires_in": 3600})

    monkeypatch.setattr(google.httpx, "AsyncClient", _Client)
    cfg = _settings(tmp_path)
    google._save_token(cfg, {"refresh_token": "r", "access_token": "eski", "expires_at": 9e12, "scope": " ".join(google.GOOGLE_SCOPES)})

    async def run():
        general = await google._access_token(cfg)
        health = await google._access_token(cfg, health=True)
        assert (general, health) == ("t1", "t2")
        assert await google._access_token(cfg) == "t1" and await google._access_token(cfg, health=True) == "t2"

    asyncio.run(run())
    assert len(sent) == 2
    assert sent[0] and all(google.HEALTH_SCOPE_MARK not in s for s in sent[0])
    assert sent[1] and all(google.HEALTH_SCOPE_MARK in s for s in sent[1])
    assert google.google_status(cfg)["scopes"] == sorted(google.GOOGLE_SCOPES)


def test_bulk_delete_uses_one_confirmation_with_readable_text(monkeypatch):
    items = [
        {"id": "s1_a", "recurringEventId": "s1", "summary": "Nöbet", "start": {"date": "2026-11-27"}, "end": {}},
        {"id": "e2", "summary": "Diş", "start": {"dateTime": "2026-11-28T10:00:00+03:00"}, "end": {}},
    ]
    calls = _fake_request(monkeypatch, {"items": items})
    listed = asyncio.run(google.calendar_list_events("2026-11-27", 365))
    assert listed["events"][0]["series_id"] == "s1"
    text = approval_text("calendar_delete_events", '{"event_ids": ["s1", "e2", "e2"]}')
    assert "2 kayıt" in text and "TÜM SERİ" in text and "Nöbet" in text and "Diş" in text
    assert needs_confirmation("calendar_delete_events", "balanced") == (True, "")
    res = asyncio.run(google.calendar_delete_events(["s1", "e2", "e2"]))
    assert res["ok"] and res["deleted"] == 2
    assert [c["method"] for c in calls[1:]] == ["DELETE", "DELETE"]
    assert asyncio.run(google.calendar_delete_events([]))["ok"] is False

