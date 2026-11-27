"""Hatırlatıcılar: zamanı gelen hatırlatma kimse dinlemiyorken kaybolmamalı."""

from __future__ import annotations

import asyncio

from mira import scheduler as scheduler_mod
from mira.memory import MemoryStore
from mira.scheduler import ReminderScheduler
from tests.test_mira import _make_settings

PAST = "2020-01-01T09:00:00"
FUTURE = "2999-01-01T09:00:00"


def _setup(tmp_path, monkeypatch, delivered=1, listeners=1, tts_fails=False):
    cfg = _make_settings(tmp_path)
    memory = MemoryStore(cfg.db_path)
    sent: list[dict] = []

    async def broadcast(payload):
        sent.append(payload)
        return delivered

    async def fake_tts(text, voice, rate):
        if tts_fails:
            raise RuntimeError("tts yok")
        return "QUJD", "audio/mpeg"

    monkeypatch.setattr(scheduler_mod, "synthesize_speech_b64", fake_tts)
    sched = ReminderScheduler(memory, cfg, broadcast, listeners=lambda: listeners)
    return sched, memory, sent


def _pending(memory):
    return [r["text"] for r in memory.list_reminders(include_done=False)]


def test_due_reminder_is_delivered_and_closed(tmp_path, monkeypatch):
    sched, memory, sent = _setup(tmp_path, monkeypatch)
    memory.add_reminder("Su iç", PAST)
    memory.add_reminder("Sonra", FUTURE)
    asyncio.run(sched._check_due())
    assert [p["text"] for p in sent] == ["Su iç"]
    assert sent[0]["type"] == "reminder_due" and sent[0]["audio_b64"] == "QUJD"
    assert _pending(memory) == ["Sonra"]


def test_reminder_waits_when_nobody_is_listening(tmp_path, monkeypatch):
    sched, memory, sent = _setup(tmp_path, monkeypatch, listeners=0)
    memory.add_reminder("Toplantı", PAST)
    asyncio.run(sched._check_due())
    assert sent == [] and _pending(memory) == ["Toplantı"]

    sched.listeners = lambda: 1  # HUD açıldı
    asyncio.run(sched._check_due())
    assert [p["text"] for p in sent] == ["Toplantı"] and _pending(memory) == []


def test_reminder_stays_pending_if_delivery_fails(tmp_path, monkeypatch):
    sched, memory, sent = _setup(tmp_path, monkeypatch, delivered=0)
    memory.add_reminder("İlaç", PAST)
    asyncio.run(sched._check_due())
    assert len(sent) == 1 and _pending(memory) == ["İlaç"]


def test_reminder_is_sent_without_audio_when_tts_fails(tmp_path, monkeypatch):
    sched, memory, sent = _setup(tmp_path, monkeypatch, tts_fails=True)
    memory.add_reminder("Ara", PAST)
    asyncio.run(sched._check_due())
    assert sent[0]["audio_b64"] == "" and _pending(memory) == []


def test_reminder_is_not_sent_twice(tmp_path, monkeypatch):
    sched, memory, sent = _setup(tmp_path, monkeypatch)
    memory.add_reminder("Bir kez", PAST)
    asyncio.run(sched._check_due())
    asyncio.run(sched._check_due())
    assert len(sent) == 1


def test_legacy_broadcast_without_count_still_closes(tmp_path, monkeypatch):
    sched, memory, _ = _setup(tmp_path, monkeypatch)

    async def legacy(payload):
        return None

    sched.broadcast = legacy
    sched.listeners = None
    memory.add_reminder("Eski", PAST)
    asyncio.run(sched._check_due())
    assert _pending(memory) == []


def test_scheduler_starts_and_stops(tmp_path, monkeypatch):
    sched, _, _ = _setup(tmp_path, monkeypatch)

    async def run():
        sched.start()
        assert sched._scheduler.get_job("check_reminders") is not None
        sched.shutdown()

    asyncio.run(run())
    sched.shutdown()  # ikinci kez çağırmak sorun çıkarmaz
