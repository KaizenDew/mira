"""Takvim etkinliklerini gün gün düzenler: hem ekrandaki takvim hem de Mira'nın anlatımı bunu kullanır.

Gün adları, "bugün/yarın" ve çakışmalar burada hesaplanır; model tarih hesabı yapmak zorunda kalmaz.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

WEEKDAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
MONTHS = (
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
)
MAX_VIEW_DAYS = 14


def _local(value: str) -> datetime | None:
    """ISO zamanını bilgisayarın yerel saatine (saat dilimi bilgisi olmadan) çevirir."""
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
    except (AttributeError, ValueError):
        return None


def _span(event: dict[str, Any]) -> tuple[datetime, datetime] | None:
    if event.get("all_day"):
        try:
            first = date.fromisoformat(event["start"])
            last = date.fromisoformat(event["end"]) if event.get("end") else first + timedelta(days=1)
        except (KeyError, ValueError):
            return None
        return datetime.combine(first, time.min), datetime.combine(max(last, first + timedelta(days=1)), time.min)
    begin = _local(event.get("start", ""))
    if begin is None:
        return None
    finish = _local(event.get("end", "")) or begin
    return begin, max(finish, begin)


def _day_label(day: date, today: date) -> str:
    extra = {0: " (bugün)", 1: " (yarın)", -1: " (dün)"}.get((day - today).days, "")
    return f"{WEEKDAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]}{extra}"


def build_view(events: list[dict[str, Any]], first: date, days: int, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now()
    today = now.date()
    spans = [(event, span) for event in events if (span := _span(event))]
    upcoming = sorted((b, i) for i, (e, (b, _)) in enumerate(spans) if b > now and not e.get("all_day"))
    next_index = upcoming[0][1] if upcoming else None

    out_days: list[dict[str, Any]] = []
    conflicts: list[str] = []
    for offset in range(max(1, min(days, MAX_VIEW_DAYS))):
        day = first + timedelta(days=offset)
        day_start, day_end = datetime.combine(day, time.min), datetime.combine(day + timedelta(days=1), time.min)
        items = []
        for index, (event, (begin, finish)) in enumerate(spans):
            # Bitişi tam gece yarısı olan etkinlik ertesi güne taşmaz
            if not (begin < day_end and (finish > day_start or begin >= day_start)):
                continue
            all_day = bool(event.get("all_day"))
            items.append(
                {
                    "id": event.get("event_id", ""),
                    "title": event.get("title", ""),
                    "location": event.get("location", ""),
                    "all_day": all_day,
                    "start": "" if all_day else max(begin, day_start).strftime("%H:%M"),
                    "end": "" if all_day else ("24:00" if finish >= day_end else finish.strftime("%H:%M")),
                    "past": finish <= now,
                    "now": not all_day and begin <= now < finish,
                    "next": index == next_index and begin.date() == day,
                    "conflict": False,
                    "_begin": begin,
                    "_end": finish,
                }
            )
        items.sort(key=lambda i: (not i["all_day"], i["_begin"], i["title"]))
        timed = [i for i in items if not i["all_day"]]
        for position, a in enumerate(timed):
            for b in timed[position + 1 :]:
                if b["_begin"] < a["_end"] and a["_begin"] < b["_end"]:
                    a["conflict"] = b["conflict"] = True
                    conflicts.append(f"{WEEKDAYS[day.weekday()]}: '{a['title']}' ile '{b['title']}' çakışıyor")
        for item in items:
            del item["_begin"], item["_end"]
        out_days.append(
            {
                "date": day.isoformat(),
                "weekday": WEEKDAYS[day.weekday()],
                "day": day.day,
                "month": MONTHS[day.month - 1],
                "label": _day_label(day, today),
                "today": day == today,
                "events": items,
            }
        )
    return {
        "start": first.isoformat(),
        "days": out_days,
        "total": len(spans),
        "conflicts": list(dict.fromkeys(conflicts)),
    }


def _line(item: dict[str, Any]) -> str:
    when = "tüm gün" if item["all_day"] else f"{item['start']}-{item['end']}"
    place = f" ({item['location']})" if item["location"] else ""
    state = " [bitti]" if item["past"] else " [şu an]" if item["now"] else " [sıradaki]" if item["next"] else ""
    return f"{when} {item['title']}{place}{state}"


def narration_outline(view: dict[str, Any]) -> dict[str, Any]:
    """Modelin anlatımda kullanacağı hazır döküm."""
    return {
        "by_day": [{"day": d["label"], "items": [_line(i) for i in d["events"]]} for d in view["days"]],
        "conflicts": view["conflicts"],
    }


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())
