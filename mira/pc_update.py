"""Bilgisayar uygulamasının yeni sürümü var mı? GitHub sürümlerine en çok 12 saatte bir bakar.

Yalnızca herkese açık sürüm listesi istenir (https://api.github.com/repos/KaizenDew/mira/releases);
kişisel hiçbir bilgi gitmez. Sonuç bellekte ve `data/update_check.json` dosyasında tutulur, böylece
yeniden başlatınca tekrar sorulmaz. Ağ hatası sessizce yutulur. `MIRA_UPDATE_CHECK=0` kapatır.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from mira import __version__

RELEASES_URL = "https://api.github.com/repos/KaizenDew/mira/releases"
CHECK_EVERY_S = 12 * 60 * 60
TIMEOUT_S = 5.0
CACHE_NAME = "update_check.json"

log = logging.getLogger("mira.pc_update")
_lock = threading.Lock()
_mem: dict[str, Any] = {}


def enabled() -> bool:
    return os.getenv("MIRA_UPDATE_CHECK", "1").strip().lower() not in {"0", "false", "hayir", "hayır", "off", "no"}


def _parse_simple(text: str) -> tuple:
    """packaging yoksa: "0.9.0-beta" -> ((0, 9, 0), 0, 0). Ön sürüm (alpha/beta/rc) son sürümden küçüktür."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)(?:[-.]?([a-z]+)\.?(\d*))?", text.lower())
    if not m:
        return ((0,), -1, 0)
    nums = tuple(int(p) for p in m.group(1).split("."))
    nums = nums + (0,) * (3 - len(nums)) if len(nums) < 3 else nums
    tag = m.group(2) or ""
    rank = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "rc": 2, "c": 2, "pre": 2}.get(tag, 3 if not tag else 2)
    return (nums, rank, int(m.group(3) or 0))


def version_key(text: str) -> Any:
    clean = str(text or "").strip().lstrip("vV")
    try:
        from packaging.version import InvalidVersion, Version

        try:
            return (1, Version(clean))
        except InvalidVersion:
            pass
    except ImportError:  # pragma: no cover - packaging venv'de hep var
        pass
    return (0, _parse_simple(clean))


def is_newer(candidate: str, current: str) -> bool:
    a, b = version_key(candidate), version_key(current)
    if a[0] != b[0]:  # biri packaging'e uymadıysa ikisini de basit ayrıştırıcıyla karşılaştır
        return _parse_simple(str(candidate).lstrip("vV")) > _parse_simple(str(current).lstrip("vV"))
    return a[1] > b[1]


def newest_release(releases: list[dict[str, Any]]) -> dict[str, Any] | None:
    best: dict[str, Any] | None = None
    for rel in releases:
        if not isinstance(rel, dict) or rel.get("draft") or not rel.get("tag_name"):
            continue
        if best is None or is_newer(rel["tag_name"], best["tag_name"]):
            best = rel
    return best


def _fetch() -> list[dict[str, Any]]:
    resp = httpx.get(
        RELEASES_URL,
        params={"per_page": 20},
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Mira-update-check"},
        timeout=TIMEOUT_S,
        follow_redirects=True,
    )
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else []


def _cache_path(data_dir: Path) -> Path:
    return Path(data_dir) / CACHE_NAME


def _load_cache(data_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads(_cache_path(data_dir).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(data_dir: Path, data: dict[str, Any]) -> None:
    try:
        path = _cache_path(data_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _result(latest: dict[str, Any] | None, current: str) -> dict[str, Any]:
    if not latest:
        return {"available": False, "current": current}
    tag = str(latest.get("tag", ""))
    return {
        "available": is_newer(tag, current),
        "current": current,
        "latest": tag.lstrip("vV"),
        "url": latest.get("url") or "https://github.com/KaizenDew/mira/releases",
    }


def reset() -> None:
    """Testler için bellekteki önbelleği boşaltır."""
    with _lock:
        _mem.clear()


def status(data_dir: Path, now: float | None = None, current: str = __version__) -> dict[str, Any]:
    """Yeni sürüm bilgisi. Gerekirse (12 saatte bir) GitHub'a bakar; hata olursa son bilinen sonuç."""
    if not enabled():
        return {"available": False, "current": current, "disabled": True}
    now = time.time() if now is None else now
    with _lock:
        if not _mem:
            _mem.update(_load_cache(data_dir))
        checked = _mem.get("checked_at")
        stale = not isinstance(checked, (int, float)) or now - checked >= CHECK_EVERY_S or now < checked
        if stale:
            # Başarısız denemede de zaman yazılır: internet yokken her açılışta beklemesin
            _mem["checked_at"] = now
            try:
                rel = newest_release(_fetch())
                _mem["latest"] = (
                    {"tag": rel["tag_name"], "url": rel.get("html_url") or ""} if rel else None
                )
            except Exception as exc:  # ağ, JSON, kota: sessiz
                log.debug("Güncelleme denetimi yapılamadı: %s", type(exc).__name__)
            _save_cache(data_dir, dict(_mem))
        return _result(_mem.get("latest"), current)
