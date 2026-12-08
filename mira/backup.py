"""`data/` klasörünün otomatik yedeği.

Günde bir kez (ve elle istenince) hafıza veritabanının tutarlı bir kopyası zip olarak yazılır;
en yeni `BACKUP_KEEP` yedek tutulur. Nereye gideceği kurulumda seçilir (`BACKUP_MODE`): yerel
(`BACKUP_DIR`, yoksa proje içindeki `backups/`), bulut (OneDrive / Google Drive / Dropbox klasörü
ya da doğrudan Google Drive) veya ikisi birden. Ayrıntı: mira/cloud_backup.py.

Google/Spotify bağlantı jetonları, LAN sertifikası, tünel ayarı ve tarayıcı şifresi gizli
bilgidir: bunlar yalnızca `BACKUP_INCLUDE_SECRETS=1` ise yedeğe girer. Girmezse geri yüklemeden
sonra Google ve Spotify'a yeniden bağlanman yeterli olur; asıl kaybolmaz olan hafızadır.

Google/Spotify jetonları diskte Windows'un kullanıcı şifrelemesiyle (DPAPI) saklanır ve yalnızca bu
bilgisayardaki bu kullanıcı çözebilir. Yedeğe şifreli hâli girseydi yeni bilgisayarda geri yükleme sessizce
işe yaramazdı; bu yüzden `BACKUP_INCLUDE_SECRETS=1` iken yedeğe çözülmüş hâli yazılır (bu seçenek eskiden de
"jetonlar yedekte okunur durur" demekti). Geri yüklenen düz dosyayı Mira ilk okumada yeniden şifreler.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from mira import cloud_backup, secret_store
from mira.config import Settings, _as_bool

log = logging.getLogger("mira.backup")

PREFIX = "mira-yedek-"
SECRET_FILES = (
    "google_token.json",
    "spotify_token.json",
    "web_login.json",
    "lan_cert.pem",
    "lan_key.pem",
    "cloudflared.yml",
)
# Bunlar diskte Windows'un kullanıcı şifrelemesiyle (DPAPI) saklanır (mira/secret_store.py)
ENCRYPTED_FILES = ("google_token.json", "spotify_token.json")
INTERVAL = timedelta(hours=24)


def backup_dir() -> Path:
    """Yerel yedek klasörü."""
    return cloud_backup.local_dir()


def _keep() -> int:
    try:
        return max(1, int(os.getenv("BACKUP_KEEP", "14")))
    except ValueError:
        return 14


def enabled() -> bool:
    return _as_bool(os.getenv("BACKUP_ENABLED"), True)


def list_backups(folder: Path | None = None) -> list[Path]:
    folder = folder or backup_dir()
    if not folder.is_dir():
        return []
    return sorted(folder.glob(f"{PREFIX}*.zip"), key=lambda p: p.name)


def status(folder: Path | None = None, google_connected: bool = False, settings: Settings | None = None) -> dict[str, Any]:
    folder = folder or backup_dir()
    items = list_backups(folder)
    last = items[-1] if items else None
    state = _load_state(settings) if settings else {}
    return {
        "enabled": enabled(),
        "targets": cloud_backup.targets(google_connected),
        "cloud_folders": cloud_backup.detect_cloud_folders(),
        "last_run": state,
        "folder": str(folder),
        "count": len(items),
        "keep": _keep(),
        "include_secrets": _as_bool(os.getenv("BACKUP_INCLUDE_SECRETS"), False),
        "last": {
            "file": last.name,
            "at": datetime.fromtimestamp(last.stat().st_mtime).isoformat(timespec="seconds"),
            "size_kb": round(last.stat().st_size / 1024, 1),
        }
        if last
        else None,
    }


def create_backup(settings: Settings, folder: Path | None = None, include_secrets: bool | None = None) -> dict[str, Any]:
    """Yedeği yazar ve eski yedekleri temizler. Hata olursa {"ok": False, "error": ...}."""
    folder = folder or backup_dir()
    if include_secrets is None:
        include_secrets = _as_bool(os.getenv("BACKUP_INCLUDE_SECRETS"), False)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = folder / f"{PREFIX}{stamp}.zip"
        partial = target.with_suffix(".zip.part")
        files: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            db_copy = Path(tmp) / "memory.db"
            # Çalışan veritabanından tutarlı kopya (yarım yazılmış sayfa olmadan)
            src = sqlite3.connect(settings.db_path)
            dst = sqlite3.connect(db_copy)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(db_copy, "memory.db")
                files.append("memory.db")
                if include_secrets:
                    for name in SECRET_FILES:
                        path = settings.data_dir / name
                        if not path.is_file():
                            continue
                        if name in ENCRYPTED_FILES:
                            # Diskte DPAPI ile şifreli: yalnızca bu bilgisayarda çözülür. Yedeğe çözülmüş hali
                            # girer ki yeni bilgisayarda geri yükleyince çalışsın (Mira ilk okumada yeniden şifreler).
                            text = secret_store.read_secret_file(path)
                            if text:
                                zf.writestr(name, text)
                                files.append(name)
                            continue
                        zf.write(path, name)
                        files.append(name)
                zf.writestr(
                    "BENIOKU.txt",
                    "Mira yedeği. Geri yüklemek için Mira'yı kapat, bu dosyaları data\\ klasörüne kopyala ve Mira'yı başlat.\n"
                    + json.dumps({"created_at": stamp, "files": files}, ensure_ascii=False),
                )
        partial.replace(target)
        removed = _prune(folder)
        log.info("Yedek alındı: %s", target)
        return {
            "ok": True,
            "file": str(target),
            "files": files,
            "size_kb": round(target.stat().st_size / 1024, 1),
            "removed_old": removed,
            "secrets_included": include_secrets,
        }
    except Exception as exc:
        log.warning("Yedek alınamadı: %s", exc)
        return {"ok": False, "error": f"Yedek alınamadı: {exc}", "folder": str(folder)}


def _prune(folder: Path) -> int:
    items = list_backups(folder)
    extra = items[: max(0, len(items) - _keep())]
    for path in extra:
        try:
            path.unlink()
        except OSError:
            pass
    return len(extra)


def due(folder: Path | None = None, now: datetime | None = None, settings: Settings | None = None) -> bool:
    state = _load_state(settings) if settings else {}
    if state.get("at"):
        try:
            return (now or datetime.now()) - datetime.fromisoformat(state["at"]) >= INTERVAL
        except ValueError:
            pass
    items = list_backups(folder)
    if not items:
        return True
    last = datetime.fromtimestamp(items[-1].stat().st_mtime)
    return (now or datetime.now()) - last >= INTERVAL


def run_if_due(settings: Settings) -> dict[str, Any] | None:
    """Eski eşzamanlı yol: yalnızca yerel yedek (bulut için run_backup_if_due kullanılır)."""
    if not enabled() or not due():
        return None
    return create_backup(settings)


def _state_file(settings: Settings) -> Path:
    return settings.data_dir / "backup_state.json"


def _load_state(settings: Settings | None) -> dict[str, Any]:
    if settings is None:
        return {}
    try:
        return json.loads(_state_file(settings).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


async def run_backup(settings: Settings) -> dict[str, Any]:
    """Seçilen moda göre yedek alır: yerele yazar, bulut klasörüne kopyalar ve/veya Google Drive'a yükler."""
    import asyncio

    from mira.tools import google

    connected = google.is_connected(settings)
    plan = cloud_backup.targets(connected)
    # Yerel istenmiyorsa zip geçici klasörde üretilir, buluta gittikten sonra silinir
    tmp_dir = None
    if plan["local"]:
        made = await asyncio.to_thread(create_backup, settings, Path(plan["local"]))
    else:
        tmp_dir = Path(tempfile.mkdtemp(prefix="mira-yedek-"))
        made = await asyncio.to_thread(create_backup, settings, tmp_dir)
    result: dict[str, Any] = {**made, "mode": plan["effective"], "places": []}
    try:
        if not made.get("ok"):
            return result
        src = Path(made["file"])
        if plan["local"]:
            result["places"].append({"kind": "local", "ok": True, "where": str(src)})
        if plan["cloud_folder"]:
            out = await asyncio.to_thread(cloud_backup.copy_to, src, Path(plan["cloud_folder"]), _keep(), PREFIX)
            result["places"].append({"kind": "cloud_folder", **out})
        if plan["gdrive"]:
            token = await google._access_token(settings)
            if token:
                out = await cloud_backup.upload_to_drive(src, token, settings.data_dir, _keep(), PREFIX)
            else:
                out = {"ok": False, "error": "Google bağlı değil; Drive'a yüklenemedi."}
            result["places"].append({"kind": "gdrive", **out})
        if plan["cloud_missing"]:
            result["places"].append({"kind": "cloud", "ok": False, "error": "Bulut bulunamadı: OneDrive/Google Drive/Dropbox kur ya da Google'a bağlan."})
        result["ok"] = any(p.get("ok") for p in result["places"])
        if not plan["local"]:
            result["file"] = next((p["where"] for p in result["places"] if p.get("ok")), "")
        if result["ok"]:
            state = {"at": datetime.now().isoformat(timespec="seconds"), "places": result["places"]}
            _state_file(settings).write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        return result
    finally:
        if tmp_dir is not None:
            import shutil

            shutil.rmtree(tmp_dir, ignore_errors=True)


async def run_backup_if_due(settings: Settings) -> dict[str, Any] | None:
    if not enabled() or not due(settings=settings):
        return None
    return await run_backup(settings)
