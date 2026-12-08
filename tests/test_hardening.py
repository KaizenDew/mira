from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_mira import _Choice, _Chunk, _Delta, _FakeOpenAI, _FnDelta, _make_settings, _ToolCallDelta

from mira.brain import MiraBrain, _parse_tool_args, claims_action, expects_action
from mira.memory import MemoryStore
from mira.security import OriginPolicy
from mira.server import create_app
from mira.tools import TOOL_HANDLERS, TOOL_RISK, TOOL_SCHEMAS, execute_tool, vision


# ---- Araç kaydı tutarlılığı ----
def test_every_schema_has_handler_and_risk():
    schema_names = {t["function"]["name"] for t in TOOL_SCHEMAS}
    assert len(schema_names) == len(TOOL_SCHEMAS), "Aynı isimde iki araç şeması var"
    assert schema_names == set(TOOL_HANDLERS), schema_names ^ set(TOOL_HANDLERS)
    assert schema_names == set(TOOL_RISK), schema_names ^ set(TOOL_RISK)
    assert set(TOOL_RISK.values()) <= {"safe", "confirm"}


def test_execute_tool_unknown_and_log_redaction(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    out = json.loads(asyncio.run(execute_tool("yok_boyle_arac", {}, mem, cfg)))
    assert out["ok"] is False

    secret = "gizli-icerik-" * 10
    asyncio.run(execute_tool("add_note", {"title": "t", "content": secret}, mem, cfg))
    log = (cfg.data_dir / "tool_calls.log").read_text(encoding="utf-8")
    args_part = log.split("add_note(", 1)[1].split(") ->", 1)[0]
    assert secret not in args_part
    assert "(130 karakter)" in args_part

    out = json.loads(asyncio.run(execute_tool("delete_note", {"note_id": "abc"}, mem, cfg)))
    assert out["ok"] is False


# ---- Eylem algılama ----
@pytest.mark.parametrize(
    "text,expected",
    [
        ("Spotify'da Tarkan çal", True),
        ("Sesi yüzde kırka indir", True),
        ("Chrome'u aç", True),
        ("Kuantum fiziğini kısaca açıkla", False),
        ("Bilgisayarım düzgün çalışıyor mu?", False),
        ("Bugün hava kesinlikle güzel", False),  # "kesin" içindeki "ses" yok, "ses" ortadan eşleşmemeli
        ("İSTANBUL'DA HAVA NASIL", False),
        ("Bilgisayarımın durumu nasıl?", True),  # anlık veri: araç çağrılmalı
        ("Ağaç nasıl büyür?", False),
        # Bilgisayar işlemleri (2026-11-29 canlı testte araçsız "yapıldı" denmişti)
        ("Bilgisayarı kilitle.", True),
        ("PowerShell ile Get-Date komutunu çalıştır.", True),
        ("Masaüstünde hangi dosyalar var?", True),
        ("Not Defteri uygulamasını kapat.", True),
        ("Bu programı çalıştırmak için ne lazım, çalışıyor mu?", True),  # "çalıştır" eylem sayılır
        ("Bu kod neden çalışmıyor?", False),
        # 2026-11-30 canlı test: araç çağrılmadan "durdurdum" / "taslak hazır" denmişti
        ("Ekranı izlemeyi bırak", True),
        ("Ekranımı 1 dakika izle", True),
        ("Mail taslağı hazırla: kendime, konu Mira test", True),
        # 2026-12-01 telefondan test: araçsız "titreşime aldım", "alarm kurdum", "arıyorum" denmişti
        ("Telefonu titreşime al", True),
        ("Sabah 7'ye alarm kur", True),
        ("Annemi ara", True),
        ("Ali'ye yoldayım diye WhatsApp mesajı yaz", True),
        ("İki şehir arasında ne fark var?", False),  # "ara" ön eki eşleşmemeli
        ("Araba mı otobüs mü daha hızlı?", False),
    ],
)
def test_expects_action(text: str, expected: bool):
    assert expects_action(text) is expected


def test_claims_action():
    assert claims_action("Tamam, Chrome'da açtım.")
    assert claims_action("ŞARKI OYNATILIYOR")
    assert not claims_action("Bunu yapamam ama başka bir yol önerebilirim.")
    assert claims_action("Sistem durumu: CPU %11, RAM %24")  # araçsız sayı = uydurma
    # Canlı testte araç çağrılmadan verilen cevaplar
    assert claims_action("Bilgisayar kilitlendi.")
    assert claims_action("PowerShell komutu çalıştırıldı:")
    assert claims_action("Not Defteri kapatıldı.")
    assert claims_action('Masaüstüne `test.txt` dosyası oluşturuldu, içine "merhaba" yazıldı.')
    assert claims_action("Sistem sesi şu an %40.")
    assert claims_action("Taslak hazır, Gmail'de Mira test konusuyla bekliyor.")
    assert claims_action("Ekran izlemeyi durdurdum.")
    assert claims_action("Tamam, ekranı 1 dakika izliyorum.")
    assert claims_action("Taslağı hazırladım.")
    assert claims_action("Telefonu titreşim moduna aldım.")
    assert claims_action("Yarın sabah yedi için alarm kurdum.")
    assert claims_action("Anneni arıyorum.")
    assert not claims_action("Hangi uygulamayı kapatmamı istersin?")
    assert not claims_action("Ses dalgaları havada yayılır.")


def test_parse_tool_args():
    assert _parse_tool_args("") == ({}, "")
    assert _parse_tool_args('{"a": 1}') == ({"a": 1}, "")
    val, err = _parse_tool_args('{"a": ')
    assert val is None and "JSON" in err
    val, err = _parse_tool_args("[1, 2]")
    assert val is None and err


def test_malformed_tool_args_reported_to_model(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    fake = _FakeOpenAI(
        [
            [_Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, "c1", _FnDelta("add_note", '{"title": "x", '))]))])],
            [_Chunk([_Choice(_Delta(content="Notu kaydedemedim."))])],
        ]
    )
    brain = MiraBrain(cfg, mem, client=fake)
    events: list[dict] = []

    async def on_event(ev):
        events.append(ev)

    async def on_confirm(*_):
        return True

    asyncio.run(brain.chat("Bir not ekle", on_event, on_confirm))
    tool_result = next(e for e in events if e["type"] == "tool_result")
    assert json.loads(tool_result["result"])["ok"] is False
    assert mem.list_notes() == []  # bozuk argümanla araç çalıştırılmadı
    second_call_msgs = fake.chat.completions.calls[1]["messages"]
    assert any(m.get("role") == "tool" and "JSON" in m["content"] for m in second_call_msgs)


# ---- Origin / Host koruması ----
def test_origin_policy_rules():
    p = OriginPolicy("127.0.0.1", 8765)
    assert p.host_ok("127.0.0.1:8765") and p.host_ok("localhost") and p.host_ok("[::1]:8765")
    assert not p.host_ok("evil.example.com") and not p.host_ok(None)
    assert p.origin_ok(None) and p.origin_ok("http://127.0.0.1:8765") and p.origin_ok("http://localhost:5173")
    assert not p.origin_ok("https://evil.example.com")
    assert not p.origin_ok("null")
    assert not p.origin_ok("http://127.0.0.1:9999")


def test_cross_site_websocket_and_post_blocked(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))

    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers={"origin": "https://evil.example.com"}) as ws:
                ws.receive_json()

        r = client.post("/api/clear", headers={"origin": "https://evil.example.com"})
        assert r.status_code == 403
        assert client.post("/api/clear", headers={"origin": "http://127.0.0.1:8765"}).status_code == 200
        assert client.get("/api/config", headers={"host": "attacker.example:8765"}).status_code == 403

        # Kendi HUD'umuzdan gelen WebSocket bağlantısı kabul edilir
        with client.websocket_connect("/ws", headers={"origin": "http://127.0.0.1:8765"}):
            pass


def test_spotify_callback_escapes_error(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    with TestClient(app) as client:
        r = client.get("/api/spotify/callback", params={"error": "<script>alert(1)</script>"})
        assert "<script>" not in r.text
        assert "&lt;script&gt;" in r.text


# ---- Görsel model yedekleme sırası ----
def test_vision_candidates_skip_dead_models(tmp_path: Path):
    from mira import model_health

    model_health.reset()
    cfg = _make_settings(tmp_path)
    cands = vision.vision_candidates(cfg)
    assert cands[0] == cfg.nvidia_vision_model  # önce kullanıcının seçtiği model
    model_health.mark_failed(cfg.nvidia_vision_model, 404)  # kaldırılmış
    assert cfg.nvidia_vision_model not in vision.vision_candidates(cfg)
    model_health.mark_ok("nim_vision", "nvidia/nemotron-nano-12b-v2-vl")
    assert vision.vision_candidates(cfg)[0] == "nvidia/nemotron-nano-12b-v2-vl"
    model_health.reset()


def test_model_health_cooldown_and_dead():
    from mira import model_health

    model_health.reset()
    models = ["a", "b", "c"]
    model_health.mark_failed("a", 429)  # kota: bir süre dinlenir
    model_health.mark_failed("b", 410)  # kaldırıldı: oturum boyunca atlanır
    assert model_health.candidates("g", models) == ["c"]
    model_health._cooldown["a"] = 0.0  # süre doldu
    assert model_health.candidates("g", models) == ["a", "c"]
    model_health.reset()


def test_gemini_tts_falls_back_to_next_model(monkeypatch):
    import httpx

    from mira import model_health, voice

    model_health.reset()
    tried: list[str] = []

    async def fake_once(model, text, api_key, voice_name):
        tried.append(model)
        if model == voice.GEMINI_TTS_MODELS[0]:
            req = httpx.Request("POST", "https://x")
            raise httpx.HTTPStatusError("kota", request=req, response=httpx.Response(429, request=req))
        return b"RIFF", "audio/wav"

    monkeypatch.setattr(voice, "_gemini_tts_once", fake_once)
    assert asyncio.run(voice._gemini_tts("merhaba", "key")) == (b"RIFF", "audio/wav")
    assert tried == list(voice.GEMINI_TTS_MODELS[:2])
    tried.clear()
    asyncio.run(voice._gemini_tts("tekrar", "key"))
    assert tried == [voice.GEMINI_TTS_MODELS[1]]  # kotası dolan model artık önce denenmiyor
    model_health.reset()


def test_proc_helper_works_on_selector_loop():
    """uvicorn --reload Windows'ta SelectorEventLoop kullanır; alt süreç yardımcısı orada da çalışmalı."""
    import sys

    from mira.tools import _proc

    async def go():
        # -X utf8: borulu çıktıda Python ANSI kod sayfası kullanır; İngilizce Windows'ta (CI) 'ğ' yazılamaz
        return await _proc.run([sys.executable, "-X", "utf8", "-c", "print('ğüş')"], timeout=20)

    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    code, out, _ = asyncio.run(go(), loop_factory=factory) if factory else asyncio.run(go())
    assert code == 0 and out.strip()


# ---- Spotify pencere yardımcıları (regresyon: list_windows sözlük döndürür, liste değil) ----
def test_spotify_window_helpers_use_raw_window_list(monkeypatch):
    from mira.tools import spotify, windows

    fake = [{"hwnd": 0, "title": "Spotify Premium", "process": "Spotify.exe", "pid": 1, "state": "normal", "bounds": {}}]
    monkeypatch.setattr(windows, "_enumerate_windows", lambda: fake)
    monkeypatch.setattr(spotify.platform, "system", lambda: "Windows")
    from mira.tools import spotify_desktop

    monkeypatch.setattr(spotify_desktop, "_is_spotify_running", lambda: True)  # pencere yardımcıları artık orada

    assert spotify._ensure_spotify_desktop_open(0.1) == (True, False)
    # hwnd 0 için GetWindowRect başarısız olur; önemli olan çökmeden None dönmesi
    assert spotify._get_window_rect_for_target("spotify", "Spotify") is None


# ---- Spotify: orijinal şarkı (sanatçıyla) seçimi ----
def test_spotify_match_requires_artist_when_known():
    from mira.tools.spotify import _matches_expected

    assert _matches_expected("Mevsim Sonbahar", "Metro", "Mevsim Sonbahar", "Mevsim Sonbahar Metro", "Metro")
    # Aynı adlı başka sanatçının şarkısı orijinal sayılmamalı
    assert not _matches_expected("Mevsim Sonbahar", "Emir", "Mevsim Sonbahar", "Mevsim Sonbahar Metro", "Metro")
    assert not _matches_expected("Avucumda Gökyüzü", "Metro", "Mevsim Sonbahar", "Mevsim Sonbahar", "Metro")


def test_spotify_resolver_falls_back_to_artist_search(monkeypatch):
    from mira.tools import spotify

    async def fake_canon(q):
        return {"title": "Mevsim Sonbahar", "artist": "Metro"}

    seen = {}

    def fake_ddg(query, item_type="track", expected_title=""):
        seen["args"] = (query, expected_title)
        return None  # DDG kesin kaydı bulamadı

    monkeypatch.setattr(spotify, "_itunes_canonical", fake_canon)
    monkeypatch.setattr(spotify, "_resolve_via_ddg_sync", fake_ddg)
    ent = asyncio.run(spotify.resolve_spotify_entity("mevsim sonbahar"))
    assert seen["args"] == ("Mevsim Sonbahar Metro", "Mevsim Sonbahar")
    assert ent["type"] == "search" and ent["artist"] == "Metro"
    assert ent["uri"] == "spotify:search:Mevsim%20Sonbahar%20Metro"


def test_spotify_note_is_honest_when_other_song_plays():
    from mira.tools.spotify import _desktop_note

    ent = {"title": "Mevsim Sonbahar", "artist": "Metro"}
    ok = _desktop_note(ent, "q", {"verified_playing": True})
    assert "doğrulandı" in ok
    wrong = _desktop_note(ent, "q", {"verified_playing": False, "now_playing": {"title": "Avucumda Gökyüzü", "artist": "Metro"}})
    assert "Avucumda Gökyüzü" in wrong and "doğrulanamadı" in wrong
    assert "Mevsim Sonbahar" in _desktop_note(None, "Mevsim Sonbahar", {})  # kayıt yokken çökmez


def test_gemini_tts_sends_only_the_text(monkeypatch):

    from mira import voice

    sent = {}

    class FakeResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"inlineData": {"data": "AAAA", "mimeType": "audio/L16;rate=24000"}}]}}]}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, headers=None):
            sent["text"] = json["contents"][0]["parts"][0]["text"]
            return FakeResp()

    monkeypatch.setattr(voice.httpx, "AsyncClient", FakeClient)
    asyncio.run(voice._gemini_tts_once("m", "Merhaba, ben Mira.", "k", "Kore"))
    # Talimat cümlesi metne eklenmemeli; yeni TTS modelleri onu yüksek sesle okuyordu
    assert sent["text"] == "Merhaba, ben Mira."


# ---- Spotify Web API yolu ----
def test_spotify_api_search_prefers_expected_artist(tmp_path: Path, monkeypatch):
    from mira.tools import spotify

    api = spotify.SpotifyAPIClient(_make_settings(tmp_path))

    async def fake_request(method, path, *, params=None, json_body=None):
        items = [
            {"name": "Mevsim Sonbahar", "uri": "spotify:track:cover", "artists": [{"name": "Emir"}]},
            {"name": "Mevsim Sonbahar", "uri": "spotify:track:orig", "artists": [{"name": "Metro"}]},
        ]
        return 200, {"tracks": {"items": items}}

    monkeypatch.setattr(api, "_request", fake_request)
    hit = asyncio.run(api.search("Mevsim Sonbahar", expected_artist="Metro"))
    assert hit["uri"] == "spotify:track:orig" and hit["artist"] == "Metro"


def test_spotify_play_uses_api_without_desktop(tmp_path: Path, monkeypatch):
    from mira.tools import spotify

    calls = {}

    async def fake_resolve(q, item_type="track", settings=None, heard=""):
        return {"type": "track", "uri": "spotify:track:orig", "url": "u", "title": "Mevsim Sonbahar", "artist": "Metro"}

    async def fake_play(self, uri, item_type="track", album=""):
        calls["play"] = uri
        return {"ok": True, "device_id": "d1"}

    async def fake_now(self):
        return {"ok": True, "playing": True, "title": "Mevsim Sonbahar", "artist": "Metro", "device": "PC"}

    def no_desktop(*a, **k):
        raise AssertionError("masaüstü arayüzü kullanılmamalı")

    monkeypatch.setattr(spotify, "resolve_spotify_entity", fake_resolve)
    monkeypatch.setattr(spotify.SpotifyAPIClient, "is_connected", lambda self: True)
    monkeypatch.setattr(spotify.SpotifyAPIClient, "play_entity", fake_play)
    monkeypatch.setattr(spotify.SpotifyAPIClient, "now_playing", fake_now)
    monkeypatch.setattr(spotify, "_ensure_spotify_desktop_open", no_desktop)
    real_sleep = asyncio.sleep
    monkeypatch.setattr(spotify.asyncio, "sleep", lambda s: real_sleep(0))
    res = asyncio.run(spotify.spotify_play("mevsim sonbahar", settings=_make_settings(tmp_path)))
    assert res["mode"] == "spotify_api" and res["verified_playing"] is True
    assert calls["play"] == "spotify:track:orig" and res["physical_clicks"] == []


def test_spotify_client_id_endpoint(tmp_path: Path, monkeypatch):
    from mira import server

    written = {}
    monkeypatch.setattr(server, "_upsert_env_var", lambda k, v: written.update({k: v}))
    os.environ.pop("SPOTIFY_CLIENT_ID", None)
    cfg = _make_settings(tmp_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    with TestClient(app) as client:
        assert client.post("/api/spotify/client-id", json={"client_id": "nope"}).status_code == 400
        cid = "0123456789abcdef0123456789abcdef"
        r = client.post("/api/spotify/client-id", json={"client_id": cid})
        assert r.status_code == 200 and written == {"SPOTIFY_CLIENT_ID": cid}
        assert client.get("/api/spotify/status").json()["api_configured"] is True
        login = client.get("/api/spotify/login", follow_redirects=False)
        assert login.status_code in (302, 307) and cid in login.headers["location"]
    os.environ.pop("SPOTIFY_CLIENT_ID", None)


def test_spotify_pick_needs_title_and_artist():
    from mira.tools.spotify import SpotifyAPIClient

    items = [
        {"name": "Başka Şarkı", "uri": "spotify:track:x", "artists": [{"name": "Metro"}]},
        {"name": "Mevsim Sonbahar", "uri": "spotify:track:y", "artists": [{"name": "Emir"}]},
    ]
    assert SpotifyAPIClient.pick(items, expected_artist="Metro", expected_title="Mevsim Sonbahar") is None
    items.append({"name": "Mevsim Sonbahar", "uri": "spotify:track:orig", "artists": [{"name": "Metro"}]})
    assert SpotifyAPIClient.pick(items, expected_artist="Metro", expected_title="Mevsim Sonbahar")["uri"] == "spotify:track:orig"


def test_music_routing_defaults_to_spotify_and_single_place():
    from mira.brain import route_music_call

    # Kullanıcı YouTube demediyse model youtube seçse bile Spotify'a çevrilir
    args, skip = route_music_call("play_music", {"query": "Dans Et", "platform": "youtube"}, "dans et aç", False)
    assert args["platform"] == "spotify" and skip is None
    # Kullanıcı açıkça YouTube derse dokunulmaz
    for text in ("youtube'da dans et aç", "yt den aç", "YouTubeda aç"):
        args, _ = route_music_call("play_music", {"query": "Dans Et", "platform": "youtube"}, text, False)
        assert args["platform"] == "youtube", text
    # Aynı istekte ikinci müzik çağrısı atlanır; sorgusuz kontrol (devam) atlanmaz
    _, skip = route_music_call("spotify_play", {"query": "Dans Et"}, "dans et aç", True)
    assert skip and skip["skipped"] is True
    _, skip = route_music_call("spotify_play", {}, "devam et", True)
    assert skip is None
    # Müzik dışı araçlar etkilenmez
    args, skip = route_music_call("open_url", {"target": "x", "platform": "youtube"}, "aç", True)
    assert args["platform"] == "youtube" and skip is None


# ---- Kırılgan yer düzeltmeleri ----
def test_claims_action_metrics_need_a_number():
    assert claims_action("RAM kullanımı yüzde 40 civarında")
    assert claims_action("Pil: 80")
    assert claims_action("İşlemci %95'te")
    # Ölçüm adı geçmesi tek başına uydurma değildir
    assert not claims_action("CPU, bilgisayarın işlemcisidir.")
    assert not claims_action("RAM ile disk arasındaki fark hızdır.")
    assert not claims_action("Pilini korumak için parlaklığı düşürebilirsin.")


def test_voice_settings_partial_update_keeps_other_keys(tmp_path: Path, monkeypatch):
    from mira import server

    written: dict[str, str] = {}
    monkeypatch.setattr(server, "_upsert_env_var", lambda k, v: written.update({k: v}))
    cfg = _make_settings(tmp_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    with TestClient(app) as client:
        assert client.post("/api/voice-settings", json={"gemini_api_key": "AIza-1"}).json()["has_gemini_tts"] is True
        # Yalnız ElevenLabs gönderilince Gemini anahtarı silinmemeli
        r = client.post("/api/voice-settings", json={"elevenlabs_api_key": "sk_2"}).json()
        assert r["has_gemini_tts"] is True and r["has_elevenlabs"] is True and r["warning"] == ""
        assert "GEMINI_API_KEY" in written and written["ELEVENLABS_API_KEY"] == "sk_2"
        assert "LOCAL_TTS_URL" not in written
        # Açıkça boş gönderilen alan silinir
        assert client.post("/api/voice-settings", json={"gemini_api_key": ""}).json()["has_gemini_tts"] is False


def test_voice_settings_reports_env_write_failure(tmp_path: Path, monkeypatch):
    from mira import server

    def boom(_k: str, _v: str) -> None:
        raise PermissionError("salt okunur")

    monkeypatch.setattr(server, "_upsert_env_var", boom)
    cfg = _make_settings(tmp_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    with TestClient(app) as client:
        r = client.post("/api/voice-settings", json={"gemini_api_key": "AIza-1"}).json()
        assert r["ok"] is True and r["has_gemini_tts"] is True and "GEMINI_API_KEY" in r["warning"]


def test_upsert_env_var_creates_and_updates(tmp_path: Path, monkeypatch):
    from mira import server

    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    env = tmp_path / ".env"
    monkeypatch.setenv("MIRA_ENCRYPT_SECRETS", "0")  # şifreleme tests/test_secret_store.py'de denenir
    server._upsert_env_var("GEMINI_API_KEY", "a")  # dosya yokken oluşturulur
    assert env.read_text(encoding="utf-8") == "GEMINI_API_KEY=a\n"
    env.write_text("# GEMINI_API_KEY=eski\nPORT=8765\n", encoding="utf-8")
    server._upsert_env_var("GEMINI_API_KEY", "b")
    assert env.read_text(encoding="utf-8") == "GEMINI_API_KEY=b\nPORT=8765\n"


def test_spotify_client_id_runtime_value_wins(tmp_path: Path, monkeypatch):
    from mira.config import Settings
    from mira.tools.spotify import spotify_client_id

    cfg = Settings(**{**_make_settings(tmp_path).__dict__, "spotify_client_id": "eski"})
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    assert spotify_client_id(cfg) == "eski"
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "yeni")  # HUD'dan kaydedilen değer
    assert spotify_client_id(cfg) == "yeni"


def test_server_import_does_not_build_app():
    import importlib

    from mira import server

    importlib.reload(server)
    assert server._default_app is None  # yalnız içe aktarmak uygulama kurmaz
    with pytest.raises(AttributeError):
        server.yok_boyle_bir_sey  # noqa: B018


def test_host_check_follows_current_lan_addresses():
    # Açılışta Wi-Fi yokken bilinmeyen ya da sonradan değişen IP reddediliyordu (2026-12-01)
    from mira import security

    current = ["192.168.1.7"]
    security.register_dynamic_hosts(lambda: list(current))
    try:
        p = OriginPolicy("127.0.0.1", 8765)
        assert p.host_ok("192.168.1.7:8766")
        current[:] = ["10.217.215.18"]
        security.register_dynamic_hosts(lambda: list(current))  # önbelleği sıfırlar
        assert p.host_ok("10.217.215.18:8766") and not p.host_ok("192.168.1.7:8766")
        assert not p.host_ok("evil.example.com")
    finally:
        security.register_dynamic_hosts(None)
    assert not OriginPolicy("127.0.0.1", 8765).host_ok("10.217.215.18:8766")
