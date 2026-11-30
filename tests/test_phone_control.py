"""Telefonu sunucudan kontrol etme (phone_control): ses, zil, fener, pil, alarm, zamanlayıcı."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from mira import phone_control
from mira.brain import MiraBrain
from mira.memory import MemoryStore
from mira.server import create_app
from mira.tools import TOOL_SCHEMAS, needs_confirmation
from mira.tools import system as system_tools
from tests.test_mira import _Choice, _Chunk, _Delta, _FakeOpenAI, _FnDelta, _make_settings, _ToolCallDelta


def _call(name: str, args: str, idx: str):
    return [_Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, idx, _FnDelta(name, args))]))])]


def test_validate_actions_and_values():
    assert phone_control.validate({"action": "volume_up"}) == ({"action": "volume_up"}, "")
    assert phone_control.validate({"action": "volume_set", "value": "150"})[0] == {"action": "volume_set", "value": 100}
    assert phone_control.validate({"action": "volume_set", "value": 35})[0]["value"] == 35
    assert phone_control.validate({"action": "alarm", "value": "7.05"})[0]["value"] == "07:05"
    assert phone_control.validate({"action": "timer", "value": "600"})[0]["value"] == 600
    for bad in ({"action": "format_phone"}, {"action": "volume_set"}, {"action": "alarm", "value": "25:00"}, {"action": "timer", "value": 0}):
        cmd, error = phone_control.validate(bad)
        assert cmd is None and error, bad


def test_validate_settings_messages_and_text():
    assert phone_control.validate({"action": "open_settings", "value": "wifi"})[0] == {"action": "open_settings", "value": "wifi"}
    assert phone_control.validate({"action": "open_settings", "value": "uzay"})[0] is None
    cmd, _ = phone_control.validate({"action": "whatsapp", "value": " Annem | Yoldayım  geliyorum "})
    assert cmd == {"action": "whatsapp", "value": "Annem|Yoldayım geliyorum"}
    assert phone_control.validate({"action": "sms", "value": "sadece metin"})[0] is None  # kişi|mesaj değil
    assert phone_control.validate({"action": "brightness_set", "value": "60%"})[0]["value"] == 60
    assert phone_control.validate({"action": "call", "value": ""})[0] is None
    assert phone_control.validate({"action": "media_next"})[0] == {"action": "media_next"}
    assert phone_control.validate({"action": "screen_timeout", "value": "600"})[0]["value"] == 600
    assert phone_control.validate({"action": "screen_timeout", "value": "5"})[0] is None  # çok kısa
    assert phone_control.validate({"action": "brightness_auto"})[0] == {"action": "brightness_auto"}


def test_only_calls_need_approval():
    assert needs_confirmation("phone_control", "balanced", {"action": "call", "value": "Annem"})[0] is True
    assert needs_confirmation("phone_control", "balanced", {"action": "call_back"})[0] is True
    for safe in ("whatsapp", "sms", "torch_on", "media_play_pause", "find_phone"):
        assert needs_confirmation("phone_control", "balanced", {"action": safe})[0] is False, safe


def test_tool_is_known_safe_and_matches_android_actions():
    schema = next(t for t in TOOL_SCHEMAS if t["function"]["name"] == "phone_control")
    assert set(schema["function"]["parameters"]["properties"]["action"]["enum"]) == set(phone_control.ACTIONS)
    assert needs_confirmation("phone_control", "balanced", {"action": "mute"})[0] is False
    # Android tarafı her komutu tanımalı
    kotlin = Path("android/app/src/main/java/com/mira/assistant/device/DeviceActions.kt").read_text(encoding="utf-8")
    for action in phone_control.ACTIONS:
        assert f'"{action}" ->' in kotlin, action


def test_no_phone_connected_says_so():
    async def nobody(kind, payload):
        return 0

    out = asyncio.run(phone_control.PhoneControl(nobody).run({"action": "volume_up"}))
    assert out["ok"] is False and "bağlı değil" in out["error"]


def test_phone_that_never_answers_times_out():
    async def deliver(kind, payload):
        return 1

    out = asyncio.run(phone_control.PhoneControl(deliver, timeout=0.05).run({"action": "torch_on"}))
    assert out["ok"] is False and "cevap vermedi" in out["error"]


def test_pc_chat_controls_connected_phone(tmp_path: Path):
    """Bilgisayardan 'telefonun sesini kıs' -> telefona komut gider, telefonun cevabı modele döner."""
    cfg = _make_settings(tmp_path)
    fake = _FakeOpenAI(
        [
            _call("phone_control", '{"action": "volume_down"}', "p1"),
            [_Chunk([_Choice(_Delta(content="Telefonun sesi %40 oldu."))])],
        ]
    )
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=fake))
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as phone, client.websocket_connect("/ws") as pc:
            phone.send_json({"type": "hello", "client": "phone"})
            pc.send_json({"type": "hello", "client": "pc"})
            pc.send_json({"type": "chat", "text": "Telefonun sesini kıs", "speak": False})
            cmd = phone.receive_json()
            assert cmd["type"] == "phone_control" and cmd["action"] == "volume_down"
            phone.send_json({"type": "phone_control_result", "id": cmd["id"], "ok": True, "text": "Telefonun sesi %40."})
            events = []
            while True:
                ev = pc.receive_json()
                events.append(ev)
                if ev["type"] == "done":
                    break
    result = json.loads(next(e["result"] for e in events if e["type"] == "tool_result"))
    assert result == {"ok": True, "action": "volume_down", "phone_said": "Telefonun sesi %40."}
    # Telefonun cevabı modelin bir sonraki turuna gider
    tool_msgs = [m for m in fake.chat.completions.calls[1]["messages"] if m.get("role") == "tool"]
    assert "Telefonun sesi %40." in tool_msgs[-1]["content"]


def test_unknown_result_id_is_ignored():
    pc = phone_control.PhoneControl(lambda *a: asyncio.sleep(0, 1))
    assert pc.resolve({"id": "yok", "ok": True}) is False


def test_set_volume_reads_without_changing(monkeypatch):
    """Argümansız set_volume yalnızca okur; yeni pycaw'ın AudioDevice sarmalayıcısıyla da çalışır."""
    calls = []

    class Endpoint:
        def GetMasterVolumeLevelScalar(self):
            return 0.3

        def GetMute(self):
            return 0

        def SetMasterVolumeLevelScalar(self, *a):
            calls.append(("set", a))

        def SetMute(self, *a):
            calls.append(("mute", a))

    class Device:  # pycaw 2025+: Activate yok, EndpointVolume var
        EndpointVolume = Endpoint()

    vol = system_tools._endpoint_volume(Device(), None, None, None, None)
    assert vol.GetMasterVolumeLevelScalar() == 0.3 and calls == []


def test_system_status_includes_volume(monkeypatch):
    monkeypatch.setattr(system_tools.platform, "system", lambda: "Windows")
    monkeypatch.setattr(system_tools, "set_volume", lambda level=None, mute=None: {"ok": True, "volume_percent": 30, "muted": False})
    assert system_tools._volume_fields() == {"volume_percent": 30, "volume_muted": False}
    monkeypatch.setattr(system_tools, "set_volume", lambda level=None, mute=None: {"ok": False, "error": "x"})
    assert system_tools._volume_fields() == {}


def test_http_endpoint_sends_to_phone_but_refuses_calls(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    with TestClient(app) as client:
        assert client.post("/api/phone/control", json={"action": "call", "value": "Annem"}).status_code == 403
        assert client.post("/api/phone/control", json={"action": "torch_on"}).json()["ok"] is False  # telefon bağlı değil
        with client.websocket_connect("/ws") as phone:
            phone.send_json({"type": "hello", "client": "phone"})
            phone.send_json({"type": "phone_control_result", "id": "yok", "ok": True})  # sırayı garantile
            import threading

            out = {}
            t = threading.Thread(target=lambda: out.update(client.post("/api/phone/control", json={"action": "torch_on"}).json()))
            t.start()
            cmd = phone.receive_json()
            assert cmd["action"] == "torch_on"
            phone.send_json({"type": "phone_control_result", "id": cmd["id"], "ok": True, "text": "Fener açıldı."})
            t.join(5)
        assert out == {"ok": True, "action": "torch_on", "phone_said": "Fener açıldı."}
        # Başka bir siteden gelen istek reddedilir
        assert client.post("/api/phone/control", json={"action": "torch_on"}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_phone_request_for_pc_volume_goes_to_phone():
    from mira import phone_mode

    assert phone_mode.phone_equivalent("set_volume", {"level": 20}) == {"action": "volume_set", "value": "20"}
    assert phone_mode.phone_equivalent("set_volume", {"mute": True}) == {"action": "mute"}
    assert phone_mode.phone_equivalent("set_volume", {}) == {"action": "volume_get"}
    assert phone_mode.phone_equivalent("media_control", {"action": "next"}) == {"action": "media_next"}
    assert phone_mode.phone_equivalent("power_action", {"action": "lock"}) is None


def test_brain_runs_phone_control_instead_of_pc_volume(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    fake = _FakeOpenAI([_call("set_volume", '{"level": 20}', "v1"), [_Chunk([_Choice(_Delta(content="Telefonun sesi %20."))])]])
    brain = MiraBrain(cfg, MemoryStore(cfg.db_path), client=fake)
    sent = []

    async def fake_phone(args, ctx):
        sent.append(args)
        return {"ok": True, "action": args["action"], "phone_said": "Telefonun sesi %20."}

    brain.extra_tools["phone_control"] = fake_phone
    results = []

    async def on_event(ev):
        if ev["type"] == "tool_result":
            results.append(json.loads(ev["result"]))

    async def approve(*_a):
        return True

    asyncio.run(brain.chat("Sesi kıs", on_event=on_event, on_confirm=approve, client="phone"))
    assert sent == [{"action": "volume_set", "value": "20"}]
    assert results[0]["ok"] is True and "TELEFONDA" in results[0]["note"]
