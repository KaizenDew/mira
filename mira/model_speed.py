"""Seçilen sohbet modeli yavaşsa kullanıcıya söylemek için kısa özet.

`model_stats` tablosundaki son çağrılara (son 24 saatte en fazla 10) bakar: ilk kelimenin
gelme süresinin ortancası ve başarısız çağrı oranı. Ağa çıkmaz; yalnızca kayıtlı ölçümleri okur.
"""

from __future__ import annotations

from statistics import median
from typing import Any

SLOW_FIRST_TOKEN_MS = 15_000
FAIL_RATE = 0.30
MIN_SAMPLES = 4
WINDOW_HOURS = 24
WINDOW_CALLS = 10


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Çağrı satırlarından (ok, first_token_ms, duration_ms) özet."""
    calls = len(rows)
    fails = sum(1 for r in rows if not r.get("ok"))
    # İlk kelime ölçülemediyse (akışsız cevap) toplam süre yerine geçer
    times = [
        int(r["first_token_ms"] if r.get("first_token_ms") is not None else r.get("duration_ms") or 0)
        for r in rows
        if r.get("ok")
    ]
    return {
        "calls": calls,
        "fail_rate": round(fails / calls, 2) if calls else 0.0,
        "median_first_token_ms": int(median(times)) if times else None,
    }


def is_slow(summary: dict[str, Any]) -> bool:
    if summary["calls"] < MIN_SAMPLES:
        return False
    if summary["fail_rate"] >= FAIL_RATE:
        return True
    ft = summary["median_first_token_ms"]
    return ft is not None and ft > SLOW_FIRST_TOKEN_MS


def _clearly_faster(other: dict[str, Any], primary: dict[str, Any]) -> bool:
    """Öneri yalnızca yeterince ölçülmüş, hatasız sayılır ve en az iki kat hızlı modele yapılır."""
    if other["calls"] < MIN_SAMPLES or other["fail_rate"] >= FAIL_RATE / 2:
        return False
    oft = other["median_first_token_ms"]
    if oft is None or oft > SLOW_FIRST_TOKEN_MS:
        return False
    pft = primary["median_first_token_ms"]
    if primary["fail_rate"] >= FAIL_RATE and (pft is None or pft <= oft):
        return True  # asıl dert hata oranıysa hızlı ve sağlam olan yeter
    return pft is not None and oft * 2 <= pft


def slow_model_hint(memory: Any, candidates: list[tuple[str, str, str]]) -> dict[str, Any] | None:
    """candidates: (sağlayıcı kimliği, sağlayıcı adı, model) sırası; ilki seçili model.

    Seçili model yavaşsa {"model", "provider", "median_first_token_s", "fail_rate", "calls",
    "faster": {"model", "provider", "median_first_token_s"} | None} döner, değilse None.
    """
    if not candidates:
        return None
    models = [c[2] for c in candidates]
    try:
        stats = memory.recent_model_calls(models, hours=WINDOW_HOURS, limit=WINDOW_CALLS)
    except Exception:
        return None
    pid, label, model = candidates[0]
    primary = summarize(stats.get(model, []))
    if not is_slow(primary):
        return None
    faster = None
    best = None
    for _opid, olabel, omodel in candidates[1:]:
        if omodel == model:
            continue
        other = summarize(stats.get(omodel, []))
        if _clearly_faster(other, primary) and (best is None or other["median_first_token_ms"] < best["median_first_token_ms"]):
            best = other
            faster = {"model": omodel, "provider": olabel, "median_first_token_s": round(other["median_first_token_ms"] / 1000)}
    ft = primary["median_first_token_ms"]
    return {
        "model": model,
        "provider": label,
        "provider_id": pid,
        "median_first_token_s": round(ft / 1000) if ft is not None else None,
        "fail_rate": primary["fail_rate"],
        "calls": primary["calls"],
        "faster": faster,
    }
