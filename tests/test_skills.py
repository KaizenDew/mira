"""Beceriler: sohbette öğretme, tetikleyici sözle çalıştırma, silme."""

from __future__ import annotations

import asyncio
import json
import sqlite3

from mira import brain as brain_mod
from mira import skills
from mira.brain import MiraBrain
from mira.memory import MemoryStore
from mira.tools import execute_tool, needs_confirmation_after_untrusted
from tests.test_mira import _Choice, _Chunk, _Delta, _FakeOpenAI, _FnDelta, _make_settings, _ToolCallDelta

DONE = [_Chunk([_Choice(_Delta(content="Tamam."))])]
FILM = {"id": 1, "name": "Film Modu", "triggers": ["film zamanı"], "prompt": "YouTube'dan fragman aç", "created_at": "2026-01-01"}


def _call(name, args, idx):
    return [_Chunk([_Choice(_Delta(tool_calls=[_ToolCallDelta(0, idx, _FnDelta(name, json.dumps(args)))]))])]


def _run(tmp_path, monkeypatch, question, rounds, saved=()):
    """Döner: (çalışan araçlar ve argümanları, modele giden son mesaj listesi, kullanıcıya giden metin, hafıza)"""
    executed: list[tuple[str, dict]] = []
    seen: list[list[dict]] = []
    tokens: list[str] = []

    async def fake_exec(name, args, memory, settings):
        executed.append((name, args))
        return '{"ok": true}'

    monkeypatch.setattr(brain_mod, "execute_tool", fake_exec)
    cfg = _make_settings(tmp_path)
    memory = MemoryStore(cfg.db_path)
    for name, prompt, triggers in saved:
        memory.save_routine(name, prompt, triggers)
    client = _FakeOpenAI(rounds)
    create = client.chat.completions.create

    async def spy(**kwargs):
        seen.append(list(kwargs["messages"]))
        return await create(**kwargs)

    client.chat.completions.create = spy

    async def on_event(ev):
        if ev.get("type") == "token":
            tokens.append(ev["text"])

    async def approve(*_a):
        return True

    asyncio.run(MiraBrain(cfg, memory, client=client).chat(question, on_event=on_event, on_confirm=approve))
    return executed, seen, "".join(tokens), memory


def test_trigger_matches_only_when_said_on_its_own():
    for text in ("Film zamanı", "hadi film zamanı!", "Hey Mira, film modu", "FİLM ZAMANI lütfen"):
        assert skills.match_skill(text, [FILM]) == FILM, text
    for text in ("film modu becerisini sil", "film zamanı geldi mi sence", "film modunu anlat", "", "mira"):
        assert skills.match_skill(text, [FILM]) is None, text


def test_teaching_prefix_is_not_part_of_the_trigger():
    assert skills.clean_triggers(["bidahakine bir şarkı aç", "Bundan sonra, iyi geceler", "bir şarkı aç"]) == [
        "bir şarkı aç",
        "iyi geceler",
    ]


def test_longest_then_newest_trigger_wins():
    short = {"id": 1, "name": "A", "triggers": ["şarkı aç"], "prompt": "a", "created_at": "2026-01-02"}
    long = {"id": 2, "name": "B", "triggers": ["bir şarkı aç"], "prompt": "b", "created_at": "2026-01-01"}
    newer = {"id": 3, "name": "C", "triggers": ["şarkı aç"], "prompt": "c", "created_at": "2026-01-03"}
    assert skills.match_skill("bir şarkı aç", [short, long, newer]) == long
    assert skills.match_skill("şarkı aç", [short, long, newer]) == newer


def test_teaching_is_told_apart_from_commands_and_complaints():
    for text in (
        "Film modu dediğimde sesi kıs",
        "bundan sonra iyi geceler dersem bilgisayarı uykuya al",
        "bidahakine bir şarkı aç dediğimi anladığın an spotifydan aç",
        "ofis deyince chrome'u aç",
    ):
        assert skills.is_teaching(text), text
    for text in ("Spotify'dan şarkı aç", "az önce film modu dediğimde açmadın", "film modu dediğimde neden olmadı", "film zamanı"):
        assert not skills.is_teaching(text), text


def test_old_database_gets_triggers_column(tmp_path):
    path = tmp_path / "memory.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE routines (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, prompt TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("INSERT INTO routines (name, prompt, created_at) VALUES ('Eski', 'x', '2026-01-01')")
    conn.commit()
    conn.close()
    memory = MemoryStore(path)
    assert [(r["name"], r["triggers"]) for r in memory.list_routines()] == [("Eski", [])]
    assert MemoryStore(path).list_routines()[0]["name"] == "Eski"  # ikinci açılışta da sorunsuz


def test_save_update_and_delete_ignore_turkish_case(tmp_path):
    cfg = _make_settings(tmp_path)
    memory = MemoryStore(cfg.db_path)
    before = len(memory.list_routines())

    def run(name, args):
        return json.loads(asyncio.run(execute_tool(name, args, memory, cfg)))

    saved = run("save_routine", {"name": "İyi Geceler", "prompt": "sesi kıs", "triggers": "iyi geceler, yatıyorum, İyi geceler"})
    assert saved["routine"]["triggers"] == ["iyi geceler", "yatıyorum"]
    run("save_routine", {"name": "iyi geceler", "prompt": "sesi kapat"})  # aynı beceri güncellenir, sözler korunur
    assert len(memory.list_routines()) == before + 1
    assert memory.list_routines()[-1]["prompt"] == "sesi kapat"
    assert memory.list_routines()[-1]["triggers"] == ["iyi geceler", "yatıyorum"]
    assert run("save_routine", {"name": "Boş", "prompt": "  "})["ok"] is False
    assert run("delete_routine", {"name": "yok böyle"})["ok"] is False
    assert run("delete_routine", {"name": "Yatıyorum"})["ok"] is True
    assert len(memory.list_routines()) == before


def test_changing_skills_needs_approval_after_reading_mail():
    assert needs_confirmation_after_untrusted("save_routine")
    assert needs_confirmation_after_untrusted("delete_routine")


def test_triggered_skill_is_given_to_the_model_and_obeys_its_platform(tmp_path, monkeypatch):
    rounds = [_call("play_music", {"query": "fragman", "platform": "youtube"}, "a"), DONE]
    executed, seen, _, _ = _run(
        tmp_path, monkeypatch, "film zamanı", rounds, saved=[("Film Modu", "YouTube'dan fragman aç", ["film zamanı"])]
    )
    note = seen[0][-1]
    assert note["role"] == "system" and "YouTube'dan fragman aç" in note["content"]
    assert "film zamanı" in seen[0][0]["content"]  # sistem talimatındaki beceri listesi
    assert executed == [("play_music", {"query": "fragman", "platform": "youtube"})]  # Spotify'a çevrilmedi


def test_teaching_saves_without_running_the_steps(tmp_path, monkeypatch):
    rounds = [
        _call("spotify_play", {"query": "lofi"}, "a"),
        _call("save_routine", {"name": "Odak", "prompt": "Spotify'dan lofi aç", "triggers": ["odak zamanı"]}, "b"),
        DONE,
    ]
    executed, _, text, _ = _run(tmp_path, monkeypatch, "odak zamanı dediğimde spotifydan lofi aç", rounds)
    assert [name for name, _ in executed] == ["save_routine"]
    assert text == "Tamam."


def test_claiming_to_learn_without_saving_is_retried(tmp_path, monkeypatch):
    rounds = [
        [_Chunk([_Choice(_Delta(content="Aklımda, öğrendim."))])],
        _call("save_routine", {"name": "Odak", "prompt": "lofi aç"}, "a"),
        DONE,
    ]
    executed, seen, text, _ = _run(tmp_path, monkeypatch, "odak dersem lofi aç", rounds)
    assert [name for name, _ in executed] == ["save_routine"]
    assert "save_routine" in seen[1][-1]["content"]
    assert text == "Tamam."  # kaydedilmeden söylenen "öğrendim" gösterilmez


def test_forgetting_and_mentions_are_detected():
    for text in ("film zamanı becerisini unut", "Film moduna ait kuralı sil", "o rutini kaldırır mısın"):
        assert skills.is_forgetting(text, [FILM]), text
    for text in ("film zamanını unutma", "notu sil", "film zamanı", "becerilerimi say"):
        assert not skills.is_forgetting(text, [FILM]), text
    assert skills.mentioned_skill("hadi film moduna geçelim", [FILM]) == FILM
    assert skills.mentioned_skill("bugün film izleyelim", [FILM]) is None


def test_claiming_to_forget_without_deleting_is_retried(tmp_path, monkeypatch):
    rounds = [
        [_Chunk([_Choice(_Delta(content="Film modu silindi."))])],
        _call("delete_routine", {"name": "Film Modu"}, "a"),
        DONE,
    ]
    executed, _, text, _ = _run(
        tmp_path, monkeypatch, "film modu becerisini unut", rounds, saved=[("Film Modu", "sesi kıs", ["film zamanı"])]
    )
    assert [name for name, _ in executed] == ["delete_routine"]
    assert text == "Tamam."


def test_triggered_skill_without_any_tool_is_retried(tmp_path, monkeypatch):
    rounds = [
        [_Chunk([_Choice(_Delta(content="Hazır, iyi seyirler."))])],
        _call("set_volume", {"level": 60}, "a"),
        DONE,
    ]
    executed, _, text, _ = _run(
        tmp_path, monkeypatch, "film zamanı", rounds, saved=[("Film Modu", "Sesi yüzde 60 yap", ["film zamanı"])]
    )
    assert [name for name, _ in executed] == ["set_volume"]
    assert text == "Tamam."


def test_teaching_question_is_shown_without_forcing_a_save(tmp_path, monkeypatch):
    ask = [_Chunk([_Choice(_Delta(content="Hangi şarkıyı açayım?"))])]
    executed, _, text, _ = _run(tmp_path, monkeypatch, "keyif dediğimde şarkı aç", [ask])
    assert executed == []
    assert text == "Hangi şarkıyı açayım?"


def test_ui_can_save_skills_and_profiles(tmp_path):
    """Gövde modelleri create_app içinde tanımlıyken bu istekler 422 dönüyordu."""
    from fastapi.testclient import TestClient

    from mira.server import create_app

    cfg = _make_settings(tmp_path)
    memory = MemoryStore(cfg.db_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, memory, client=_FakeOpenAI([])))
    with TestClient(app) as client:
        r = client.post("/api/routines", json={"name": "Ofis", "prompt": "not defteri aç", "triggers": ["ofis"]})
        assert r.status_code == 200 and r.json()["routine"]["triggers"] == ["ofis"]
        assert client.post("/api/routines", json={"name": " ", "prompt": "x"}).status_code == 400
        assert client.post("/api/profiles", json={"name": "Deneme", "apps": ["notepad"]}).status_code == 200
        assert any(x["name"] == "Ofis" for x in client.get("/api/memory").json()["routines"])
