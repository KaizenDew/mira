from __future__ import annotations

from typing import Any, Awaitable, Callable

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from mira.config import Settings
from mira.memory import MemoryStore
from mira.voice import synthesize_speech_b64

BroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]


class ReminderScheduler:
    def __init__(self, memory: MemoryStore, settings: Settings, broadcast: BroadcastFn) -> None:
        self.memory = memory
        self.settings = settings
        self.broadcast = broadcast
        self._scheduler = AsyncIOScheduler()

    def start(self) -> None:
        self._scheduler.add_job(self._check_due, "interval", seconds=15, id="check_reminders", replace_existing=True)
        self._scheduler.start()

    def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    async def _check_due(self) -> None:
        due = self.memory.get_due_reminders()
        for item in due:
            self.memory.mark_reminder_done(item["id"])
            spoken = f"Hatırlatma zamanı: {item['text']}"
            audio_b64 = ""
            audio_mime = "audio/mpeg"
            try:
                audio_b64, audio_mime = await synthesize_speech_b64(spoken, self.settings.tts_voice, self.settings.tts_rate)
            except Exception:
                pass
            await self.broadcast(
                {
                    "type": "reminder_due",
                    "id": item["id"],
                    "text": item["text"],
                    "remind_at": item["remind_at"],
                    "audio_b64": audio_b64,
                    "audio_mime": audio_mime,
                }
            )
