"""Kendiliğinden haber verme: Mira sorulmadan önemli bir şey olduğunda söyler.

Kaynaklar (PROACTIVE_SOURCES, virgülle; varsayılan hepsi):
- calendar: takvimdeki etkinlik PROACTIVE_LEAD_MINUTES (varsayılan 10) dakika kala
- mail:     Gmail'in "önemli" saydığı yeni okunmamış mail (yalnızca gönderen ve konu söylenir)
- system:   pil azaldı (%15), disk doluyor (%5 boş kaldı)
- morning:  sabah ilk bağlantıda kısa günaydın özeti (07:00-11:00, günde bir kez)

Sessiz saatlerde (PROACTIVE_QUIET, varsayılan 23-08) yalnızca takvim uyarısı yazıyla gider, sesli
okunmaz. PROACTIVE=off hepsini kapatır. Her uyarı bir kez verilir (memory.notified tablosu).
Mail içeriği dışarıdan geldiği için hiçbir eyleme dönüştürülmez; yalnızca bilgi olarak okunur.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from mira.config import Settings, _as_bool
from mira.memory import MemoryStore

log = logging.getLogger("mira.proactive")

SOURCES = ("calendar", "mail", "system", "morning")
BroadcastFn = Callable[[dict[str, Any]], Awaitable[int | None]]
SpeakFn = Callable[[str], Awaitable[tuple[str, str]]]


def enabled() -> bool:
    return _as_bool(os.getenv("PROACTIVE"), True)


def sources() -> set[str]:
    raw = os.getenv("PROACTIVE_SOURCES", "").strip()
    if not raw:
        return set(SOURCES)
    return {s.strip().lower() for s in raw.split(",") if s.strip().lower() in SOURCES}


def lead_minutes() -> int:
    try:
        return max(1, min(120, int(os.getenv("PROACTIVE_LEAD_MINUTES", "10"))))
    except ValueError:
        return 10


def quiet_now(now: datetime | None = None) -> bool:
    raw = os.getenv("PROACTIVE_QUIET", "23-08").strip()
    try:
        start, end = (int(x) for x in raw.split("-", 1))
    except ValueError:
        return False
    h = (now or datetime.now()).hour
    return (start <= h or h < end) if start > end else (start <= h < end)


def _parse_dt(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt


def calendar_alerts(events: list[dict[str, Any]], now: datetime, lead: int) -> list[tuple[str, str]]:
    """(anahtar, söz) çiftleri: başlamasına `lead` dakika ya da daha az kalan, henüz başlamamış etkinlikler."""
    out = []
    for ev in events:
        start = (ev.get("start") or {}).get("dateTime")  # gün boyu etkinlikler için uyarı yok
        when = _parse_dt(start) if start else None
        if when is None:
            continue
        minutes = (when - now).total_seconds() / 60
        if 0 <= minutes <= lead:
            title = ev.get("summary") or "Bir etkinliğin"
            left = max(1, round(minutes))
            where = f", yer: {ev['location']}" if ev.get("location") else ""
            out.append((f"cal:{ev.get('id')}:{start}", f"{title} {left} dakika sonra başlıyor{where}."))
    return out


def system_alerts(battery: dict[str, Any] | None, disk_free_pct: float | None, today: str) -> list[tuple[str, str]]:
    out = []
    if battery and battery.get("percent") is not None and not battery.get("plugged"):
        pct = float(battery["percent"])
        if pct <= 15:
            out.append((f"bat:{today}:{int(pct // 5)}", f"Pil yüzde {int(pct)}'e düştü, şarja takmak isteyebilirsin."))
    if disk_free_pct is not None and disk_free_pct < 5:
        out.append((f"disk:{today}", f"Diskte yalnızca yüzde {disk_free_pct:.0f} boş yer kaldı. İstersen geçici dosyaları temizleyeyim."))
    return out


class Proactive:
    def __init__(
        self,
        memory: MemoryStore,
        settings: Settings,
        broadcast: BroadcastFn,
        listeners: Callable[[], int],
        speak: SpeakFn | None = None,
    ) -> None:
        self.memory = memory
        self.settings = settings
        self.broadcast = broadcast
        self.listeners = listeners
        self.speak = speak
        self._last_mail_check = datetime.min
        self._last_cal_check = datetime.min

    async def notify(self, key: str, text: str, kind: str, urgent: bool = False) -> bool:
        if self.memory.was_notified(key):
            return False
        quiet = quiet_now()
        if quiet and not urgent:
            return False
        audio_b64, mime = "", "audio/mpeg"
        if self.speak and not quiet:
            try:
                audio_b64, mime = await self.speak(text)
            except Exception as exc:
                log.warning("Bildirim sesi üretilemedi: %s", exc)
        delivered = await self.broadcast(
            {"type": "proactive", "kind": kind, "text": text, "audio_b64": audio_b64, "audio_mime": mime, "quiet": quiet}
        )
        if delivered is None or delivered > 0:
            self.memory.mark_notified(key)
            return True
        return False

    async def tick(self, now: datetime | None = None) -> int:
        """Zamanlayıcı dakikada bir çağırır. Kaç bildirim gittiğini döner."""
        if not enabled() or self.listeners() == 0:
            return 0
        now = now or datetime.now()
        src = sources()
        sent = 0
        if "calendar" in src and now - self._last_cal_check >= timedelta(minutes=2):
            self._last_cal_check = now
            for key, text in await self._calendar(now):
                sent += await self.notify(key, text, "calendar", urgent=True)
        if "mail" in src and now - self._last_mail_check >= timedelta(minutes=10):
            self._last_mail_check = now
            for key, text in await self._mail():
                sent += await self.notify(key, text, "mail")
        if "system" in src:
            for key, text in await self._system(now):
                sent += await self.notify(key, text, "system", urgent=True)
        if "morning" in src and 7 <= now.hour < 11:
            key = f"morning:{now.date().isoformat()}"
            if not self.memory.was_notified(key):
                text = await self._morning(now)
                if text:
                    sent += await self.notify(key, text, "morning")
        return sent

    async def _calendar(self, now: datetime) -> list[tuple[str, str]]:
        from mira.tools import google

        if not google.is_connected(self.settings):
            return []
        lead = lead_minutes()
        data, err = await google._request(
            self.settings,
            "GET",
            "https://www.googleapis.com/calendar/v3/calendars/primary/events",
            params={
                "timeMin": now.astimezone().isoformat(),
                "timeMax": (now + timedelta(minutes=lead + 1)).astimezone().isoformat(),
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": 10,
            },
        )
        if err or not isinstance(data, dict):
            return []
        return calendar_alerts(data.get("items") or [], now, lead)

    async def _mail(self) -> list[tuple[str, str]]:
        from mira.tools import google

        if not google.is_connected(self.settings):
            return []
        base = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
        data, err = await google._request(
            self.settings, "GET", base, params={"q": "is:unread is:important newer_than:1d", "maxResults": 5}
        )
        if err or not isinstance(data, dict):
            return []
        out = []
        for msg in data.get("messages") or []:
            key = f"mail:{msg.get('id')}"
            if self.memory.was_notified(key):
                continue
            meta, err = await google._request(
                self.settings, "GET", f"{base}/{msg['id']}", params={"format": "metadata", "metadataHeaders": ["From", "Subject"]}
            )
            if err or not isinstance(meta, dict):
                continue
            headers = {h.get("name"): h.get("value", "") for h in (meta.get("payload") or {}).get("headers", [])}
            sender = headers.get("From", "").split("<")[0].strip().strip('"') or "Biri"
            subject = " ".join(headers.get("Subject", "(konusuz)").split())[:120]
            out.append((key, f"{sender} sana önemli görünen bir mail attı: {subject}."))
        return out[:3]

    async def _system(self, now: datetime) -> list[tuple[str, str]]:
        import asyncio

        def read() -> tuple[dict[str, Any] | None, float | None]:
            import psutil

            bat = psutil.sensors_battery()
            battery = {"percent": bat.percent, "plugged": bat.power_plugged} if bat else None
            try:
                usage = psutil.disk_usage(os.getenv("SystemDrive", "C:") + "\\")
                free = 100 - usage.percent
            except Exception:
                free = None
            return battery, free

        try:
            battery, free = await asyncio.to_thread(read)
        except Exception:
            return []
        return system_alerts(battery, free, now.date().isoformat())

    async def _morning(self, now: datetime) -> str:
        reminders = [r for r in self.memory.list_reminders(include_done=False) if str(r.get("remind_at", "")).startswith(now.date().isoformat())]
        parts = ["Günaydın!"]
        if reminders:
            parts.append(f"Bugün {len(reminders)} hatırlatman var, ilki: {reminders[0]['text']}.")
        parts.append("Günün özetini istersen 'günaydın' demen yeter.")
        return " ".join(parts)
