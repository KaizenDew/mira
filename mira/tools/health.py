"""Google Health API v4 (salt okunur): adım, mesafe, kalori, nabız, uyku, kilo.

Google bağlantısı `google.py` ile ortaktır. Veri yoksa sıfır uydurulmaz, "veri yok" denir.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Any

from mira.config import Settings
from mira.tools import google

BASE = "https://health.googleapis.com/v4/users/me/dataTypes"
MAX_ROLLUP_DAYS = 14  # kalori ve nabız için API sınırı


def _days(value: Any, default: int, top: int) -> int:
    try:
        return max(1, min(int(value or default), top))
    except (TypeError, ValueError):
        return default


def _num(value: Any) -> float | None:
    """API int64 alanlarını metin olarak döner."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _civil(day: date) -> dict[str, Any]:
    return {"date": {"year": day.year, "month": day.month, "day": day.day}}


def _day_text(value: dict[str, Any]) -> str:
    try:
        return date(int(value["year"]), int(value["month"]), int(value["day"])).isoformat()
    except (KeyError, TypeError, ValueError):
        return ""


def _local(timestamp: str) -> str:
    try:
        return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
    except (AttributeError, ValueError):
        return ""


async def _daily(
    settings: Settings | None, data_type: str, days: int
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Bugün dahil son `days` günün günlük toplamları."""
    today = date.today()
    body = {
        "range": {"start": _civil(today - timedelta(days=days - 1)), "end": _civil(today + timedelta(days=1))},
        "windowSizeDays": 1,
    }
    data, err = await google._request(settings, "POST", f"{BASE}/{data_type}/dataPoints:dailyRollUp", json_body=body)
    if err:
        return [], err
    return data.get("rollupDataPoints", []), None


async def _points(
    settings: Settings | None, data_type: str, filter_text: str, page_size: int
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Farklı kaynaklardan gelen kayıtları birleştirilmiş (reconcile) hâliyle okur."""
    data, err = await google._request(
        settings, "GET", f"{BASE}/{data_type}/dataPoints:reconcile",
        params={"filter": filter_text, "pageSize": page_size},
    )
    if err:
        return [], err
    return data.get("dataPoints", []), None


def _since(days: int) -> str:
    return (date.today() - timedelta(days=days - 1)).isoformat()


async def health_activity(days: int = 1, settings: Settings | None = None) -> dict[str, Any]:
    days = _days(days, 1, MAX_ROLLUP_DAYS)
    metrics = (
        # (veri türü, yanıt alanı, değer alanı, çıktı adı, çarpan, ondalık)
        ("steps", "steps", "countSum", "steps", 1.0, 0),
        ("distance", "distance", "millimetersSum", "distance_km", 1e-6, 2),
        ("total-calories", "totalCalories", "kcalSum", "total_kcal", 1.0, 0),
    )
    replies = await asyncio.gather(*[_daily(settings, m[0], days) for m in metrics])
    table: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for (data_type, key, field, out, factor, digits), (points, err) in zip(metrics, replies):
        if err:
            errors.append(f"{data_type}: {err.get('error', '')}")
            continue
        for point in points:
            day = _day_text((point.get("civilStartTime") or {}).get("date") or {})
            value = _num((point.get(key) or {}).get(field))
            if day and value is not None:
                scaled = round(value * factor, digits)
                table.setdefault(day, {})[out] = int(scaled) if digits == 0 else scaled
    if len(errors) == len(metrics):
        return replies[0][1] or {"ok": False}
    result: dict[str, Any] = {
        "ok": True,
        "today": date.today().isoformat(),
        "days": [{"date": d, **table[d]} for d in sorted(table, reverse=True)],
    }
    if not table:
        result["note"] = "Bu dönem için Google Health'te hareket verisi yok."
    if errors:
        result["errors"] = errors
    return result


async def health_heart(days: int = 7, settings: Settings | None = None) -> dict[str, Any]:
    days = _days(days, 7, MAX_ROLLUP_DAYS)
    (rates, rate_err), (resting, rest_err) = await asyncio.gather(
        _daily(settings, "heart-rate", days),
        _points(settings, "daily-resting-heart-rate", f'daily_resting_heart_rate.date >= "{_since(days)}"', 100),
    )
    if rate_err and rest_err:
        return rate_err
    table: dict[str, dict[str, Any]] = {}
    for point in rates:
        day = _day_text((point.get("civilStartTime") or {}).get("date") or {})
        values = point.get("heartRate") or {}
        for field, out in (("beatsPerMinuteAvg", "avg_bpm"), ("beatsPerMinuteMin", "min_bpm"), ("beatsPerMinuteMax", "max_bpm")):
            value = _num(values.get(field))
            if day and value is not None:
                table.setdefault(day, {})[out] = round(value)
    for point in resting:
        item = point.get("dailyRestingHeartRate") or {}
        day, value = _day_text(item.get("date") or {}), _num(item.get("beatsPerMinute"))
        if day and value is not None:
            table.setdefault(day, {})["resting_bpm"] = round(value)
    result: dict[str, Any] = {"ok": True, "days": [{"date": d, **table[d]} for d in sorted(table, reverse=True)]}
    if not table:
        result["note"] = "Bu dönem için Google Health'te nabız verisi yok."
    errors = [e.get("error", "") for e in (rate_err, rest_err) if e]
    if errors:
        result["errors"] = errors
    return result


async def health_sleep(days: int = 3, settings: Settings | None = None) -> dict[str, Any]:
    days = _days(days, 3, 30)
    points, err = await _points(settings, "sleep", f'sleep.interval.civil_end_time >= "{_since(days)}"', 25)
    if err:
        return err
    nights = []
    for point in points:
        sleep = point.get("sleep") or {}
        interval, summary = sleep.get("interval") or {}, sleep.get("summary") or {}
        if not interval.get("endTime"):
            continue
        night: dict[str, Any] = {"start": _local(interval.get("startTime", "")), "end": _local(interval["endTime"])}
        for field, out in (("minutesAsleep", "asleep_minutes"), ("minutesAwake", "awake_minutes"), ("minutesInSleepPeriod", "in_bed_minutes")):
            value = _num(summary.get(field))
            if value is not None:
                night[out] = int(value)
        stages = {
            s.get("type", "").lower(): int(_num(s.get("minutes")) or 0)
            for s in summary.get("stagesSummary") or []
            if s.get("type")
        }
        if stages:
            night["stage_minutes"] = stages
        nights.append((interval["endTime"], night))
    nights.sort(key=lambda pair: pair[0], reverse=True)
    result: dict[str, Any] = {"ok": True, "count": len(nights), "sleeps": [n for _, n in nights]}
    if not nights:
        result["note"] = "Bu dönem için Google Health'te uyku kaydı yok."
    return result


async def health_weight(days: int = 90, settings: Settings | None = None) -> dict[str, Any]:
    days = _days(days, 90, 365)
    points, err = await _points(settings, "weight", f'weight.sample_time.civil_time >= "{_since(days)}"', 200)
    if err:
        return err
    records = []
    for point in points:
        item = point.get("weight") or {}
        grams, when = _num(item.get("weightGrams")), (item.get("sampleTime") or {}).get("physicalTime", "")
        if grams is not None and when:
            records.append((when, {"time": _local(when), "kg": round(grams / 1000, 1)}))
    records.sort(key=lambda pair: pair[0], reverse=True)
    result: dict[str, Any] = {"ok": True, "count": len(records), "records": [r for _, r in records[:20]]}
    if not records:
        result["note"] = "Bu dönem için Google Health'te kilo kaydı yok."
    return result
