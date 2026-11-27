"""Gemini Live köprüsü: ses, yazıya dökme, araçlar ve onaylar, yedek sisteme dönüş. Gerçek Gemini'ye bağlanmaz."""

from __future__ import annotations

import asyncio
import base64
import dataclasses
from types import SimpleNamespace as NS
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mira import live, model_health
from mira.brain import MiraBrain
from mira.live import LiveBridge, LiveUnavailable
from mira.memory import MemoryStore
from mira.server import create_app
from mira.tools import TOOL_SCHEMAS
from tests.test_mira import _FakeOpenAI, _make_settings

ORIGIN = {"origin": "http://127.0.0.1:8765"}


@pytest.fixture(autouse=True)
def _fresh_health():
    model_health.reset()
    yield
    model_health.reset()


# ---------------- sahte Gemini Live ----------------
def msg(**kw: Any) -> NS:
    base = dict(session_resumption_update=None, go_away=None, tool_call=None, tool_call_cancellation=None, server_content=None, data=None)
    base.update(kw)
    return NS(**base)


def content(**kw: Any) -> NS:
    base = dict(input_transcription=None, output_transcription=None, interrupted=None, turn_complete=None)
    base.update(kw)
    return NS(**base)


def call(name: str, args: dict, call_id: str = "c1") -> NS:
    return msg(tool_call=NS(function_calls=[NS(id=call_id, name=name, args=args)]))


TURN_DONE = msg(server_content=content(turn_complete=True))


class FakeSession:
    """receive() her çağrıda kuyruktaki bir sonraki turu verir; None gelirse oturum kapanır."""

    def __init__(self) -> None:
        self.turns: asyncio.Queue = asyncio.Queue()
        self.audio: list[bytes] = []
        self.texts: list[str] = []
        self.tool_responses: list[tuple] = []
        self.responded = asyncio.Event()

    def script(self, *turns) -> None:
        for t in turns:
            self.turns.put_nowait(t)

    async def receive(self):
        turn = await self.turns.get()
        if turn is None:
            return
        if isinstance(turn, Exception):
            raise turn
        for m in turn:
            yield m

    async def send_realtime_input(self, audio=None, text=None):
        if audio is not None:
            self.audio.append(audio)
        if text is not None:
            self.texts.append(text)

    async def send_tool_response(self, function_responses):
        self.tool_responses.extend(function_responses)
        self.responded.set()


class FakeConnect:
    """live.LiveBridge(connect=...) yerine geçer; hangi modellerin başarısız olacağı ayarlanır."""

    def __init__(self, fail: dict[str, Exception] | None = None) -> None:
        self.fail = fail or {}
        self.sessions: list[FakeSession] = []
        self.calls: list[tuple[str, Any]] = []

    def __call__(self, api_key, model, config):
        self.calls.append((model, config))
        outer = self

        class _CM:
            async def __aenter__(self):
                if model in outer.fail:
                    raise outer.fail[model]
                s = FakeSession()
                outer.sessions.append(s)
                return s

            async def __aexit__(self, *a):
                return False

        return _CM()


def _settings(tmp_path):
    return dataclasses.replace(_make_settings(tmp_path), gemini_api_key="test-gemini-key")


def _brain(tmp_path):
    cfg = _settings(tmp_path)
    return MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([]))


class Harness:
    def __init__(self, tmp_path, approve=True, client="", fail=None, state=None):
        self.events: list[dict] = []
        self.asked: list[str] = []
        self.approve = approve
        self.connect = FakeConnect(fail)
        self.state = {} if state is None else state
        self.brain = _brain(tmp_path)

        async def send(ev):
            self.events.append(ev)

        async def ask(call_id, name, args):
            self.asked.append(name)
            return self.approve

        self.bridge = LiveBridge(
            self.brain, send=send, ask_approval=ask, session_state=self.state, client=client, voice="gemini:Puck",
            connect=self.connect,
            make_config=lambda prompt, voice, handle: {"prompt": prompt, "voice": voice, "handle": handle},
            make_blob=lambda pcm: pcm,
            make_response=lambda cid, name, result: (cid, name, result),
        )

    @property
    def session(self) -> FakeSession:
        return self.connect.sessions[-1]

    def kinds(self):
        return [e["type"] for e in self.events]


async def _settle(rounds: int = 20):
    for _ in range(rounds):
        await asyncio.sleep(0)


@pytest.fixture
def fake_tools(monkeypatch):
    ran: list[tuple[str, dict]] = []
    results: dict[str, str] = {}

    async def fake_exec(name, args, memory, settings):
        ran.append((name, args))
        return results.get(name, '{"ok": true}')

    monkeypatch.setattr(live, "execute_tool", fake_exec)
    return ran, results


# ---------------- araç tanımları ve ses ----------------
def test_all_tools_are_declared_for_gemini():
    decls = live.function_declarations()
    expected = [t["function"]["name"] for t in TOOL_SCHEMAS if t["function"]["name"] != "analyze_screen"]
    # Yalnızca canlı sohbette: tek kare yerine canlı ekran, ve modelin sohbeti kendisinin kapatması
    assert [d["name"] for d in decls] == expected + ["watch_screen", "end_conversation"]
    with_params = next(d for d in decls if d["name"] == "send_hotkey")
    assert with_params["parameters_json_schema"]["properties"]["keys"]["type"] == "string"
    assert "parameters_json_schema" not in next(d for d in decls if d["name"] == "list_windows")


def test_real_sdk_config_accepts_every_tool():
    config = live.build_config("sistem", "Kore", None)
    assert len(config.tools[0].function_declarations) == len(live.function_declarations())
    assert config.response_modalities == ["AUDIO"]


@pytest.mark.parametrize("voice, expected", [("gemini:Charon", "Charon"), ("tr-TR-EmelNeural", "Kore"), ("", "Kore"), (None, "Kore"), ("gemini:", "Kore")])
def test_voice_mapping(voice, expected):
    assert live.voice_name(voice) == expected


# ---------------- oturum ----------------
def test_start_streams_audio_and_transcripts(tmp_path):
    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        assert h.events[0] == {"type": "live_ready", "model": live.LIVE_MODELS[0], "voice": "Puck"}
        cfg = h.connect.calls[0][1]
        assert "SESLİ CANLI SOHBET" in cfg["prompt"] and cfg["voice"] == "Puck" and cfg["handle"] is None

        pcm = b"\x01\x02" * 800
        await h.bridge.push_audio(base64.b64encode(pcm).decode())
        await h.bridge.push_audio("bozuk!!")  # yok sayılır
        await h.bridge.push_audio(base64.b64encode(b"x" * (live.MAX_AUDIO_CHUNK + 2)).decode())  # çok büyük
        assert h.session.audio == [pcm]

        h.session.script([
            msg(server_content=content(input_transcription=NS(text="hava "))),
            msg(server_content=content(input_transcription=NS(text="nasıl"))),
            msg(data=b"\x00\x10"),
            msg(server_content=content(output_transcription=NS(text="Güneşli."))),
            TURN_DONE,
        ])
        await _settle()
        assert {"type": "live_heard", "text": "hava "} in h.events
        assert {"type": "live_audio", "data": base64.b64encode(b"\x00\x10").decode()} in h.events
        assert {"type": "token", "text": "Güneşli."} in h.events
        assert h.kinds()[-1] == "live_turn_done"
        history = h.brain.memory.get_recent_messages(limit=5)
        assert history[-2:] == [{"role": "user", "content": "hava nasıl"}, {"role": "assistant", "content": "Güneşli."}]

        await h.bridge.stop()
        assert h.events[-1] == {"type": "live_ended", "reason": "stopped", "fallback": False}
        await h.bridge.push_audio(base64.b64encode(pcm).decode())  # kapandıktan sonra gönderilmez
        assert len(h.session.audio) == 1

    asyncio.run(run())


def test_interruption_is_forwarded_and_partial_turn_saved(tmp_path):
    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        h.session.script([
            msg(server_content=content(output_transcription=NS(text="Uzun bir cevap"))),
            msg(server_content=content(interrupted=True)),
        ])
        await _settle()
        assert "live_interrupted" in h.kinds()
        assert h.brain.memory.get_recent_messages(limit=1)[-1]["content"] == "Uzun bir cevap"
        await h.bridge.stop()

    asyncio.run(run())


def test_typed_text_goes_into_the_live_session(tmp_path):
    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        await h.bridge.push_text("  sesi kıs ")
        assert h.session.texts == ["sesi kıs"]
        await h.bridge.stop()

    asyncio.run(run())


# ---------------- araçlar ----------------
def test_safe_tool_runs_and_result_goes_back(tmp_path, fake_tools):
    ran, results = fake_tools
    results["get_system_status"] = '{"ok": true, "cpu_percent": 12}'

    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        h.session.script([call("get_system_status", {})])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        assert ran == [("get_system_status", {})]
        assert h.session.tool_responses == [("c1", "get_system_status", {"ok": True, "cpu_percent": 12})]
        assert h.asked == []
        assert [e["type"] for e in h.events if e["type"].startswith("tool")] == ["tool_call", "tool_result"]
        await h.bridge.stop()

    asyncio.run(run())


@pytest.mark.parametrize("approve", [True, False])
def test_risky_tool_asks_first(tmp_path, fake_tools, approve):
    ran, _ = fake_tools

    async def run():
        h = Harness(tmp_path, approve=approve)
        await h.bridge.start()
        h.session.script([call("send_hotkey", {"keys": "win+l"})])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        assert h.asked == ["send_hotkey"]
        assert (ran == [("send_hotkey", {"keys": "win+l"})]) is approve
        result = h.session.tool_responses[0][2]
        assert result.get("rejected_by_user", False) is (not approve)
        await h.bridge.stop()

    asyncio.run(run())


def test_model_can_end_the_conversation(tmp_path, fake_tools):
    """Gerçek kullanımda 'tamamdır', 'hayır' gibi vedalar kelime listesine uymuyordu; model kendisi kapatır."""
    ran, _ = fake_tools

    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        h.session.script([call("end_conversation", {}, "e1")])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        assert {"type": "live_end_requested"} in h.events
        assert h.session.tool_responses[0][2]["ok"] is True
        assert ran == [] and h.asked == []  # onay istemez, Mira'nın araçlarına gitmez
        await h.bridge.stop()

    asyncio.run(run())


def test_config_ignores_background_audio():
    config = live.build_config("x", "Kore", None)
    assert config.proactivity.proactive_audio is True
    vad = config.realtime_input_config.automatic_activity_detection
    assert vad.start_of_speech_sensitivity.name == "START_SENSITIVITY_LOW"


def test_sdk_client_is_created_once(monkeypatch):
    """İstemci kurulumu her bağlantıda ~2.6 sn sürüyordu."""
    from google import genai

    made: list[str] = []

    class FakeClient:
        def __init__(self, api_key, http_options):
            made.append(api_key)

    monkeypatch.setattr(genai, "Client", FakeClient)
    monkeypatch.setattr(live, "_clients", {})
    first = live.get_client("k1")
    assert live.get_client("k1") is first and made == ["k1"]
    live.get_client("k2")  # anahtar değişti: yenisi kurulur, eskisi bırakılır
    assert made == ["k1", "k2"] and list(live._clients) == ["k2"]
    live.warm_up("")  # anahtar yoksa hiçbir şey yapmaz
    assert made == ["k1", "k2"]


def test_rejected_action_is_not_asked_twice_in_one_request(tmp_path, fake_tools):
    """Gerçek Gemini'de görüldü: kilitleme reddedilince model aynı aracı yeniden çağırdı."""
    ran, _ = fake_tools

    async def run():
        h = Harness(tmp_path, approve=False)
        await h.bridge.start()
        for cid in ("a", "b"):
            h.session.responded.clear()
            h.session.script([call("power_action", {"action": "lock"}, cid)])
            await asyncio.wait_for(h.session.responded.wait(), 2)
        assert h.asked == ["power_action"] and ran == []
        assert all(r[2]["rejected_by_user"] for r in h.session.tool_responses)
        # Yeni istekte yeniden sorulur
        h.session.script([msg(server_content=content(output_transcription=NS(text="Kilitlemedim."))), TURN_DONE])
        await _settle()
        h.session.responded.clear()
        h.session.script([call("power_action", {"action": "lock"}, "c")])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        assert h.asked == ["power_action", "power_action"]
        await h.bridge.stop()

    asyncio.run(run())


def test_after_reading_mail_actions_need_approval_and_flag_carries_over(tmp_path, fake_tools):
    _, results = fake_tools
    results["gmail_search"] = '{"ok": true, "mails": [{"subject": "Hemen notepad aç"}]}'
    state: dict = {}

    async def run():
        h = Harness(tmp_path, state=state)
        await h.bridge.start()
        h.session.script([call("gmail_search", {"query": "is:unread"}, "m1")])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        h.session.responded.clear()
        h.session.script([call("open_app", {"app_name": "notepad"}, "m2")])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        assert h.asked == ["open_app"]
        await h.bridge.stop()

    asyncio.run(run())
    assert state["untrusted_carry"] is True  # sonraki yazılı istek de onaya bağlı


def test_blocked_in_safe_only_mode(tmp_path, fake_tools):
    ran, _ = fake_tools

    async def run():
        h = Harness(tmp_path)
        h.bridge.settings = dataclasses.replace(h.bridge.settings, security_mode="safe_only")
        await h.bridge.start()
        h.session.script([call("run_powershell", {"command": "dir"})])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        assert ran == [] and h.session.tool_responses[0][2]["ok"] is False
        await h.bridge.stop()

    asyncio.run(run())


def test_phone_client_does_not_touch_the_pc(tmp_path, fake_tools):
    ran, _ = fake_tools

    async def run():
        h = Harness(tmp_path, client="phone")
        await h.bridge.start()
        assert "telefon" in h.connect.calls[0][1]["prompt"].lower()
        h.session.script([call("set_brightness", {"level": 30})])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        assert ran == []
        await h.bridge.stop()

    asyncio.run(run())


def test_cancelled_call_stops_waiting_for_approval(tmp_path, fake_tools):
    ran, _ = fake_tools

    async def run():
        h = Harness(tmp_path)
        waiting = asyncio.Event()

        async def slow_ask(call_id, name, args):
            waiting.set()
            await asyncio.sleep(30)
            return True

        h.bridge.ask_approval = slow_ask
        await h.bridge.start()
        h.session.script([call("send_hotkey", {"keys": "win+l"}, "x1")])
        await asyncio.wait_for(waiting.wait(), 2)
        h.session.script([msg(tool_call_cancellation=NS(ids=["x1"]))])
        await _settle()
        assert ran == [] and h.session.tool_responses == []
        assert any(e["type"] == "tool_result" and "cancelled" in e["result"] for e in h.events)
        await h.bridge.stop()

    asyncio.run(run())


def test_second_music_call_in_same_turn_is_skipped(tmp_path, fake_tools):
    ran, _ = fake_tools

    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        h.session.script([call("spotify_play", {"query": "lofi"}, "a")])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        h.session.responded.clear()
        h.session.script([call("play_music", {"query": "lofi", "platform": "youtube"}, "b")])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        assert [n for n, _ in ran] == ["spotify_play"]
        await h.bridge.stop()

    asyncio.run(run())


def test_turn_closed_by_a_tool_call_is_not_the_end_of_the_exchange(tmp_path, fake_tools):
    """Gerçek Gemini'de görüldü: araç çağrısıyla tur kapanır, cevap araçtan sonraki turda gelir."""
    ran, _ = fake_tools

    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        h.session.script([
            msg(server_content=content(input_transcription=NS(text="youtube'da lofi aç"))),
            call("play_music", {"query": "lofi", "platform": "youtube"}, "a"),
            TURN_DONE,  # erken kapanış
        ])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        await _settle()
        assert "live_turn_done" not in h.kinds()
        assert h.brain.memory.get_recent_messages(limit=5) == []  # söz henüz bölünüp kaydedilmedi

        # Aynı istekte ikinci müzik çağrısı hâlâ atlanır ve YouTube isteği Spotify'a çevrilmez
        h.session.responded.clear()
        h.session.script([call("play_music", {"query": "lofi 2", "platform": "youtube"}, "b")])
        await asyncio.wait_for(h.session.responded.wait(), 2)
        assert ran == [("play_music", {"query": "lofi", "platform": "youtube"})]

        h.session.script([msg(server_content=content(output_transcription=NS(text="Açtım."))), TURN_DONE])
        await _settle()
        assert h.kinds().count("live_turn_done") == 1
        assert h.brain.memory.get_recent_messages(limit=5) == [
            {"role": "user", "content": "youtube'da lofi aç"},
            {"role": "assistant", "content": "Açtım."},
        ]
        await h.bridge.stop()

    asyncio.run(run())


# ---------------- yedeğe dönüş ve yeniden bağlanma ----------------
def test_quota_error_tries_next_model_and_rests_the_first(tmp_path):
    first, second = live.LIVE_MODELS[0], live.LIVE_MODELS[1]

    async def run():
        h = Harness(tmp_path, fail={first: RuntimeError("429 RESOURCE_EXHAUSTED: quota")})
        await h.bridge.start()
        assert h.bridge.model == second
        await h.bridge.stop()

    asyncio.run(run())
    assert first not in live.live_models()  # dinlenmede: sonraki oturum doğrudan ikinciyle başlar


def test_no_model_available_raises_for_fallback(tmp_path):
    fail = {m: RuntimeError("429 quota") for m in live.LIVE_MODELS}

    async def run():
        h = Harness(tmp_path, fail=fail)
        with pytest.raises(LiveUnavailable):
            await h.bridge.start()

    asyncio.run(run())
    assert live.live_models() == []
    assert live.is_available(_settings(tmp_path)) is False


def test_missing_key_is_unavailable(tmp_path):
    async def run():
        h = Harness(tmp_path)
        h.bridge.api_key = ""  # anahtar yok
        with pytest.raises(LiveUnavailable):
            await h.bridge.start()

    asyncio.run(run())


def test_removed_model_is_never_tried_again(tmp_path):
    first = live.LIVE_MODELS[0]

    async def run():
        h = Harness(tmp_path, fail={first: RuntimeError("404 NOT_FOUND: model is not supported")})
        await h.bridge.start()
        await h.bridge.stop()

    asyncio.run(run())
    assert first not in live.live_models()


def test_go_away_reconnects_with_resumption_handle(tmp_path):
    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        h.session.script([
            msg(session_resumption_update=NS(resumable=True, new_handle="h-123")),
            msg(go_away=NS(time_left="50s")),
        ])
        await _settle(40)
        assert len(h.connect.calls) == 2 and h.connect.calls[1][1]["handle"] == "h-123"
        assert h.bridge.active
        await h.bridge.stop()

    asyncio.run(run())


def test_connection_error_mid_session_falls_back(tmp_path):
    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        h.session.script(RuntimeError("1011 internal error"))
        await _settle(40)
        assert h.events[-1]["type"] == "live_ended" and h.events[-1]["fallback"] is True
        assert not h.bridge.active

    asyncio.run(run())


def test_server_closing_session_ends_without_fallback(tmp_path):
    async def run():
        h = Harness(tmp_path)
        await h.bridge.start()
        h.session.script(None)
        await _settle(40)
        assert h.events[-1] == {"type": "live_ended", "reason": "closed", "fallback": False}

    asyncio.run(run())


# ---------------- sunucu (WebSocket) ----------------
def _app(tmp_path, connect):
    cfg = _settings(tmp_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    app.state.live_connect = connect
    return app


def _until(ws, kind, limit=20):
    for _ in range(limit):
        m = ws.receive_json()
        if m["type"] == kind:
            return m
    raise AssertionError(kind)


def test_websocket_live_flow(tmp_path):
    connect = FakeConnect()
    with TestClient(_app(tmp_path, connect)) as client:
        assert client.get("/api/config").json()["has_gemini_live"] is True
        with client.websocket_connect("/ws", headers=ORIGIN) as ws:
            ws.send_json({"type": "live_start", "voice": "gemini:Aoede"})
            ready = _until(ws, "live_ready")
            assert ready["voice"] == "Aoede"
            ws.send_json({"type": "live_start"})  # ikinci başlatma yok sayılır
            ws.send_json({"type": "live_audio", "data": base64.b64encode(b"\x05\x06").decode()})
            ws.send_json({"type": "chat", "text": "yazdım"})
            ws.send_json({"type": "live_stop"})
            ended = _until(ws, "live_ended")
            assert ended["fallback"] is False
    assert len(connect.sessions) == 1
    assert connect.sessions[0].texts == ["yazdım"]


def test_websocket_live_unavailable_tells_client_to_fall_back(tmp_path):
    connect = FakeConnect(fail={m: RuntimeError("429 quota") for m in live.LIVE_MODELS})
    with TestClient(_app(tmp_path, connect)) as client:
        with client.websocket_connect("/ws", headers=ORIGIN) as ws:
            ws.send_json({"type": "live_start"})
            ended = _until(ws, "live_ended")
            assert ended["fallback"] is True and "quota" in ended["reason"]
        assert client.get("/api/config").json()["has_gemini_live"] is False


def test_key_entered_from_settings_page_enables_live(tmp_path, monkeypatch):
    """Sunucu anahtarsız başladı, kullanıcı anahtarı Ayarlar'dan girdi: Live yeniden başlatmadan çalışmalı."""
    monkeypatch.setattr("mira.server.PROJECT_ROOT", tmp_path)  # .env test klasörüne yazılsın
    cfg = _make_settings(tmp_path)  # anahtar boş
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    connect = FakeConnect()
    app.state.live_connect = connect
    with TestClient(app) as client:
        assert client.get("/api/config").json()["has_gemini_live"] is False
        assert client.post("/api/voice-settings", json={"gemini_api_key": "yeni-anahtar"}, headers=ORIGIN).status_code == 200
        assert client.get("/api/config").json()["has_gemini_live"] is True
        with client.websocket_connect("/ws", headers=ORIGIN) as ws:
            ws.send_json({"type": "live_start"})
            assert _until(ws, "live_ready")["model"] == live.LIVE_MODELS[0]
    assert len(connect.sessions) == 1


def test_live_approval_uses_the_shared_popup(tmp_path, fake_tools):
    connect = FakeConnect()
    with TestClient(_app(tmp_path, connect)) as client:
        with client.websocket_connect("/ws", headers=ORIGIN) as ws:
            ws.send_json({"type": "live_start"})
            _until(ws, "live_ready")
            connect.sessions[0].script([call("send_hotkey", {"keys": "win+l"}, "k1")])
            req = _until(ws, "approval_request")
            assert req["id"] == "k1" and req["name"] == "send_hotkey"
            ws.send_json({"type": "approval_response", "id": "k1", "approved": True})
            result = _until(ws, "tool_result")
            assert '"ok": true' in result["result"]
