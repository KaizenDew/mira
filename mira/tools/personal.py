from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import httpx

from mira.config import Settings
from mira.memory import MemoryStore


async def get_weather(city: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(f"https://wttr.in/{city}?format=%C+%t,+hissedilen+%f&lang=tr")
            if resp.status_code == 200:
                return resp.text.strip()
    except Exception:
        pass
    return "Hava durumu şu an alınamadı"


def add_reminder_smart(
    memory: MemoryStore,
    text: str,
    remind_at: str | None = None,
    in_minutes: int | None = None,
) -> dict[str, Any]:
    if in_minutes is not None:
        dt = datetime.now() + timedelta(minutes=max(1, int(in_minutes)))
        iso = dt.isoformat(timespec="seconds")
    elif remind_at:
        try:
            dt = datetime.fromisoformat(remind_at.strip())
            iso = dt.isoformat(timespec="seconds")
        except ValueError:
            return {"ok": False, "error": "Geçersiz tarih formatı. Örnek: 2026-11-25T14:30:00"}
    else:
        return {"ok": False, "error": "in_minutes veya remind_at değerlerinden biri gerekli."}

    rec = memory.add_reminder(text=text, remind_at_iso=iso)
    return {"ok": True, "reminder": rec}


async def morning_briefing(memory: MemoryStore, settings: Settings, city: str | None = None) -> dict[str, Any]:
    target_city = (city or settings.default_city).strip()
    weather = await get_weather(target_city)
    reminders = memory.list_reminders(include_done=False)[:5]
    notes = memory.list_notes(limit=5)
    now = datetime.now()
    return {
        "ok": True,
        "date_time": now.strftime("%d.%m.%Y %H:%M"),
        "city": target_city,
        "weather": weather,
        "pending_reminders": reminders,
        "recent_notes": notes,
    }
