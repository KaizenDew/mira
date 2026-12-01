"""WebSocket sohbet akışı: onay penceresi, zaman aşımı, iptal ve bağlantı başına durum."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mira import server as server_mod
from mira.memory import MemoryStore
from mira.server import ConnectionHub, create_app
from tests.test_mira import _make_settings

ORIGIN = {"origin": "http://127.0.0.1:8765"}


class _ScriptedBrain:
    """Gerçek model yerine: istenen davranışı `script` fonksiyonuyla oynar."""

    def __init__(self, script) -> None:
        self.script = script
        self.sessions: list[dict[str, Any]] = []
        self.events: list[str] = []

    async def chat(self, text, on_event, on_confirm, thinking=None, client=None, session=None):
        self.sessions.append(session)
        return await self.script(self, text, on_event, on_confirm)


def _app(tmp_path: Path, brain) -> Any:
    cfg = _make_settings(tmp_path)
    return create_app(settings=cfg, brain_override=brain)


def _recv_until(ws, kind: str, limit: int = 20) -> list[dict[str, Any]]:
    seen = []
    for _ in range(limit):
        msg = ws.receive_json()
        seen.append(msg)
        if msg.get("type") == kind:
            return seen
    raise AssertionError(f"{kind} gelmedi: {seen}")


async def _ask_approval(brain, text, on_event, on_confirm):
    approved = await on_confirm("call_1", "run_powershell", '{"command": "dir"}')
    brain.events.append(f"approved={approved}")
    await on_event({"type": "token", "text": "ok"})
    return "ok"


@pytest.mark.parametrize("answer", [True, False])
def test_approval_answer_reaches_the_brain(tmp_path, answer):
    brain = _ScriptedBrain(_ask_approval)
    with TestClient(_app(tmp_path, brain)) as client, client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "chat", "text": "klasörü listele", "speak": False})
        req = ws.receive_json()
        assert req == {"type": "approval_request", "id": "call_1", "name": "run_powershell", "arguments": '{"command": "dir"}'}
        ws.send_json({"type": "approval_response", "id": "call_1", "approved": answer})
        msgs = _recv_until(ws, "done")
    assert brain.events == [f"approved={answer}"]
    assert {"type": "token", "text": "ok"} in msgs


def test_unanswered_approval_times_out_as_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(server_mod, "APPROVAL_TIMEOUT_SECONDS", 0.05)
    brain = _ScriptedBrain(_ask_approval)
    with TestClient(_app(tmp_path, brain)) as client, client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "chat", "text": "x", "speak": False})
        msgs = _recv_until(ws, "done")
    kinds = [m["type"] for m in msgs]
    assert kinds.index("approval_request") < kinds.index("approval_timeout") < kinds.index("done")
    assert brain.events == ["approved=False"]


def test_answer_for_unknown_approval_is_ignored(tmp_path):
    async def quick(brain, text, on_event, on_confirm):
        return ""

    with TestClient(_app(tmp_path, _ScriptedBrain(quick))) as client, client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "approval_response", "id": "yok", "approved": True})  # çökmemeli
        ws.send_json({"type": "chat", "text": "merhaba", "speak": False})
        assert ws.receive_json() == {"type": "done"}


def test_new_message_cancels_the_running_turn(tmp_path):
    async def slow_then_fast(brain, text, on_event, on_confirm):
        if text == "uzun":
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                brain.events.append("cancelled")
                raise
        await on_event({"type": "token", "text": text})
        return text

    brain = _ScriptedBrain(slow_then_fast)
    with TestClient(_app(tmp_path, brain)) as client, client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "chat", "text": "uzun", "speak": False})
        ws.send_json({"type": "chat", "text": "kısa", "speak": False})
        msgs = _recv_until(ws, "done")
    assert {"type": "cancelled"} in msgs
    assert {"type": "token", "text": "kısa"} in msgs
    assert brain.events == ["cancelled"]


def test_cancel_message_stops_the_turn(tmp_path):
    async def slow(brain, text, on_event, on_confirm):
        await asyncio.sleep(30)

    with TestClient(_app(tmp_path, _ScriptedBrain(slow))) as client, client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "chat", "text": "uzun", "speak": False})
        ws.send_json({"type": "cancel"})
        assert ws.receive_json() == {"type": "cancelled"}


def test_brain_error_is_reported_not_crashing(tmp_path):
    async def boom(brain, text, on_event, on_confirm):
        raise RuntimeError("model düştü")

    with TestClient(_app(tmp_path, _ScriptedBrain(boom))) as client, client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "chat", "text": "x", "speak": False})
        msg = ws.receive_json()
        assert msg["type"] == "error" and "model düştü" in msg["message"]
        ws.send_json({"type": "chat", "text": "y", "speak": False})  # bağlantı hâlâ çalışır
        assert ws.receive_json()["type"] == "error"


def test_empty_messages_are_ignored(tmp_path):
    async def echo(brain, text, on_event, on_confirm):
        await on_event({"type": "token", "text": text})

    brain = _ScriptedBrain(echo)
    with TestClient(_app(tmp_path, brain)) as client, client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "chat", "text": "   "})
        ws.send_json({"type": "chat", "text": "selam", "speak": False})
        assert ws.receive_json() == {"type": "token", "text": "selam"}
    assert len(brain.sessions) == 1


def test_each_connection_gets_its_own_session(tmp_path):
    async def remember(brain, text, on_event, on_confirm):
        return ""

    brain = _ScriptedBrain(remember)
    with TestClient(_app(tmp_path, brain)) as client:
        with client.websocket_connect("/ws", headers=ORIGIN) as pc:
            for text in ("a", "b"):
                pc.send_json({"type": "chat", "text": text, "speak": False})
                assert pc.receive_json() == {"type": "done"}
        with client.websocket_connect("/ws", headers=ORIGIN) as phone:
            phone.send_json({"type": "chat", "text": "c", "speak": False, "client": "phone"})
            assert phone.receive_json() == {"type": "done"}
    first, second, third = brain.sessions
    assert isinstance(first, dict) and first is second  # aynı bağlantı: aynı durum
    assert third is not first  # başka bağlantı: ayrı durum


def test_spoken_turn_sends_audio_and_survives_tts_errors(tmp_path, monkeypatch):
    async def talk(brain, text, on_event, on_confirm):
        # SentenceBuffer kısa cümleleri birleştirir (en az 80 karakter); iki ayrı parça için uzun cümleler
        await on_event({"type": "token", "text": "Birinci cümle bilerek uzun tutuldu ki ses tamponu onu tek başına seslendirmeye göndersin. "})
        await on_event({"type": "token", "text": "İkinci cümle de aynı şekilde uzun yazıldı ve ilk cümlenin hatasından hiç etkilenmemeli. "})

    calls: list[str] = []

    async def fake_tts(sentence, *a, **k):
        calls.append(sentence)
        if len(calls) == 1:
            raise RuntimeError("ses servisi yok")
        return "QUJD", "audio/mpeg"

    monkeypatch.setattr(server_mod, "synthesize_speech_b64", fake_tts)
    with TestClient(_app(tmp_path, _ScriptedBrain(talk))) as client, client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_json({"type": "chat", "text": "konuş", "speak": True})
        msgs = _recv_until(ws, "done")
    audio = [m for m in msgs if m["type"] == "audio_chunk"]
    assert len(calls) == 2 and len(audio) == 1  # ilk cümlenin hatası ikinciyi engellemez


def test_hud_state_is_clamped(tmp_path):
    async def noop(brain, text, on_event, on_confirm):
        return ""

    with TestClient(_app(tmp_path, _ScriptedBrain(noop))) as client:
        with client.websocket_connect("/ws", headers=ORIGIN) as ws:
            ws.send_json({"type": "hud", "phase": "hacked", "level": 9, "text": "x" * 1000})
            ws.send_json({"type": "chat", "text": "senkron", "speak": False})
            ws.receive_json()
            state = client.get("/api/hud").json()
    assert state["phase"] == "idle" and state["level"] == 1.0 and len(state["text"]) == 300


def test_hub_broadcast_counts_and_drops_dead_clients():
    class _Ws:
        def __init__(self, ok: bool) -> None:
            self.ok = ok
            self.sent: list[dict] = []

        async def send_json(self, payload):
            if not self.ok:
                raise RuntimeError("kapandı")
            self.sent.append(payload)

    hub = ConnectionHub()
    alive, dead = _Ws(True), _Ws(False)
    hub.clients |= {alive, dead}
    assert asyncio.run(hub.broadcast({"type": "x"})) == 1
    assert hub.clients == {alive} and alive.sent == [{"type": "x"}]
    assert asyncio.run(ConnectionHub().broadcast({"type": "x"})) == 0


def test_tts_endpoint_rejects_missing_audio(tmp_path, monkeypatch):
    async def no_audio(*a, **k):
        return b"", "audio/mpeg"

    async def noop(brain, text, on_event, on_confirm):
        return ""

    monkeypatch.setattr(server_mod, "synthesize_speech_audio", no_audio)
    with TestClient(_app(tmp_path, _ScriptedBrain(noop))) as client:
        assert client.post("/api/tts", json={"text": "merhaba"}, headers=ORIGIN).status_code == 400


def test_memory_store_is_shared_with_brain(tmp_path):
    """create_app hafızayı app.state üzerinden de verir (tepsi ve testler kullanır)."""

    async def noop(brain, text, on_event, on_confirm):
        return ""

    app = _app(tmp_path, _ScriptedBrain(noop))
    assert isinstance(app.state.memory, MemoryStore)


@pytest.mark.parametrize("bad", ["{bozuk json", "[1, 2]", '"metin"', "null"])
def test_malformed_message_does_not_drop_the_connection(tmp_path, bad):
    async def quick(brain, text, on_event, on_confirm):
        await on_event({"type": "token", "text": "hâlâ buradayım"})
        return "ok"

    brain = _ScriptedBrain(quick)
    with TestClient(_app(tmp_path, brain)) as client, client.websocket_connect("/ws", headers=ORIGIN) as ws:
        ws.send_text(bad)
        err = ws.receive_json()
        assert err["type"] == "error" and "JSON" in err["message"]
        ws.send_json({"type": "chat", "text": "merhaba", "speak": False})
        msgs = _recv_until(ws, "done")
    assert {"type": "token", "text": "hâlâ buradayım"} in msgs


def test_phone_command_goes_only_to_the_most_recent_phone():
    # İki telefon bağlantısı varken (eski kopmamış bağlantı, ikinci cihaz) komut iki kez çalışıyordu
    class _Ws:
        def __init__(self) -> None:
            self.sent: list[dict] = []

        async def send_json(self, payload):
            self.sent.append(payload)

    async def scenario():
        hub = ConnectionHub()
        old_phone, new_phone, pc1, pc2 = _Ws(), _Ws(), _Ws(), _Ws()
        for ws in (old_phone, new_phone, pc1, pc2):
            hub.clients.add(ws)
            hub.kinds[ws] = "pc"
        hub.set_kind(old_phone, "phone")
        hub.set_kind(new_phone, "phone")
        hub.last_seen[old_phone], hub.last_seen[new_phone] = 100.0, 200.0
        assert await hub.send_to("phone", {"type": "phone_control"}) == 1
        assert new_phone.sent and not old_phone.sent
        hub.touch(old_phone)  # eski cihaz yeniden konuştu: artık o hedef
        hub.last_seen[new_phone] = 0.0
        assert await hub.send_to("phone", {"type": "phone_control"}) == 1
        assert len(old_phone.sent) == 1
        assert await hub.send_to("pc", {"type": "hud"}) == 2  # bilgisayar sekmelerinin hepsi alır
        hub.disconnect(old_phone)
        assert old_phone not in hub.last_seen

    asyncio.run(scenario())
