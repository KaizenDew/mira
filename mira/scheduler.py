from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from mira.config import Settings
from mira.memory import MemoryStore
from mira.voice import synthesize_speech_b64

# Döner: hatırlatmanın ulaştığı istemci sayısı
BroadcastFn = Callable[[dict[str, Any]], Awaitable[int | None]]
ListenersFn = Callable[[], int]

log = logging.getLogger("mira.scheduler")


class ReminderScheduler:
    """Zamanı gelen hatırlatmaları açık HUD/telefon bağlantılarına iletir.

    Hiçbir istemci bağlı değilken hatırlatma kapatılmaz: bir istemci bağlandığında
    (geç kaldığı belirtilerek) yine iletilir. Önceden "yapıldı" işaretlenip sessizce
    kayboluyordu.
    """

    def __init__(
        self,
        memory: MemoryStore,
        settings: Settings,
        broadcast: BroadcastFn,
        listeners: ListenersFn | None = None,
    ) -> None:
        self.memory = memory
        self.settings = settings
        self.broadcast = broadcast
        self.listeners = listeners
        self._scheduler = AsyncIOScheduler()

    def start(self) -> None:
        self._scheduler.add_job(self._check_due, "interval", seconds=15, id="check_reminders", replace_existing=True)
        self._scheduler.start()

    def every(self, seconds: int, fn: Callable[[], Awaitable[Any]], job_id: str, first_delay: int = 30) -> None:
        """Arka plan bakım işi (özet, yedek, istatistik temizliği). Hatası diğer işleri durdurmaz."""

        async def guarded() -> None:
            try:
                await fn()
            except Exception as exc:
                log.warning("Arka plan işi '%s' başarısız: %s", job_id, exc)

        from datetime import datetime, timedelta

        self._scheduler.add_job(
            guarded,
            "interval",
            seconds=seconds,
            id=job_id,
            replace_existing=True,
            next_run_time=datetime.now() + timedelta(seconds=first_delay),
            max_instances=1,
            coalesce=True,
        )

    def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    async def _check_due(self) -> None:
        if self.listeners is not None and self.listeners() == 0:
            return  # dinleyen yok: hatırlatmalar bekler, kaybolmaz
        for item in self.memory.get_due_reminders():
            spoken = f"Hatırlatma zamanı: {item['text']}"
            audio_b64 = ""
            audio_mime = "audio/mpeg"
            try:
                audio_b64, audio_mime = await synthesize_speech_b64(spoken, self.settings.tts_voice, self.settings.tts_rate)
            except Exception as exc:
                log.warning("Hatırlatma sesi üretilemedi (%s); yalnızca yazı gönderiliyor.", exc)
            delivered = await self.broadcast(
                {
                    "type": "reminder_due",
                    "id": item["id"],
                    "text": item["text"],
                    "remind_at": item["remind_at"],
                    "audio_b64": audio_b64,
                    "audio_mime": audio_mime,
                }
            )
            # Eski tip yayın fonksiyonu (None döner) iletmiş sayılır
            if delivered is None or delivered > 0:
                self.memory.mark_reminder_done(item["id"])
