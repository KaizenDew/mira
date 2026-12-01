"""Çoklu sağlayıcı, gelişmiş hafıza, yedek hedefleri, kendiliğinden bildirim, tarayıcı ajanı,
cihaz devri ve ekranı izlerken araya girme."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from mira import browser_agent, cloud_backup, handoff, proactive, providers, recall, screen_coach
from mira.memory import MemoryStore


@pytest.fixture(autouse=True)
def _clean_provider_env(monkeypatch):
    for key in list(__import__("os").environ):
        if key.startswith(("AI_", "PROACTIVE")) or key.endswith(("_API_KEY", "_MODEL", "_BASE_URL")):
            monkeypatch.delenv(key, raising=False)


# ---------------------------------------------------------------- sağlayıcılar


def test_chain_uses_primary_then_configured_fallbacks(monkeypatch):
    assert providers.chain() == []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-123456789")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza123456789")
    monkeypatch.setenv("AI_PROVIDER", "anthropic")
    assert providers.chain() == ["anthropic", "gemini"]
    monkeypatch.setenv("AI_FALLBACKS", "gemini")
    monkeypatch.setenv("AI_CODE_PROVIDER", "gemini")
    assert providers.chain("code")[0] == "gemini"
    # Placeholder anahtar sayılmaz
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-BURAYA_ANAHTARINI_YAZ")
    assert not providers.is_configured("nvidia")


def test_adapt_per_provider():
    base = {"model": "gpt-5-mini", "messages": [], "temperature": 0.6, "top_p": 0.95, "max_tokens": 100, "tools": []}
    oa = providers.adapt("openai", base)
    assert "temperature" not in oa and oa["max_completion_tokens"] == 100 and "tool_choice" not in oa
    an = providers.adapt("anthropic", {**base, "model": "claude-sonnet-5-5"})
    assert "top_p" not in an and an["temperature"] == 0.6
    nv = providers.adapt("nvidia", base, thinking=True)
    assert nv["extra_body"]["chat_template_kwargs"]["enable_thinking"] is True and nv["top_p"] == 0.95


def test_custom_moves_mid_system_messages_and_turns_off_thinking():
    msgs = [
        {"role": "system", "content": "A"},
        {"role": "system", "content": "B"},
        {"role": "user", "content": "selam"},
        {"role": "assistant", "content": "merhaba"},
        {"role": "system", "content": "geçmiş notu"},
        {"role": "user", "content": "nasılsın"},
    ]
    out = providers.adapt("custom", {"model": "m", "messages": msgs})
    roles = [m["role"] for m in out["messages"]]
    assert roles == ["system", "user", "assistant", "user", "user"]
    assert out["messages"][0]["content"] == "A\n\nB" and "geçmiş notu" in out["messages"][3]["content"]
    assert out["extra_body"]["chat_template_kwargs"]["enable_thinking"] is False
    # Diğer sağlayıcılarda mesajlar olduğu gibi kalır
    assert providers.adapt("openai", {"model": "gpt-4o", "messages": msgs})["messages"] == msgs


def test_env_updates_validate():
    up = providers.env_updates({"provider": "openai", "api_key": "sk-x", "model": "gpt-5", "primary": "openai", "fallbacks": "gemini,nvidia"})
    assert up == {"OPENAI_API_KEY": "sk-x", "OPENAI_MODEL": "gpt-5", "AI_PROVIDER": "openai", "AI_FALLBACKS": "gemini,nvidia"}
    with pytest.raises(ValueError):
        providers.env_updates({"provider": "yok"})
    with pytest.raises(ValueError):
        providers.env_updates({"provider": "openai", "api_key": "a\nAI_PROVIDER=x"})


def test_describe_masks_keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-supersecret-9876")
    item = next(p for p in providers.describe()["providers"] if p["id"] == "openai")
    assert item["key_hint"] == "…9876" and "supersecret" not in json.dumps(providers.describe())


def test_code_request_detection():
    assert providers.is_code_request("Bana python ile bir fonksiyon yaz")
    assert not providers.is_code_request("Spotify'da şarkı aç")


class _Completions:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.calls = []

    async def create(self, **kw):
        self.calls.append(kw)
        if isinstance(self.behaviour, Exception):
            raise self.behaviour
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.behaviour))])


def _client(behaviour):
    return SimpleNamespace(chat=SimpleNamespace(completions=_Completions(behaviour)))


def _brain(tmp_path):
    from mira.brain import MiraBrain
    from tests.test_mira import _make_settings  # type: ignore

    return MiraBrain(_make_settings(tmp_path), MemoryStore(tmp_path / "m.db"))


def test_brain_falls_back_to_next_provider(tmp_path, monkeypatch):
    try:
        brain = _brain(tmp_path)
    except ImportError:
        pytest.skip("ayar yardımcısı yok")

    class Down(Exception):
        status_code = 503

    bad, good = _client(Down("kapalı")), _client("tamam")
    monkeypatch.setattr(brain, "candidates", lambda task="chat": [("anthropic", bad, "claude"), ("gemini", good, "gemini-x")])
    text = asyncio.run(brain.ask_text([{"role": "user", "content": "selam"}]))
    assert text == "tamam" and len(bad.chat.completions.calls) == 1
    assert good.chat.completions.calls[0]["model"] == "gemini-x" and "top_p" not in good.chat.completions.calls[0]


# ---------------------------------------------------------------- hafıza


def test_memories_dedupe_replace_and_relevance(tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    a = mem.add_memory("Kullanıcının kızının adı Elif.", "ilişki", 5)
    again = mem.add_memory("kullanıcının kızının adı elif", "ilişki", 3)
    assert again["updated"] and again["id"] == a["id"] and len(mem.list_memories()) == 1
    assert mem.list_memories()[0]["importance"] == 5  # önem düşmez
    mem.add_memory("Kullanıcının kızının adı Elif.", "ilişki", 5)
    b = mem.add_memory("Kullanıcı Ankara'da yaşıyor.", "kişisel", 3)
    mem.add_memory("Kullanıcı İzmir'de yaşıyor.", "kişisel", 3, replaces=b["id"])
    texts = [m["text"] for m in mem.list_memories()]
    assert "Kullanıcı İzmir'de yaşıyor." in texts and "Kullanıcı Ankara'da yaşıyor." not in texts
    mem.add_memory("Kullanıcı kahveyi sütsüz içer.", "tercih", 2)
    picked = [m["text"] for m in mem.relevant_memories("bana bir kahve önerir misin")]
    assert "Kullanıcının kızının adı Elif." in picked  # önemli olan her zaman
    assert "Kullanıcı kahveyi sütsüz içer." in picked  # bu mesajla ilgili
    assert mem.search_memories("izmir")[0]["text"].startswith("Kullanıcı İzmir")


def test_parse_memories_drops_secrets():
    raw = '<think>x</think>{"memories": [{"text": "Kullanıcının şifresi 1234.", "category": "kişisel"}, {"text": "Kullanıcı satranç oynar.", "category": "alışkanlık", "importance": 3}]}'
    items = recall.parse_memories(raw)
    assert [i["text"] for i in items] == ["Kullanıcı satranç oynar."]
    assert recall.parse_memories("bozuk") == []


def test_extract_memories_uses_cursor(tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    for i in range(5):
        mem.add_message("user", f"mesaj {i}: ben Bursa'da yaşıyorum")
        mem.add_message("assistant", "tamam")
    client = _client('{"memories": [{"text": "Kullanıcı Bursa\'da yaşıyor.", "category": "kişisel", "importance": 4}]}')
    assert asyncio.run(recall.extract_memories(mem, client, "m")) == 1
    assert asyncio.run(recall.extract_memories(mem, client, "m")) == 0  # yeni mesaj yok
    assert "Bursa" in recall.memories_block(mem, "")


def test_remember_tool_refuses_secrets(tmp_path):
    from mira.tools import TOOL_HANDLERS

    mem = MemoryStore(tmp_path / "m.db")
    assert TOOL_HANDLERS["remember"]({"text": "Banka şifrem 4455"}, mem, None)["ok"] is False
    assert TOOL_HANDLERS["remember"]({"text": "Kullanıcı kedileri sever", "category": "tercih"}, mem, None)["ok"]
    found = TOOL_HANDLERS["recall_memory"]({"query": "kedi"}, mem, None)
    assert found["found"] and found["memories"][0]["text"] == "Kullanıcı kedileri sever"


# ---------------------------------------------------------------- yedek hedefleri


def test_backup_targets(monkeypatch, tmp_path):
    cloud = tmp_path / "OneDrive"
    cloud.mkdir()
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "local"))
    for env in ("OneDriveConsumer", "OneDriveCommercial", "BACKUP_CLOUD_DIR", "BACKUP_CLOUD"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("OneDrive", str(cloud))
    monkeypatch.setattr(cloud_backup, "_google_drive_roots", lambda: [])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "yok"))
    monkeypatch.setenv("BACKUP_MODE", "both")
    t = cloud_backup.targets()
    assert t["local"] and t["cloud_folder"].endswith("Mira-Yedek") and not t["gdrive"]
    monkeypatch.setenv("BACKUP_MODE", "cloud")
    assert cloud_backup.targets()["local"] is None
    monkeypatch.delenv("OneDrive")
    monkeypatch.setenv("BACKUP_MODE", "auto")
    t = cloud_backup.targets(google_connected=True)
    assert t["effective"] == "both" and t["gdrive"]
    t = cloud_backup.targets(google_connected=False)
    assert t["effective"] == "local" and t["local"]


def test_run_backup_copies_to_cloud_folder(monkeypatch, tmp_path):
    from mira import backup
    from tests.test_recall_backup_stats import _make_settings  # type: ignore

    cfg = _make_settings(tmp_path)
    MemoryStore(cfg.db_path)
    monkeypatch.setenv("BACKUP_MODE", "both")
    monkeypatch.setenv("BACKUP_CLOUD", "folder")
    monkeypatch.setenv("BACKUP_CLOUD_DIR", str(tmp_path / "bulut"))
    out = asyncio.run(backup.run_backup(cfg))
    kinds = {p["kind"]: p["ok"] for p in out["places"]}
    assert out["ok"] and kinds == {"local": True, "cloud_folder": True}
    assert len(list((tmp_path / "bulut").glob("mira-yedek-*.zip"))) == 1
    assert not backup.due(settings=cfg)


# ---------------------------------------------------------------- kendiliğinden haber verme


def test_calendar_alerts_window():
    now = datetime(2026, 11, 28, 14, 0)
    events = [
        {"id": "a", "summary": "Toplantı", "start": {"dateTime": "2026-11-28T14:08:00"}},
        {"id": "b", "summary": "Sonra", "start": {"dateTime": "2026-11-28T15:00:00"}},
        {"id": "c", "summary": "Gün boyu", "start": {"date": "2026-11-28"}},
    ]
    alerts = proactive.calendar_alerts(events, now, 10)
    assert len(alerts) == 1 and "Toplantı 8 dakika sonra" in alerts[0][1]


def test_quiet_hours(monkeypatch):
    monkeypatch.setenv("PROACTIVE_QUIET", "23-08")
    assert proactive.quiet_now(datetime(2026, 1, 1, 2)) and not proactive.quiet_now(datetime(2026, 1, 1, 12))


def test_system_alerts():
    alerts = proactive.system_alerts({"percent": 12, "plugged": False}, 3.0, "2026-11-28")
    assert len(alerts) == 2
    assert proactive.system_alerts({"percent": 12, "plugged": True}, 50, "x") == []


def test_notify_once_and_waits_for_listener(tmp_path, monkeypatch):
    monkeypatch.setenv("PROACTIVE_QUIET", "0-0")
    mem = MemoryStore(tmp_path / "m.db")
    sent: list[dict] = []
    reach = {"n": 0}

    async def broadcast(p):
        sent.append(p)
        return reach["n"]

    p = proactive.Proactive(mem, None, broadcast, lambda: 1)
    assert not asyncio.run(p.notify("k1", "selam", "system"))  # kimse almadı: tekrar denenecek
    reach["n"] = 1
    assert asyncio.run(p.notify("k1", "selam", "system"))
    assert not asyncio.run(p.notify("k1", "selam", "system"))
    assert sent[-1]["type"] == "proactive"


# ---------------------------------------------------------------- ekranı izleyip araya girme


def test_screen_coach_speaks_once_and_respects_gap():
    said: list[str] = []
    frames = iter([(b"j1", bytes([0]) * 14400), (b"j2", bytes([200]) * 14400), (b"j3", bytes([0]) * 14400)])
    replies = iter(['{"speak": true, "message": "Terminalde bir hata var."}', '{"speak": true, "message": "Başka bir uyarı çıktı."}'])
    t = {"now": 0.0}

    async def ask(prompt, b64):
        assert "kodumda hata" in prompt
        return next(replies)

    async def announce(msg):
        said.append(msg)

    coach = screen_coach.ScreenCoach(ask, announce, grab=lambda: next(frames), clock=lambda: t["now"])
    coach.goal = "kodumda hata görürsen söyle"

    async def run():
        assert await coach.check_once() == "Terminalde bir hata var."
        t["now"] += 10  # çok kısa süre sonra: konuşmaz
        assert await coach.check_once() == ""

    asyncio.run(run())
    assert said == ["Terminalde bir hata var."]


def test_screen_coach_parse():
    assert screen_coach.parse_reply('{"speak": false, "message": "x"}') == ""
    assert screen_coach.parse_reply("SESSİZ") == ""
    assert screen_coach.parse_reply('```json\n{"speak": true, "message": "Bak!"}\n```') == "Bak!"


# ---------------------------------------------------------------- tarayıcı ajanı


def test_browser_agent_follows_and_rejects_invented_url():
    pages = {
        "https://shop.example/kulaklik": {
            "url": "https://shop.example/kulaklik", "title": "Kulaklıklar", "text": "liste",
            "links": [{"url": "https://shop.example/urun/42", "text": "X Kulaklık 1299 TL"}], "forms": [],
        },
        "https://shop.example/urun/42": {"url": "https://shop.example/urun/42", "title": "X Kulaklık", "text": "1299 TL", "links": [], "forms": []},
    }
    steps = iter([
        '{"action": "open_result", "n": 1}',
        '{"action": "follow", "n": 1}',
        '{"action": "done", "url": "https://uydurma.example/", "found": true}',
        '{"action": "done", "url": "https://shop.example/urun/42", "title": "X Kulaklık", "reason": "1500 altı", "found": true}',
    ])

    async def ask(msgs):
        return next(steps)

    async def search(q):
        return [{"title": "Kulaklık", "url": "https://shop.example/kulaklik", "snippet": "..."}]

    async def fetcher(url):
        return pages[url]

    out = asyncio.run(browser_agent.browse("1500 TL altı kulaklık", ask, search, fetcher))
    assert out["ok"] and out["url"] == "https://shop.example/urun/42" and out["found"]


def test_parse_page_extracts_links_and_get_forms():
    html = """<html><title>T</title><body><a href="/a">Birinci</a><a href="https://x.example/b">İkinci</a>
    <form action="/ara" method="get"><input type="hidden" name="lang" value="tr"><input name="q"></form>
    <form method="post"><input name="sifre"></form></body></html>"""
    page = browser_agent.parse_page("https://site.example/", html)
    assert [l["url"] for l in page["links"]] == ["https://site.example/a", "https://x.example/b"]
    assert page["forms"] == [{"action": "https://site.example/ara", "field": "q", "hidden": {"lang": "tr"}}]


def test_web_results_are_untrusted():
    from mira.tools import is_untrusted_result

    assert is_untrusted_result("browse_and_open", "{}")


# ---------------------------------------------------------------- cihazlar arası devir


def test_handoff_page_and_conversation_to_phone(tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    mem.add_message("user", "İstanbul'da hafta sonu ne yapabilirim?")
    mem.add_message("assistant", "Boğaz turu iyi bir seçenek.")
    handoff.remember_url("https://ornek.example/tur", "pc")
    sent: list[tuple[str, dict]] = []

    async def send_to(kind, payload):
        sent.append((kind, payload))
        return 1

    cfg = SimpleNamespace()
    out = asyncio.run(handoff.handoff({"what": "auto"}, False, mem, cfg, send_to, lambda u: {"ok": True}))
    # Spotify bağlı değil: müzik atlanır; sayfa ve sohbet telefona gider
    kinds = [p["type"] for _, p in sent]
    assert out["ok"] and out["target"] == "phone" and kinds == ["phone_open", "handoff"]
    assert "Boğaz" in sent[1][1]["text"]


def test_handoff_page_to_pc_opens_locally(tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    opened: list[str] = []

    async def send_to(kind, payload):
        return 0

    out = asyncio.run(
        handoff.handoff({"what": "page", "url": "https://a.example/"}, True, mem, SimpleNamespace(), send_to, lambda u: opened.append(u) or {"ok": True})
    )
    assert out["ok"] and opened == ["https://a.example/"]
