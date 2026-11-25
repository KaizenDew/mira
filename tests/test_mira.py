from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from mira.brain import MiraBrain, _ThinkSplitter
from mira.config import Settings
from mira.memory import MemoryStore
from mira.server import create_app
from mira.tools import needs_confirmation
from mira.tools.files import read_file_excerpt, search_files, write_file_safe
from mira.voice import SentenceBuffer, clean_for_speech


# ---- Sahte (Mock) NVIDIA Streaming İstemcisi ----
@dataclass
class _FnDelta:
    name: str | None = None
    arguments: str | None = None


@dataclass
class _ToolCallDelta:
    index: int
    id: str | None = None
    function: _FnDelta | None = None


@dataclass
class _Delta:
    content: str | None = None
    reasoning_content: str | None = None
    tool_calls: list[_ToolCallDelta] | None = None


@dataclass
class _Choice:
    delta: _Delta


@dataclass
class _Chunk:
    choices: list[_Choice]


class _FakeStream:
    def __init__(self, chunks: list[_Chunk]) -> None:
        self._chunks = chunks

    def __aiter__(self):
        self._iter = iter(self._chunks)
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration


class _FakeCompletions:
    def __init__(self, scripted_rounds: list[list[_Chunk]]) -> None:
        self.scripted_rounds = list(scripted_rounds)
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return _FakeStream(self.scripted_rounds.pop(0))


class _FakeOpenAI:
    def __init__(self, scripted_rounds: list[list[_Chunk]]) -> None:
        self.chat = type("Chat", (), {"completions": _FakeCompletions(scripted_rounds)})()


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        assistant_name="Mira",
        nvidia_api_key="nvapi-test-key",
        nvidia_base_url="https://example.invalid/v1",
        nvidia_model="nvidia/nemotron-3-ultra-550b-a55b",
        nvidia_vision_model="meta/llama-3.2-11b-vision-instruct",
        enable_thinking=False,
        tts_voice="tr-TR-EmelNeural",
        tts_rate="-2%",
        gemini_api_key="",
        elevenlabs_api_key="",
        elevenlabs_voice_id="EXAVITQu4vr4xnSDxMaL",
        local_tts_url="",
        host="127.0.0.1",
        port=8765,
        data_dir=tmp_path / "data",
        default_city="Istanbul",
        security_mode="balanced",
    )


def test_memory_store_crud(tmp_path: Path):
    mem = MemoryStore(tmp_path / "memory.db")
    note = mem.add_note("Alışveriş", "Kahve ve süt")
    assert len(mem.list_notes()) == 1
    assert mem.list_notes("Kahve")[0]["id"] == note["id"]
    assert mem.delete_note(note["id"]) is True
    assert mem.list_notes() == []

    rem = mem.add_reminder("Su iç", "2020-01-01T10:00:00")
    assert len(mem.get_due_reminders("2026-11-25T12:00:00")) == 1
    mem.mark_reminder_done(rem["id"])
    assert mem.get_due_reminders("2026-11-25T12:00:00") == []

    mem.save_fact("isim", "Recep")
    assert mem.list_facts()[0]["value"] == "Recep"

    assert len(mem.list_routines()) >= 3
    mem.save_routine("Oyun Modu", "Sesi %70 yap ve Discord'u aç")
    assert any(r["name"] == "Oyun Modu" for r in mem.list_routines())
    assert mem.delete_routine("Oyun Modu") is True


def test_sentence_buffer_and_file_tools(tmp_path: Path):
    sb = SentenceBuffer(min_chars=15)
    out = sb.push("Merhaba Recep, nasılsın? ") + sb.push("Bugün hava çok güzel. ```py\nprint(1)\n``` Son cümle")
    tail = sb.flush()
    assert len(out) >= 2
    assert "print(1)" not in " ".join(out)
    assert tail == "Son cümle"

    sample = tmp_path / "rapor_2026.txt"
    w = write_file_safe(str(sample), "Mira test içeriği")
    assert w["ok"] is True
    found = search_files("rapor", folder=str(tmp_path))
    assert found["ok"] is True and found["count"] == 1
    excerpt = read_file_excerpt(str(sample))
    assert excerpt["ok"] is True and "Mira test içeriği" in excerpt["content"]


def test_security_modes():
    assert needs_confirmation("get_system_status", "balanced") == (False, "")
    assert needs_confirmation("run_powershell", "balanced") == (True, "")
    assert needs_confirmation("run_powershell", "autonomous") == (False, "")
    ask, blocked = needs_confirmation("run_powershell", "safe_only")
    assert ask is False and "engellendi" in blocked


def test_think_splitter_and_speech_cleaner():
    sp = _ThinkSplitter()
    events = sp.push("<thi") + sp.push("nk>düşünce</th") + sp.push("ink>Merhaba!") + sp.flush()
    assert events == [("thinking", "düşünce"), ("token", "Merhaba!")]

    cleaned = clean_for_speech("**Merhaba** `kod` ```python\nprint(1)\n``` https://example.com")
    assert "**" not in cleaned and "https://" not in cleaned and "Kod bloğu" in cleaned


def test_http_endpoints_and_ws_safe_tool(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)

    # Tur 1: Model safe araç çağırır (add_note) -> Tur 2: Türkçe yanıt verir
    fake_client = _FakeOpenAI(
        [
            [
                _Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, "c1", _FnDelta("add_note", '{"title":"Test","content":"Mira aktif"}'))]))]),
            ],
            [
                _Chunk([_Choice(_Delta(content="Notunu kaydettim!"))]),
            ],
        ]
    )
    brain = MiraBrain(cfg, mem, client=fake_client)
    app = create_app(settings=cfg, brain_override=brain)

    with TestClient(app) as client:
        assert client.get("/api/config").json()["assistant_name"] == "Mira"
        assert "cpu_percent" in client.get("/api/status").json()

        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "chat", "text": "Not al: Mira aktif", "speak": False})
            received = []
            while True:
                ev = ws.receive_json()
                received.append(ev)
                if ev["type"] == "done":
                    break

        assert any(e["type"] == "tool_call" and e["name"] == "add_note" for e in received)
        assert "".join(e["text"] for e in received if e["type"] == "token") == "Notunu kaydettim!"
        assert mem.list_notes()[0]["content"] == "Mira aktif"


def test_ws_confirm_tool_rejection(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)

    # Tur 1: Riskli araç (run_powershell) -> Kullanıcı reddeder -> Tur 2: Model nazikçe yanıtlar
    fake_client = _FakeOpenAI(
        [
            [
                _Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, "c_ps", _FnDelta("run_powershell", '{"command":"echo test"}'))]))]),
            ],
            [
                _Chunk([_Choice(_Delta(content="Tamam, komutu çalıştırmadım."))]),
            ],
        ]
    )
    brain = MiraBrain(cfg, mem, client=fake_client)
    app = create_app(settings=cfg, brain_override=brain)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "chat", "text": "PowerShell çalıştır", "speak": False})
            got_approval = False
            tokens = ""
            while True:
                ev = ws.receive_json()
                if ev["type"] == "approval_request":
                    got_approval = True
                    assert ev["name"] == "run_powershell"
                    ws.send_json({"type": "approval_response", "id": ev["id"], "approved": False})
                elif ev["type"] == "token":
                    tokens += ev["text"]
                elif ev["type"] == "done":
                    break

        assert got_approval is True
        assert "çalıştırmadım" in tokens
