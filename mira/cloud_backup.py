"""Yedeklerin nereye gideceği: yerel, bulut ya da ikisi birden (BACKUP_MODE).

- local: yalnızca bu bilgisayar (BACKUP_DIR, yoksa proje içindeki backups/)
- cloud: yalnızca bulut
- both:  ikisi birden (önerilen: bilgisayar bozulsa da hafıza kaybolmaz)
- auto:  bulut bulunursa both, bulunamazsa local (varsayılan)

Bulut iki yoldan biridir (BACKUP_CLOUD):
- folder: bilgisayarda eşitlenen bulut klasörü. Sırayla BACKUP_CLOUD_DIR, OneDrive, Google Drive
  masaüstü uygulaması, Dropbox aranır; dosyayı o programın kendisi buluta taşır.
- gdrive: Google Drive'a doğrudan yükleme (Google hesabı bağlı ve "drive.file" izni verilmiş
  olmalı). Mira yalnızca kendi oluşturduğu "Mira-Yedek" klasörünü görebilir; Drive'ın geri
  kalanına erişmez.
- auto (varsayılan): klasör varsa klasör, yoksa Google Drive.
"""

from __future__ import annotations

import json
import os
import shutil
import string
from pathlib import Path
from typing import Any

import httpx

from mira.config import PROJECT_ROOT

MODES = ("local", "cloud", "both", "auto")
FOLDER_NAME = "Mira-Yedek"
DRIVE_API = "https://www.googleapis.com/drive/v3/files"
DRIVE_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"


def mode() -> str:
    m = os.getenv("BACKUP_MODE", "auto").strip().lower()
    return m if m in MODES else "auto"


def cloud_kind() -> str:
    k = os.getenv("BACKUP_CLOUD", "auto").strip().lower()
    return k if k in {"folder", "gdrive", "auto"} else "auto"


def local_dir() -> Path:
    raw = os.getenv("BACKUP_DIR", "").strip()
    return Path(raw).expanduser() if raw else PROJECT_ROOT / "backups"


def _google_drive_roots() -> list[Path]:
    """Google Drive masaüstü uygulamasının klasörleri (sürücü harfi ya da kullanıcı klasörü)."""
    roots: list[Path] = []
    home = Path.home()
    for name in ("Google Drive", "My Drive", "Drive'ım"):
        roots.append(home / name)
    for letter in string.ascii_uppercase[3:]:  # D: ... Z:
        for name in ("My Drive", "Drive'ım"):
            roots.append(Path(f"{letter}:/") / name)
    return roots


def detect_cloud_folders() -> list[dict[str, str]]:
    """Bilgisayarda eşitlenen bulut klasörleri (bulunanlar, öncelik sırasıyla)."""
    found: list[dict[str, str]] = []
    raw = os.getenv("BACKUP_CLOUD_DIR", "").strip()
    if raw:
        found.append({"name": "Seçilen klasör", "path": str(Path(raw).expanduser())})
    for env in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        val = os.getenv(env, "").strip()
        if val and Path(val).is_dir() and not any(f["path"].startswith(val) for f in found):
            found.append({"name": "OneDrive", "path": str(Path(val) / FOLDER_NAME)})
    for root in _google_drive_roots():
        try:
            if root.is_dir():
                found.append({"name": "Google Drive", "path": str(root / FOLDER_NAME)})
                break
        except OSError:
            continue
    dropbox_info = Path(os.getenv("LOCALAPPDATA", "")) / "Dropbox" / "info.json"
    try:
        info = json.loads(dropbox_info.read_text(encoding="utf-8")) if dropbox_info.is_file() else {}
        for acct in info.values():
            path = acct.get("path") if isinstance(acct, dict) else None
            if path and Path(path).is_dir():
                found.append({"name": "Dropbox", "path": str(Path(path) / FOLDER_NAME)})
                break
    except (OSError, ValueError):
        pass
    if not raw:
        # Yerel klasörle aynı yerdeyse (eski kurulum BACKUP_DIR=OneDrive) bulut sayılmaz, tekrar kopyalanmaz
        local = str(local_dir().resolve()).lower()
        found = [f for f in found if str(Path(f["path"]).resolve()).lower() != local]
    return found


def cloud_folder() -> Path | None:
    if cloud_kind() == "gdrive":
        return None
    folders = detect_cloud_folders()
    return Path(folders[0]["path"]) if folders else None


def use_gdrive(google_connected: bool) -> bool:
    kind = cloud_kind()
    return kind == "gdrive" or (kind == "auto" and cloud_folder() is None and google_connected)


def targets(google_connected: bool = False) -> dict[str, Any]:
    """Şu anki ayarla yedeğin gideceği yerler."""
    m = mode()
    folder = cloud_folder()
    gdrive = use_gdrive(google_connected)
    cloud_available = folder is not None or gdrive
    if m == "auto":
        m = "both" if cloud_available else "local"
    want_local = m in {"local", "both"} or not cloud_available  # bulut yoksa en azından yerel
    return {
        "mode": mode(),
        "effective": m,
        "local": str(local_dir()) if want_local else None,
        "cloud_folder": str(folder) if m in {"cloud", "both"} and folder else None,
        "gdrive": bool(m in {"cloud", "both"} and folder is None and gdrive),
        "cloud_missing": m in {"cloud", "both"} and not cloud_available,
    }


def copy_to(src: Path, folder: Path, keep: int, prefix: str) -> dict[str, Any]:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, folder / src.name)
        items = sorted(folder.glob(f"{prefix}*.zip"), key=lambda p: p.name)
        for old in items[: max(0, len(items) - keep)]:
            try:
                old.unlink()
            except OSError:
                pass
        return {"ok": True, "where": str(folder / src.name)}
    except OSError as exc:
        return {"ok": False, "error": f"Bulut klasörüne kopyalanamadı: {exc}"}


# ---------------------------------------------------------------- Google Drive (drive.file)


def _state_path(data_dir: Path) -> Path:
    return data_dir / "gdrive_backup.json"


async def _drive_folder(http: httpx.AsyncClient, headers: dict[str, str], data_dir: Path) -> str:
    path = _state_path(data_dir)
    try:
        folder_id = json.loads(path.read_text(encoding="utf-8")).get("folder_id", "")
    except (OSError, ValueError):
        folder_id = ""
    if folder_id:
        r = await http.get(f"{DRIVE_API}/{folder_id}", headers=headers, params={"fields": "id,trashed"})
        if r.status_code == 200 and not r.json().get("trashed"):
            return folder_id
    r = await http.post(
        DRIVE_API,
        headers=headers,
        json={"name": FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"},
        params={"fields": "id"},
    )
    r.raise_for_status()
    folder_id = r.json()["id"]
    path.write_text(json.dumps({"folder_id": folder_id}), encoding="utf-8")
    return folder_id


async def upload_to_drive(src: Path, token: str, data_dir: Path, keep: int, prefix: str) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with httpx.AsyncClient(timeout=60.0) as http:
            folder_id = await _drive_folder(http, headers, data_dir)
            meta = json.dumps({"name": src.name, "parents": [folder_id]})
            boundary = "mira-yedek-sinir"
            body = (
                f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n"
                f"--{boundary}\r\nContent-Type: application/zip\r\n\r\n"
            ).encode() + src.read_bytes() + f"\r\n--{boundary}--".encode()
            r = await http.post(
                DRIVE_UPLOAD,
                headers={**headers, "Content-Type": f"multipart/related; boundary={boundary}"},
                params={"uploadType": "multipart", "fields": "id,name"},
                content=body,
            )
            if r.status_code == 403:
                return {"ok": False, "error": "Google Drive'a yükleme izni yok: Google'a yeniden bağlanıp Drive kutusunu işaretle."}
            r.raise_for_status()
            # Eski yedekleri Drive'da da sil (yalnızca Mira'nın kendi klasöründekiler)
            listing = await http.get(
                DRIVE_API,
                headers=headers,
                params={
                    "q": f"'{folder_id}' in parents and name contains '{prefix}' and trashed = false",
                    "orderBy": "name",
                    "fields": "files(id,name)",
                    "pageSize": 200,
                },
            )
            removed = 0
            if listing.status_code == 200:
                files = listing.json().get("files", [])
                for f in files[: max(0, len(files) - keep)]:
                    if (await http.delete(f"{DRIVE_API}/{f['id']}", headers=headers)).status_code in (200, 204):
                        removed += 1
            return {"ok": True, "where": f"Google Drive/{FOLDER_NAME}/{src.name}", "removed_old": removed}
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"Google Drive'a yüklenemedi: {type(exc).__name__}"}
    except (OSError, KeyError, ValueError) as exc:
        return {"ok": False, "error": f"Google Drive'a yüklenemedi: {exc}"}
