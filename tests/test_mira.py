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
from mira.tools.files import (
    cleanup_downloads,
    copy_file_safe,
    create_local_backup,
    hash_file,
    inspect_file,
    move_file_safe,
    read_file_excerpt,
    search_files,
    write_file_safe,
)
from mira.tools.system import get_network_info, get_system_status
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
            raise StopAsyncIteration from None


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

    mem.save_fact("isim", "Deniz")
    assert mem.list_facts()[0]["value"] == "Deniz"

    assert len(mem.list_routines()) >= 3
    mem.save_routine("Oyun Modu", "Sesi %70 yap ve Discord'u aç")
    assert any(r["name"] == "Oyun Modu" for r in mem.list_routines())
    assert mem.delete_routine("Oyun Modu") is True

    # Çalışma profilleri & pano geçmişi
    assert len(mem.list_profiles()) >= 3
    prof = mem.save_profile("Yayın", ["obs", "chrome"], ["https://youtube.com"], "Canlı yayın")
    assert prof["name"] == "Yayın" and "obs" in prof["apps"]
    assert mem.get_profile("yayın")["description"] == "Canlı yayın"
    assert mem.delete_profile("Yayın") is True

    mem.add_clipboard_entry("İlk kopya")
    mem.add_clipboard_entry("İkinci kopya")
    hist = mem.list_clipboard_history(5)
    assert len(hist) == 2 and hist[0]["text"] == "İkinci kopya"


def test_sentence_buffer_and_file_tools(tmp_path: Path):
    sb = SentenceBuffer(min_chars=15)
    out = sb.push("Merhaba Deniz, nasılsın? ") + sb.push("Bugün hava çok güzel. ```py\nprint(1)\n``` Son cümle")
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

    insp = inspect_file(str(sample))
    assert insp["ok"] is True and insp["line_count"] == 1

    hashed = hash_file(str(sample), "sha256")
    assert hashed["ok"] is True and len(hashed["digest"]) == 64

    copied_path = tmp_path / "kopya.txt"
    cp = copy_file_safe(str(sample), str(copied_path))
    assert cp["ok"] is True and copied_path.exists()

    moved_path = tmp_path / "tasinan.txt"
    mv = move_file_safe(str(copied_path), str(moved_path))
    assert mv["ok"] is True and moved_path.exists() and not copied_path.exists()

    # İndirilenler önizleme & düzenleme + yerel ZIP yedekleme
    dl_dir = tmp_path / "dl"
    dl_dir.mkdir()
    (dl_dir / "belge.pdf").write_bytes(b"%PDF-1.4")
    (dl_dir / "foto.png").write_bytes(b"PNG")
    prev = cleanup_downloads(mode="preview", folder=str(dl_dir))
    assert prev["ok"] is True and prev["total_files"] == 2
    org = cleanup_downloads(mode="organize", folder=str(dl_dir))
    assert org["ok"] is True and org["moved_files"] == 2
    assert (dl_dir / "Belgeler" / "belge.pdf").exists()

    bkp_dir = tmp_path / "backups"
    bkp = create_local_backup(str(dl_dir), backup_dir=str(bkp_dir), label="test_yedek")
    assert bkp["ok"] is True and bkp["file_count"] == 2 and Path(bkp["backup_file"]).exists()

    st = get_system_status()
    assert "date" in st and "time" in st and "network" in st
    net = get_network_info()
    assert net["ok"] is True and "hostname" in net


def test_security_modes():
    assert needs_confirmation("get_system_status", "balanced") == (False, "")
    assert needs_confirmation("list_windows", "balanced") == (False, "")
    assert needs_confirmation("split_screen", "balanced") == (False, "")
    assert needs_confirmation("ghost_type_r", "balanced") == (True, "")
    assert needs_confirmation("system_repair", "balanced") == (True, "")
    assert needs_confirmation("cleanup_downloads", "balanced") == (True, "")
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


def test_anti_hallucination_tool_guard(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)

    # Tur 1: Model araç çağırmadan sahte "açıldı" der -> Guard yakalayıp tool_choice="required" ile yeniden zorlar
    # Tur 2: Model gerçekten add_note çağırır -> Tur 3: Gerçek yanıt verir
    fake_client = _FakeOpenAI(
        [
            [_Chunk([_Choice(_Delta(content="Chrome'da açıldı ve oynatılıyor!"))])],
            [_Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, "c_real", _FnDelta("add_note", '{"title":"Guard","content":"ok"}'))]))])],
            [_Chunk([_Choice(_Delta(content="Gerçekten çalıştırdım!"))])],
        ]
    )
    brain = MiraBrain(cfg, mem, client=fake_client)
    app = create_app(settings=cfg, brain_override=brain)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "chat", "text": "Spotify web aç ve oynat", "speak": False})
            received = []
            while True:
                ev = ws.receive_json()
                received.append(ev)
                if ev["type"] == "done":
                    break

        tokens = "".join(e["text"] for e in received if e["type"] == "token")
        assert "Gerçekten çalıştırdım!" in tokens
        assert "Chrome'da açıldı" not in tokens
        assert fake_client.chat.completions.calls[1]["tool_choice"] == "required"
        assert any(e["type"] == "tool_call" and e["name"] == "add_note" for e in received)


def test_guard_catches_lock_claim_copied_from_history(tmp_path: Path):
    """Geçmişte araçsız "Bilgisayar kilitlendi." cevabı varken model aynısını tekrarlarsa araç zorlanır."""
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    mem.add_message("user", "Bilgisayarı kilitle.")
    mem.add_message("assistant", "Bilgisayar kilitlendi.")
    fake_client = _FakeOpenAI(
        [
            [_Chunk([_Choice(_Delta(content="Bilgisayar kilitlendi."))])],
            [_Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, "c_lock", _FnDelta("power_action", '{"action":"lock"}'))]))])],
            [_Chunk([_Choice(_Delta(content="Kilitlemedim, izin verilmedi."))])],
        ]
    )
    brain = MiraBrain(cfg, mem, client=fake_client)
    app = create_app(settings=cfg, brain_override=brain)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "chat", "text": "Bilgisayarı kilitle.", "speak": False})
            received = []
            while True:
                ev = ws.receive_json()
                received.append(ev)
                if ev["type"] == "approval_request":
                    ws.send_json({"type": "approval_response", "id": ev["id"], "approved": False})
                if ev["type"] == "done":
                    break

    tokens = "".join(e["text"] for e in received if e["type"] == "token")
    assert "Bilgisayar kilitlendi." not in tokens
    assert "izin verilmedi" in tokens
    assert any(e["type"] == "approval_request" and e["name"] == "power_action" for e in received)
    calls = fake_client.chat.completions.calls
    assert calls[1]["tool_choice"] == "required"
    # Geçmişin ardından ve yeni istekten önce "geçmişi kopyalama" notu gider
    msgs = calls[0]["messages"]
    note = next(i for i, m in enumerate(msgs) if "araç çağrıları gösterilmez" in str(m.get("content")))
    assert msgs[note]["role"] == "system"
    assert msgs[note - 1] == {"role": "assistant", "content": "Bilgisayar kilitlendi."}  # geçmişin sonu
    assert msgs[note + 1] == {"role": "user", "content": "Bilgisayarı kilitle."}  # yeni istek


def test_history_note_absent_without_history(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    fake_client = _FakeOpenAI([[_Chunk([_Choice(_Delta(content="Merhaba!"))])]])
    brain = MiraBrain(cfg, mem, client=fake_client)
    app = create_app(settings=cfg, brain_override=brain)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "chat", "text": "Selam", "speak": False})
            while ws.receive_json()["type"] != "done":
                pass
    msgs = fake_client.chat.completions.calls[0]["messages"]
    assert not any("araç çağrıları gösterilmez" in str(m.get("content")) for m in msgs)


def test_spotify_system_components(tmp_path: Path):
    import asyncio

    from PIL import Image, ImageDraw

    from mira.tools.spotify import (
        _matches_expected,
        build_pkce_auth_url,
        find_green_play_button_in_image,
        resolve_spotify_entity,
    )

    # 1. Sentetik Spotify ekran görüntüsünde #1ED760 yeşil Play butonunu kesin bulmalı
    img = Image.new("RGB", (600, 400), (18, 18, 18))
    draw = ImageDraw.Draw(img)
    # Koyu sayfa içinde (120, 180) merkezli 56px çaplı Spotify yeşili Play butonu
    draw.ellipse((92, 152, 148, 208), fill=(30, 215, 96))
    # Beyaz başka bir buton (alt bar gibi) -> yok sayılmalı
    draw.ellipse((280, 320, 320, 360), fill=(245, 245, 245))
    pt = find_green_play_button_in_image(img)
    assert pt is not None
    assert abs(pt[0] - 120) <= 10 and abs(pt[1] - 180) <= 10

    # Yeşil buton yoksa None dönmeli
    blank = Image.new("RGB", (400, 300), (18, 18, 18))
    assert find_green_play_button_in_image(blank) is None

    # 2. Doğrudan URL ve URI çözümleme
    ent_url = asyncio.run(resolve_spotify_entity("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"))
    assert ent_url and ent_url["uri"] == "spotify:track:4cOdK2wGLETKBW3PvgPWqT"
    ent_uri = asyncio.run(resolve_spotify_entity("spotify:album:1234567890123456789012"))
    assert ent_uri and ent_uri["type"] == "album" and ent_uri["id"] == "1234567890123456789012"

    # 3. Türkçe şarkı eşleştirme
    assert _matches_expected("Dans Et", "Hayko Cepkin", "Dans Et", "dans et hayko") is True
    assert _matches_expected("Ölüyorum", "Hayko Cepkin", "Dans Et", "dans et") is False

    # 4. PKCE OAuth URL üretimi ve güvenlik risk kayıtları
    cfg = _make_settings(tmp_path)
    assert build_pkce_auth_url(cfg)["ok"] is False  # Client ID yokken açıklayıcı hata
    cfg_with_sp = Settings(**{**cfg.__dict__, "spotify_client_id": "test_client_123"})
    auth = build_pkce_auth_url(cfg_with_sp)
    assert auth["ok"] is True and "code_challenge_method=S256" in auth["auth_url"]

    for tool_name in ("spotify_play", "spotify_now_playing", "spotify_control", "spotify_queue", "spotify_status"):
        assert needs_confirmation(tool_name, "balanced") == (False, "")

    # 5. HTTP /api/spotify/status endpoint kontrolü
    mem = MemoryStore(cfg.db_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, mem, client=_FakeOpenAI([])))
    with TestClient(app) as client:
        st = client.get("/api/spotify/status").json()
        assert st["ok"] is True and st["api_connected"] is False


def test_same_tool_call_twice_in_one_turn_runs_once(tmp_path: Path):
    """Model aynı notu iki turda iki kez eklemek isterse ikincisi çalışmaz, modele 'zaten yapıldı' döner."""
    import asyncio
    import json as _json

    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    call = lambda idx: [_Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, idx, _FnDelta("add_note", '{"title":"A","content":"bir"}'))]))])]
    fake = _FakeOpenAI([call("n1"), call("n2"), [_Chunk([_Choice(_Delta(content="Notu ekledim."))])]])
    brain = MiraBrain(cfg, mem, client=fake)
    events = []

    async def on_event(ev):
        events.append(ev)

    async def on_confirm(*_):
        return True

    asyncio.run(brain.chat("Not al: bir", on_event, on_confirm))
    assert len(mem.list_notes()) == 1
    results = [e for e in events if e.get("type") == "tool_result"]
    assert any(_json.loads(e["result"]).get("duplicate") for e in results if isinstance(e.get("result"), str))


def test_clean_for_speech_drops_bmp_emoji():
    from mira.voice import clean_for_speech

    assert clean_for_speech("Seni seviyorum ❤️ ✨ ☺ 💗") == "Seni seviyorum"
    # Emoji temizliği derece ve lira işaretini silmez; açılımları okunur
    assert clean_for_speech("Hava 20°C, süper… ₺50") == "Hava 20 derece, süper… 50 lira"


def test_abbreviations_and_units_are_read_in_turkish():
    from mira.voice import SentenceBuffer, clean_for_speech

    said = clean_for_speech("Prof. Dr. Ayşe Mah. Gül Sok. No: 5'te, 12 km uzakta; elma, armut vb. 150 TL ve $20.")
    assert said == ("Profesör Doktor Ayşe Mahallesi Gül Sokağı numara 5'te, 12 kilometre uzakta; "
                    "elma, armut ve benzeri 150 lira ve 20 dolar.")
    assert clean_for_speech("15 dk. sonra 90 km/sa hızla") == "15 dakika sonra saatte 90 kilometre hızla"
    # Ek almış kısaltmaya dokunulmaz (açılım eki bozar)
    assert clean_for_speech("100 TL'ye aldım") == "100 TL'ye aldım"
    assert clean_for_speech("Windows'ta PDF aç") == "Vindovs'ta pi di ef aç"
    # Cümle bölücü kısaltma noktasında kesmez
    sb = SentenceBuffer(min_chars=5)
    parts = sb.push("Dr. Ayşe yarın geliyor. Sonra da ")
    assert parts == ["Doktor Ayşe yarın geliyor."]
