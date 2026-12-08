"""Bulut modellerinin sağlık durumu: kaldırılan modelleri atla, kotası dolanı bir süre dinlendir.

Sağlayıcılar modelleri sık değiştiriyor (ör. gemini-2.5-flash yeni kullanıcılara kapandı,
gemini-2.5-flash-preview-tts kotası doldu). Her istekte ölü bir modeli önce denemek hem gecikme
hem gereksiz hata demek; bu modül bir model listesinden sıradaki sağlıklı modeli seçer.
"""

from __future__ import annotations

import time
from collections.abc import Iterable

_dead: set[str] = set()  # 404/410: bu oturumda bir daha deneme
_cooldown: dict[str, float] = {}  # 429/503/zaman aşımı: bu zamana kadar deneme
_last_good: dict[str, str] = {}  # grup -> en son çalışan model

COOLDOWN_SECONDS = 600.0


def candidates(group: str, models: Iterable[str]) -> list[str]:
    """Son çalışan model önce, sonra verilen sıra; ölü ve dinlenen modeller hariç."""
    now = time.monotonic()
    ordered = [_last_good.get(group, ""), *models]
    out: list[str] = []
    for m in ordered:
        if not m or m in out or m in _dead:
            continue
        if _cooldown.get(m, 0.0) > now:
            continue
        out.append(m)
    return out


def mark_ok(group: str, model: str) -> None:
    _last_good[group] = model
    _cooldown.pop(model, None)


def block(model: str, seconds: float) -> None:
    """Hata türünden bağımsız olarak modeli belirtilen süre boyunca denetme dışı bırakır."""
    _cooldown[model] = time.monotonic() + seconds


def resting(model: str) -> bool:
    """Model şu an dinlenmede ya da bu oturumda ölü mü (yeniden denemeden önce sona alınmalı)."""
    return model in _dead or _cooldown.get(model, 0.0) > time.monotonic()


def wait_seconds(models: Iterable[str]) -> float:
    """Listeden bir model yeniden denenebilene kadar kalan süre (biri hazırsa 0, hepsi ölüyse sonsuz)."""
    now = time.monotonic()
    left = [max(0.0, _cooldown.get(m, 0.0) - now) for m in models if m not in _dead]
    return min(left) if left else float("inf")


def mark_failed(model: str, status: int | None) -> None:
    if status in {404, 410}:
        _dead.add(model)
    elif status in {429, 500, 502, 503, 504} or status is None:
        _cooldown[model] = time.monotonic() + COOLDOWN_SECONDS


def status_of(exc: BaseException) -> int | None:
    """openai/httpx hatalarından HTTP durum kodunu çıkarır (zaman aşımı/bağlantı için None)."""
    code = getattr(exc, "status_code", None)
    if code is None:
        resp = getattr(exc, "response", None)
        code = getattr(resp, "status_code", None)
    return int(code) if code is not None else None


def reset() -> None:
    _dead.clear()
    _cooldown.clear()
    _last_good.clear()
