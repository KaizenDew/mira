"""Telefon uygulamasının güncellemesi: bilgisayarda derlenen son APK'yı telefona sunar.

`android/build.ps1` her derlemede APK'yı ve Android Gradle'ın yazdığı `output-metadata.json`
dosyasını (sürüm kodu ve adı) aynı klasöre bırakır. Telefon `/api/app/latest` ile bakar, kendi
sürümünden yeniyse `/api/app/apk` ile indirip kurar. Uçlar Mira'nın erişim anahtarıyla korunur.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from mira.config import PROJECT_ROOT

DEFAULT_DIR = PROJECT_ROOT / "android" / "app" / "build" / "outputs" / "apk" / "release"
APK_NAME = "app-release.apk"

_hash_cache: dict[str, tuple[float, int, str]] = {}


def apk_dir() -> Path:
    custom = os.getenv("MIRA_APK_DIR", "").strip()
    return Path(custom) if custom else DEFAULT_DIR


def _sha256(path: Path) -> str:
    stat = path.stat()
    key = str(path)
    cached = _hash_cache.get(key)
    if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
        return cached[2]
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    value = digest.hexdigest()
    _hash_cache[key] = (stat.st_mtime, stat.st_size, value)
    return value


def latest(folder: Path | None = None) -> dict[str, Any]:
    """Sunulan APK'nın bilgisi; yoksa {"available": False}."""
    folder = folder or apk_dir()
    apk = folder / APK_NAME
    meta_path = folder / "output-metadata.json"
    if not apk.is_file() or not meta_path.is_file():
        return {"available": False}
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        element = (meta.get("elements") or [{}])[0]
        code = int(element.get("versionCode") or 0)
        name = str(element.get("versionName") or "")
        package = str(meta.get("applicationId") or "")
    except (OSError, ValueError, TypeError, IndexError, AttributeError):
        return {"available": False}
    if code <= 0:
        return {"available": False}
    stat = apk.stat()
    return {
        "available": True,
        "version_code": code,
        "version_name": name,
        "package": package,
        "size": stat.st_size,
        "sha256": _sha256(apk),
        "built_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="minutes"),
    }


def apk_path(folder: Path | None = None) -> Path | None:
    apk = (folder or apk_dir()) / APK_NAME
    return apk if apk.is_file() else None
