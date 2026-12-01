from __future__ import annotations

import asyncio
import json
import os
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from mira import backup, recall
from mira.brain import MiraBrain
from mira.memory import MemoryStore
from mira.server import create_app
from mira.tools import execute_tool, needs_confirmation
from tests.test_mira import _FakeOpenAI, _make_settings


def _fill(mem: MemoryStore, n: int, word: str = "kahve") -> None:
    for i in range(n):
        mem.add_message("user" if i % 2 == 0 else "assistant", f"mesaj {i} {word if i == 3 else 'selam'}")


class _SummaryClient:
    """chat.completions.create(stream=False) taklidi: verilen özetleri sırayla döner."""

    def __init__(self, texts: list[str] | Exception) -> None:
        self.texts = texts
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.texts, Exception):
            raise self.texts
        text = self.texts.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


# ---------------------------------------------------------------- geçmişte arama


def test_search_history_finds_messages_and_summaries(tmp_path: Path):
    mem = MemoryStore(tmp_path / "m.db")
    mem.add_message("user", "Yarın dişçi randevum var, unutma")
    mem.add_message("assistant", "Tamam, not ettim.")
    mem.add_summary(1, 2, "2026-11-20T10:00:00", "2026-11-20T10:05:00", "Kullanıcı Antalya'da otel arıyordu.")
    found = mem.search_history("dişçi")
    assert [f["kind"] for f in found] == ["message"] and "dişçi" in found[0]["text"]
    assert mem.search_history("antalya otel")[0]["kind"] == "summary"
    assert mem.search_history("randev")  # önek araması
    assert mem.search_history("??") == []  # yalnızca noktalama


def test_fts_index_built_for_existing_database(tmp_path: Path):
    import sqlite3

    db = tmp_path / "eski.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("INSERT INTO messages (role, content, created_at) VALUES ('user', 'eski bisiklet konusu', '2026-01-01T00:00:00')")
    conn.commit()
    conn.close()
    mem = MemoryStore(db)
    assert mem.search_history("bisiklet")


def test_deleted_messages_leave_index(tmp_path: Path):
    mem = MemoryStore(tmp_path / "m.db")
    mem.add_message("user", "gizli plan zürafa")
    mem.clear_messages()
    assert mem.search_history("zürafa") == []


def test_forget_conversations_tool_needs_confirmation(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    mem.add_message("user", "merhaba")
    mem.add_summary(1, 1, "2026-01-01T00:00:00", "2026-01-01T00:00:00", "özet")
    assert needs_confirmation("forget_conversations", "balanced")[0]
    out = json.loads(asyncio.run(execute_tool("forget_conversations", {}, mem, cfg)))
    assert out["deleted"] == {"messages": 1, "summaries": 1}
    assert mem.recent_summaries() == []


def test_search_tool(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    mem.add_message("user", "Kedimin adı Pamuk")
    out = json.loads(asyncio.run(execute_tool("search_conversations", {"query": "pamuk"}, mem, cfg)))
    assert out["ok"] and out["count"] == 1
    assert json.loads(asyncio.run(execute_tool("search_conversations", {}, mem, cfg)))["ok"] is False


# ---------------------------------------------------------------- özetleme


def test_summarize_only_old_messages_in_batches(tmp_path: Path):
    mem = MemoryStore(tmp_path / "m.db")
    _fill(mem, 30)
    assert mem.pending_summary_messages(keep_recent=20) == []  # 10 eski mesaj: henüz az
    _fill(mem, 20)
    client = _SummaryClient(["<think>x</think>Kullanıcı kahveyi seviyor."])
    assert asyncio.run(recall.summarize_pending(mem, client, "m")) == 1
    summary = mem.recent_summaries()[0]
    assert summary["summary"] == "Kullanıcı kahveyi seviyor."
    assert "Kullanıcı: mesaj 0" in client.calls[0]["messages"][1]["content"]
    # Aynı mesajlar ikinci kez özetlenmez
    assert asyncio.run(recall.summarize_pending(mem, client, "m")) == 0


def test_summarize_stops_on_model_error(tmp_path: Path):
    mem = MemoryStore(tmp_path / "m.db")
    _fill(mem, 60)
    assert asyncio.run(recall.summarize_pending(mem, _SummaryClient(RuntimeError("kota")), "m")) == 0
    assert mem.recent_summaries() == []


def test_prompt_block_skips_empty_summaries_and_reaches_system_prompt(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    mem.add_summary(1, 5, "2026-11-01T09:00:00", "2026-11-01T09:10:00", "Önemli bir şey konuşulmadı.")
    assert recall.prompt_block(mem) == ""
    mem.add_summary(6, 9, "2026-11-02T09:00:00", "2026-11-02T09:10:00", "Kullanıcı maratona hazırlanıyor.")
    prompt = MiraBrain(cfg, mem, client=_FakeOpenAI([]))._build_system_prompt()
    assert "2026-11-02: Kullanıcı maratona hazırlanıyor." in prompt and "uygulama" in prompt


# ---------------------------------------------------------------- istatistik


def test_tool_stats_recorded_without_arguments(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    asyncio.run(execute_tool("add_note", {"title": "t", "content": "çok gizli içerik"}, mem, cfg))
    asyncio.run(execute_tool("delete_note", {"note_id": "abc"}, mem, cfg))
    asyncio.run(execute_tool("yok_boyle_arac", {}, mem, cfg))
    stats = mem.usage_stats(7)
    by_name = {t["name"]: t for t in stats["tools"]}
    assert by_name["add_note"]["errors"] == 0 and by_name["delete_note"]["errors"] == 1
    assert stats["totals"]["tool_calls"] == 3 and stats["totals"]["tool_errors"] == 2
    assert "gizli" not in json.dumps(stats, ensure_ascii=False)
    assert stats["per_day"][0]["calls"] == 3


def test_model_stats_percentiles(tmp_path: Path):
    mem = MemoryStore(tmp_path / "m.db")
    for ms in (100, 200, 300, 400, 5000):
        mem.record_model_call("nemo", True, ms * 2, ms)
    mem.record_model_call("nemo", False, 50, None)
    m = mem.usage_stats(1)["models"][0]
    assert m["calls"] == 6 and m["errors"] == 1
    assert m["first_token_p50"] == 300 and m["first_token_p95"] == 5000


def test_brain_records_model_latency(tmp_path: Path):
    from tests.test_mira import _Choice, _Chunk, _Delta

    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    brain = MiraBrain(cfg, mem, client=_FakeOpenAI([[_Chunk([_Choice(_Delta(content="Merhaba!"))])]]))

    async def on_event(_e):
        pass

    async def on_confirm(*_a):
        return True

    asyncio.run(brain.chat("selam", on_event, on_confirm))
    m = mem.usage_stats(1)["models"][0]
    assert m["calls"] == 1 and m["errors"] == 0 and m["first_token_p50"] is not None


def test_prune_stats(tmp_path: Path):
    import sqlite3

    mem = MemoryStore(tmp_path / "m.db")
    mem.record_tool_call("a", True, 1)
    with sqlite3.connect(mem.db_path) as conn:
        conn.execute("UPDATE tool_stats SET at = '2000-01-01T00:00:00'")
    mem.prune_stats(30)
    assert mem.usage_stats(30)["totals"]["tool_calls"] == 0


# ---------------------------------------------------------------- yedek


def test_backup_excludes_secrets_by_default_and_prunes(tmp_path: Path, monkeypatch):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    mem.add_note("Liste", "süt")
    (cfg.data_dir / "google_token.json").write_text('{"refresh_token": "gizli"}', encoding="utf-8")
    monkeypatch.setenv("BACKUP_KEEP", "2")
    folder = tmp_path / "yedek"
    first = backup.create_backup(cfg, folder)
    assert first["ok"] and first["files"] == ["memory.db"]
    with zipfile.ZipFile(first["file"]) as zf:
        assert "google_token.json" not in zf.namelist()
        restored = tmp_path / "restored.db"
        restored.write_bytes(zf.read("memory.db"))
    assert MemoryStore(restored).list_notes()[0]["content"] == "süt"

    # Aynı saniyede iki yedek aynı adı almasın diye eski dosyaların adı değiştirilir
    for i, path in enumerate(backup.list_backups(folder)):
        path.rename(folder / f"{backup.PREFIX}2000010{i}-000000.zip")
    backup.create_backup(cfg, folder)
    for i, path in enumerate(backup.list_backups(folder)):
        path.rename(folder / f"{backup.PREFIX}2000020{i}-000000.zip")
    third = backup.create_backup(cfg, folder, include_secrets=True)
    assert "google_token.json" in third["files"]
    assert len(backup.list_backups(folder)) == 2 and third["removed_old"] == 1


def test_backup_due_logic(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    MemoryStore(cfg.db_path)
    folder = tmp_path / "y"
    assert backup.due(folder)
    made = Path(backup.create_backup(cfg, folder)["file"])
    assert not backup.due(folder)
    old = time.time() - 25 * 3600
    os.utime(made, (old, old))
    assert backup.due(folder)


def test_backup_failure_is_reported(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    MemoryStore(cfg.db_path)
    blocker = tmp_path / "dosya"
    blocker.write_text("x")
    out = backup.create_backup(cfg, blocker / "alt")
    assert out["ok"] is False and "Yedek alınamadı" in out["error"]


def test_backup_default_folder_respects_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "x"))
    assert backup.backup_dir() == tmp_path / "x"


# ---------------------------------------------------------------- sunucu uçları


def test_stats_and_backup_endpoints(tmp_path: Path):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, mem, client=_FakeOpenAI([])))
    with TestClient(app) as client:
        mem.record_tool_call("open_app", True, 12)
        stats = client.get("/api/stats?days=7").json()
        assert stats["totals"]["tool_calls"] == 1 and stats["server"]["model"] == cfg.nvidia_model
        assert stats["backup"]["count"] == 0
        made = client.post("/api/backup", headers={"Origin": "http://127.0.0.1:8765"}).json()
        assert made["ok"] and Path(made["file"]).parent == tmp_path / "backups"
        assert client.get("/api/backup").json()["count"] == 1
        # Başka bir siteden gelen yedek isteği reddedilir
        assert client.post("/api/backup", headers={"Origin": "https://kotu.example"}).status_code == 403


def test_chat_system_prompt_stays_identical_so_servers_can_cache_it(tmp_path: Path):
    """Saat ve mesaja göre seçilen anılar sabit sistem isteminde değil, kullanıcı mesajından hemen önceki notta."""
    from unittest import mock

    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    brain = MiraBrain(cfg, mem, client=_FakeOpenAI([]))
    with mock.patch("mira.brain.datetime") as dt:
        dt.now.return_value.strftime.return_value = "01.12.2026 09:00 (Tuesday)"
        first = brain._build_system_prompt(with_context=False)
        note = brain._turn_context("kahve")
        dt.now.return_value.strftime.return_value = "01.12.2026 23:59 (Tuesday)"
        assert brain._build_system_prompt(with_context=False) == first
    assert "09:00" in note and "09:00" not in first
    assert "09:00" not in brain._build_system_prompt() and "Şu anki tarih/saat:" in brain._build_system_prompt()
