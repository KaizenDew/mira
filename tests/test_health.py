from __future__ import annotations

import asyncio
from datetime import date

from mira import brain as brain_mod
from mira.brain import MiraBrain, expected_health_tool
from mira.memory import MemoryStore
from mira.tools import execute_tool, google, health
from tests.test_mira import _Choice, _Chunk, _Delta, _FakeOpenAI, _FnDelta, _make_settings, _ToolCallDelta

TODAY = date.today()
CIVIL = {"date": {"year": TODAY.year, "month": TODAY.month, "day": TODAY.day}}


def _fake(monkeypatch, route):
    calls: list[dict] = []

    async def fake(settings, method, url, *, params=None, json_body=None):
        data_type = url.split("/dataTypes/")[1].split("/")[0]
        calls.append({"method": method, "url": url, "type": data_type, "params": params, "body": json_body})
        return route(data_type)

    monkeypatch.setattr(google, "_request", fake)
    return calls


def test_health_scopes_are_read_only():
    scopes = [s for s in google.GOOGLE_SCOPES if "googlehealth" in s]
    assert len(scopes) == 3 and all(s.endswith(".readonly") for s in scopes)


def test_activity_converts_units_and_keeps_partial_data(monkeypatch):
    def route(data_type):
        if data_type == "total-calories":
            return None, {"ok": False, "error": "izin yok"}
        value = {"steps": ("steps", {"countSum": "4200"}), "distance": ("distance", {"millimetersSum": "3150000"})}[data_type]
        return {"rollupDataPoints": [{"civilStartTime": CIVIL, value[0]: value[1]}]}, None

    calls = _fake(monkeypatch, route)
    res = asyncio.run(health.health_activity(days=99))
    assert res["days"] == [{"date": TODAY.isoformat(), "steps": 4200, "distance_km": 3.15}]
    assert res["errors"] and calls[0]["method"] == "POST" and calls[0]["url"].endswith(":dailyRollUp")
    start = calls[0]["body"]["range"]["start"]["date"]
    assert (TODAY - date(start["year"], start["month"], start["day"])).days == 13  # 14 güne kırpıldı


def test_no_data_is_not_reported_as_zero(monkeypatch):
    _fake(monkeypatch, lambda t: ({}, None))
    for call in (health.health_activity(), health.health_heart(), health.health_sleep(), health.health_weight()):
        res = asyncio.run(call)
        assert res["ok"] and "yok" in res["note"]
        assert not (res.get("days") or res.get("sleeps") or res.get("records"))


def test_all_failed_returns_error(monkeypatch):
    _fake(monkeypatch, lambda t: (None, {"ok": False, "error": "bağlı değil"}))
    for call in (health.health_activity(), health.health_heart(), health.health_sleep(), health.health_weight()):
        assert asyncio.run(call)["ok"] is False


def test_sleep_heart_and_weight_parsing(monkeypatch):
    def route(data_type):
        if data_type == "sleep":
            return {"dataPoints": [{"sleep": {
                "interval": {"startTime": "2026-11-25T21:00:00Z", "endTime": "2026-11-26T04:00:00Z"},
                "summary": {"minutesAsleep": "390", "stagesSummary": [{"type": "DEEP", "minutes": "80"}]},
            }}]}, None
        if data_type == "weight":
            return {"dataPoints": [{"weight": {"weightGrams": 72450, "sampleTime": {"physicalTime": "2026-11-20T07:00:00Z"}}}]}, None
        if data_type == "heart-rate":
            return {"rollupDataPoints": [{"civilStartTime": CIVIL, "heartRate": {"beatsPerMinuteAvg": 74.4, "beatsPerMinuteMin": 55}}]}, None
        return {"dataPoints": [{"dailyRestingHeartRate": {"date": CIVIL["date"], "beatsPerMinute": "58"}}]}, None

    _fake(monkeypatch, route)
    sleep = asyncio.run(health.health_sleep())["sleeps"][0]
    assert sleep["asleep_minutes"] == 390 and sleep["stage_minutes"] == {"deep": 80}
    assert asyncio.run(health.health_weight())["records"][0]["kg"] in (72.4, 72.5)
    assert asyncio.run(health.health_heart())["days"][0] == {"date": TODAY.isoformat(), "avg_bpm": 74, "min_bpm": 55, "resting_bpm": 58}


def test_health_values_are_not_logged(tmp_path, monkeypatch):
    async def fake(days=1, settings=None):
        return {"ok": True, "days": [{"steps": 987654}]}

    monkeypatch.setattr(health, "health_activity", fake)
    cfg = _make_settings(tmp_path)
    asyncio.run(execute_tool("health_activity", {}, MemoryStore(cfg.db_path), cfg))
    assert "987654" not in (cfg.data_dir / "tool_calls.log").read_text(encoding="utf-8")


def test_health_intent_matches_only_personal_questions():
    expected = {
        "Son kilom kaç?": "health_weight", "Nabzım bu hafta nasıl?": "health_heart",
        "Dün gece kaç saat uyudum?": "health_sleep", "Bugün kaç adım attım?": "health_activity",
    }
    for text, tool in expected.items():
        assert expected_health_tool(text) == tool, text
    for text in ("Nabız nedir?", "Bunu adım adım anlat", "Ankara kaç kilometre?", "Uykum geldi"):
        assert expected_health_tool(text) is None, text


def _text(content):
    return [_Chunk([_Choice(_Delta(content=content))])]


def _tool(name):
    return [_Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, name, _FnDelta(name, "{}"))]))])]


def _chat(tmp_path, monkeypatch, rounds, question):
    ran, shown = [], []

    async def fake_exec(name, args, memory, settings):
        ran.append(name)
        return '{"ok": true, "note": "veri yok"}'

    monkeypatch.setattr(brain_mod, "execute_tool", fake_exec)
    cfg = _make_settings(tmp_path)
    brain = MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI(rounds))

    async def on_event(ev):
        if ev["type"] == "token":
            shown.append(ev["text"])

    async def on_confirm(*_a):
        return False

    answer = asyncio.run(brain.chat(question, on_event=on_event, on_confirm=on_confirm))
    return ran, "".join(shown), answer


def test_invented_numbers_are_never_shown(tmp_path, monkeypatch):
    rounds = [_text("Nabzın ortalama 72."), _text("Dinlenik 58.")]
    ran, shown, answer = _chat(tmp_path, monkeypatch, rounds, "Nabzım bu hafta nasıl?")
    assert ran == [] and "72" not in shown + answer and "58" not in shown + answer and "okuyamadım" in answer


def test_wrong_tool_is_followed_by_the_right_one(tmp_path, monkeypatch):
    rounds = [_tool("health_activity"), _text("Kilon 80."), _tool("health_weight"), _text("Kayıt yok.")]
    ran, shown, answer = _chat(tmp_path, monkeypatch, rounds, "Son kilom kaç?")
    assert ran == ["health_activity", "health_weight"] and "80" not in shown + answer and answer == "Kayıt yok."

