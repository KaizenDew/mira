"""Telefondan gelen istekler bilgisayarda bir şey açmaz; açılacak şey telefona gider."""

from __future__ import annotations

import asyncio
import json

from mira import brain as brain_mod
from mira import phone_mode
from mira.brain import MiraBrain
from mira.memory import MemoryStore
from mira.tools import spotify
from tests.test_mira import _Choice, _Chunk, _Delta, _FakeOpenAI, _FnDelta, _make_settings, _ToolCallDelta

DONE = [_Chunk([_Choice(_Delta(content="Tamam."))])]


def _call(name, args, idx):
    return [_Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, idx, _FnDelta(name, args))]))])]


def _run(tmp_path, monkeypatch, question, rounds, client="phone", tool_result='{"ok": true}'):
    """Döner: (bilgisayarda çalışan araçlar, bilgisayarda açılan adresler, telefona giden olaylar, araç sonuçları)"""
    executed: list[str] = []
    opened_on_pc: list[str] = []
    phone_events: list[dict] = []
    results: dict[str, dict] = {}

    async def fake_exec(name, args, memory, settings):
        executed.append(name)
        return tool_result if name != "calendar_list_events" else '{"ok": true, "from": "2026-11-23", "days": 7, "events": []}'

    async def fake_youtube(query):
        return "https://www.youtube.com/watch?v=abcdefghijk"

    monkeypatch.setattr(brain_mod, "execute_tool", fake_exec)
    monkeypatch.setattr(brain_mod.web, "open_url", lambda url, platform="browser": opened_on_pc.append(url) or {"ok": True})
    monkeypatch.setattr(brain_mod.media, "resolve_youtube_url", fake_youtube)
    cfg = _make_settings(tmp_path)
    brain = MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI(rounds))

    async def on_event(ev):
        if ev.get("type", "").startswith("phone_"):
            phone_events.append(ev)
        if ev.get("type") == "tool_result":
            results[ev["name"]] = json.loads(ev["result"])

    async def approve(*_a):
        return True

    asyncio.run(brain.chat(question, on_event=on_event, on_confirm=approve, client=client))
    return executed, opened_on_pc, phone_events, results


def test_pc_mentions_are_detected():
    for text in ("Bilgisayarda Chrome'u aç", "PC'de müziği aç", "laptopta youtube aç", "ekranıma bak", "Masaüstündeki dosyayı aç"):
        assert phone_mode.wants_pc(text), text
    for text in ("Takvimimde ne var", "Spotify'dan şarkı aç", "Tarkan aç", "Chrome'u aç"):
        assert not phone_mode.wants_pc(text), text


def test_calendar_from_phone_opens_on_phone(tmp_path, monkeypatch):
    executed, opened, events, results = _run(
        tmp_path, monkeypatch, "Bu hafta takvimimde ne var", [_call("calendar_list_events", "{}", "a"), DONE]
    )
    assert executed == ["calendar_list_events"]
    assert opened == []  # bilgisayarda açılmaz
    assert events == [{"type": "phone_open_calendar", "date": "2026-11-23", "days": 7}]
    assert results["calendar_list_events"]["shown"] == "phone"


def test_calendar_from_desktop_still_opens(tmp_path, monkeypatch):
    _, opened, _, _ = _run(
        tmp_path, monkeypatch, "Bu hafta takvimimde ne var", [_call("calendar_list_events", "{}", "a"), DONE], client=""
    )
    assert opened == ["https://calendar.google.com/calendar/r/week/2026/11/23"]


def test_links_and_youtube_open_on_phone(tmp_path, monkeypatch):
    rounds = [
        _call("open_url", '{"target": "https://example.com/a"}', "a"),
        _call("play_music", '{"query": "tarkan", "platform": "youtube"}', "b"),
        DONE,
    ]
    executed, opened, events, results = _run(tmp_path, monkeypatch, "Şu linki aç sonra YouTube'da Tarkan aç", rounds)
    assert executed == [] and opened == []
    assert [e["url"] for e in events] == ["https://example.com/a", "https://www.youtube.com/watch?v=abcdefghijk"]
    assert results["open_url"]["opened_on"] == "phone"


def test_app_request_goes_to_phone(tmp_path, monkeypatch):
    executed, _, events, _ = _run(tmp_path, monkeypatch, "WhatsApp'ı aç", [_call("open_app", '{"app_name": "WhatsApp"}', "a"), DONE])
    assert executed == [] and events == [{"type": "phone_open_app", "name": "WhatsApp"}]


def test_pc_actions_are_not_run_from_phone(tmp_path, monkeypatch):
    rounds = [_call("set_volume", '{"level": 20}', "a"), _call("split_screen", "{}", "b"), DONE]
    executed, _, _, results = _run(tmp_path, monkeypatch, "Sesi kıs ve ekranı böl", rounds)
    # "ekranı" bilgisayarı ima eder: bu cümlede bilgisayar istendi sayılır
    assert executed == ["set_volume", "split_screen"]
    executed, _, _, results = _run(tmp_path, monkeypatch, "Sesi kıs", [_call("set_volume", '{"level": 20}', "c"), DONE])
    assert executed == [] and results["set_volume"]["reason"] == "phone_request"


def test_saying_computer_runs_on_pc(tmp_path, monkeypatch):
    executed, _, events, _ = _run(
        tmp_path, monkeypatch, "Bilgisayarda WhatsApp'ı aç", [_call("open_app", '{"app_name": "WhatsApp"}', "a"), DONE]
    )
    assert executed == ["open_app"] and events == []


def test_spotify_targets_phone_only_for_phone_requests(tmp_path, monkeypatch):
    seen: list[object] = []

    async def fake_exec(name, args, memory, settings):
        seen.append(spotify.PHONE_TARGET.get())
        return '{"ok": true}'

    monkeypatch.setattr(brain_mod, "execute_tool", fake_exec)
    cfg = _make_settings(tmp_path)

    async def nothing(*_a):
        return False

    for client in ("phone", ""):
        brain = MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([_call("spotify_play", '{"query": "tarkan"}', "a"), DONE]))
        asyncio.run(brain.chat("Spotify'dan Tarkan aç", on_event=nothing, on_confirm=nothing, client=client))
    assert seen[0] is not None and seen[1] is None
    assert spotify.PHONE_TARGET.get() is None  # istek bitince sıfırlanır


def test_spotify_phone_device_is_preferred(monkeypatch, tmp_path):
    cfg = _make_settings(tmp_path)
    api = spotify.SpotifyAPIClient(cfg)
    devices = [
        {"id": "pc", "type": "Computer", "is_active": True},
        {"id": "tel", "type": "Smartphone", "is_active": False},
    ]

    async def get_devices():
        return devices

    monkeypatch.setattr(api, "get_devices", get_devices)
    opened: list[str] = []

    async def open_on_phone(uri):
        opened.append(uri)

    token = spotify.PHONE_TARGET.set(open_on_phone)
    try:
        assert asyncio.run(api._ensure_device()) == "tel"
    finally:
        spotify.PHONE_TARGET.reset(token)
    assert opened == []
    assert asyncio.run(api._ensure_device()) == "pc"  # bilgisayardan istenince eskisi gibi


def test_info_questions_open_the_app_on_phone(tmp_path, monkeypatch):
    rounds = [
        _call("gmail_search", '{"query": "is:unread"}', "a"),
        _call("gmail_read", '{"message_id": "x"}', "b"),
        _call("youtube_new_videos", "{}", "c"),
        _call("google_tasks_list", "{}", "d"),
        DONE,
    ]
    _, opened, events, _ = _run(tmp_path, monkeypatch, "Okunmamış maillerim ve görevlerim neler", rounds)
    assert opened == []
    assert [e.get("url") or e.get("names")[0] for e in events] == [
        "https://mail.google.com/mail/",  # iki mail aracı: Gmail bir kere açılır
        "https://www.youtube.com/feed/subscriptions",
        "Tasks",
    ]
    assert all(e["quiet"] for e in events)


def test_info_questions_from_desktop_open_nothing(tmp_path, monkeypatch):
    _, opened, events, _ = _run(tmp_path, monkeypatch, "Maillerim", [_call("gmail_search", "{}", "a"), DONE], client="")
    assert opened == [] and events == []


def test_failed_tool_opens_nothing(tmp_path, monkeypatch):
    _, _, events, _ = _run(
        tmp_path, monkeypatch, "Maillerim", [_call("gmail_search", "{}", "a"), DONE], tool_result='{"ok": false, "error": "bağlı değil"}'
    )
    assert events == []
