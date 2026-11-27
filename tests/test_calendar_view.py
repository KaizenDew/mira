from __future__ import annotations

import asyncio
from datetime import date, datetime

from mira import brain as brain_mod
from mira.brain import MiraBrain, expected_data_tool, route_calendar_call, wants_calendar_view
from mira.memory import MemoryStore
from mira.tools import google
from mira.tools.calendar_view import build_view, narration_outline
from tests.test_mira import _Choice, _Chunk, _Delta, _FakeOpenAI, _FnDelta, _make_settings, _ToolCallDelta

NOW = datetime(2026, 11, 26, 14, 0)


def _ev(title, start, end, all_day=False):
    return {"event_id": title, "title": title, "start": start, "end": end, "all_day": all_day, "location": ""}


def test_week_view_groups_days_marks_state_and_conflicts():
    events = [
        _ev("Sunum", "2026-11-25T11:00:00", "2026-11-25T12:00:00"),
        _ev("Görüşme", "2026-11-25T11:30:00", "2026-11-25T12:30:00"),
        _ev("Yemek", "2026-11-26T13:30:00", "2026-11-26T14:30:00"),
        _ev("Kod", "2026-11-26T16:00:00", "2026-11-26T17:00:00"),
        _ev("Tatil", "2026-11-27", "2026-11-29", all_day=True),
        _ev("Gece", "2026-11-23T23:00:00", "2026-11-24T00:00:00"),
    ]
    view = build_view(events, date(2026, 11, 23), 7, now=NOW)
    days = view["days"]
    assert [d["weekday"] for d in days][:2] == ["Pazartesi", "Salı"] and len(days) == 7
    assert [e["title"] for e in days[0]["events"]] == ["Gece"] and days[0]["events"][0]["end"] == "24:00"
    assert days[1]["events"] == []  # gece yarısı biten etkinlik ertesi güne taşmaz
    assert all(e["conflict"] for e in days[2]["events"]) and len(view["conflicts"]) == 1
    today = {e["title"]: e for e in days[3]["events"]}
    assert days[3]["today"] and today["Yemek"]["now"] and today["Kod"]["next"] and days[2]["events"][0]["past"]
    assert [bool(d["events"]) for d in days[4:]] == [True, True, False]  # bitiş günü hariç
    outline = narration_outline(view)
    assert outline["by_day"][3]["day"] == "Perşembe 26 Kasım (bugün)"
    assert "16:00-17:00 Kod [sıradaki]" in outline["by_day"][3]["items"]


def test_calendar_questions_are_detected():
    for text in ("Bu hafta takvimimde ne var", "Takvimimi göster", "Yarın toplantım var mı?", "Bu hafta neler var"):
        assert wants_calendar_view(text), text
        assert expected_data_tool(text) == "calendar_list_events"
    for text in (
        "Yarın 15:00'e randevu ekle", "Bu haftaki etkinlikleri sil", "YouTube'da bu hafta neler var",
        "Bugün ne var görevlerimde", "Takvim nedir?",
    ):
        assert not wants_calendar_view(text), text


def test_week_range_is_fixed_to_monday():
    thursday = date(2026, 11, 26)
    assert route_calendar_call({"days": 3, "query": "x"}, "Bu hafta takvimimde ne var", thursday) == {"start_date": "2026-11-23", "days": 7}
    assert route_calendar_call({}, "Gelecek hafta neler var", thursday) == {"start_date": "2026-11-30", "days": 7}
    assert route_calendar_call({}, "Yarın ne var", thursday) == {"start_date": "2026-11-27", "days": 1}
    assert route_calendar_call({"start_date": "2026-12-10"}, "10 Aralık'ta ne var", thursday) == {"start_date": "2026-12-10"}


def test_google_calendar_urls():
    base = "https://calendar.google.com/calendar/r/"
    assert google.calendar_web_url("2026-11-23", 7) == base + "week/2026/11/23"
    assert google.calendar_web_url("2026-11-27", 1) == base + "day/2026/11/27"
    assert google.calendar_web_url("2026-12-01", 31) == base + "month/2026/12/1"
    assert wants_calendar_view("Takvimimi aç") and not wants_calendar_view("Takvim açıkla")


def _call(name, args, idx):
    return [_Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, idx, _FnDelta(name, args))]))])]


def _run(tmp_path, monkeypatch, question, rounds):
    opened: list[str] = []

    async def fake_exec(name, args, memory, settings):
        return '{"ok": true, "from": "2026-11-23", "days": 7, "events": []}'

    monkeypatch.setattr(brain_mod, "execute_tool", fake_exec)
    monkeypatch.setattr(brain_mod.web, "open_url", lambda url, platform="browser": opened.append(url) or {"ok": True})
    cfg = _make_settings(tmp_path)
    brain = MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI(rounds))

    async def nothing(*_a):
        return False

    asyncio.run(brain.chat(question, on_event=nothing, on_confirm=nothing))
    return opened


def test_calendar_question_opens_google_calendar_once(tmp_path, monkeypatch):
    done = [_Chunk([_Choice(_Delta(content="Bu hafta boş."))])]
    rounds = [
        _call("calendar_list_events", "{}", "a"),
        _call("open_url", '{"target": "https://calendar.google.com"}', "b"),
        _call("calendar_list_events", "{}", "c"),
        done,
    ]
    opened = _run(tmp_path, monkeypatch, "Bu hafta takvimimde ne var", rounds)
    assert opened == ["https://calendar.google.com/calendar/r/week/2026/11/23"]


def test_other_calendar_work_does_not_open_browser(tmp_path, monkeypatch):
    done = [_Chunk([_Choice(_Delta(content="Tamam."))])]
    assert _run(tmp_path, monkeypatch, "Bu haftaki etkinlikleri sil", [_call("calendar_list_events", "{}", "a"), done]) == []

