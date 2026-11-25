from __future__ import annotations

import asyncio
from datetime import datetime
import hashlib
import platform
import shutil
import time
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mira.memory import MemoryStore

FOLDER_ALIASES: dict[str, Path] = {
    "desktop": Path.home() / "Desktop",
    "masaustu": Path.home() / "Desktop",
    "masaüstü": Path.home() / "Desktop",
    "documents": Path.home() / "Documents",
    "belgeler": Path.home() / "Documents",
    "downloads": Path.home() / "Downloads",
    "indirilenler": Path.home() / "Downloads",
    "pictures": Path.home() / "Pictures",
    "resimler": Path.home() / "Pictures",
    "home": Path.home(),
}

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "AppData", "$RECYCLE.BIN"}
TEXT_EXTS = {
    ".txt", ".md", ".py", ".js", ".ts", ".jsx", ".tsx", ".json", ".yaml", ".yml",
    ".toml", ".csv", ".log", ".html", ".css", ".sql", ".xml", ".ini", ".env.example", ".ps1",
}

DOWNLOAD_CATEGORIES: dict[str, set[str]] = {
    "Belgeler": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".csv", ".rtf"},
    "Görseller": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico", ".heic"},
    "Arşivler": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
    "Kurulumlar": {".exe", ".msi", ".msix", ".bat", ".ps1"},
    "Videolar": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv"},
    "Müzik": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"},
}
TEMP_DOWNLOAD_EXTS = {".tmp", ".crdownload", ".part"}


def _resolve_folder(folder: str | None) -> Path:
    if not folder or not folder.strip():
        return Path.home() / "Desktop"
    key = folder.strip().lower()
    if key in FOLDER_ALIASES and FOLDER_ALIASES[key].exists():
        return FOLDER_ALIASES[key]
    p = Path(folder.strip()).expanduser()
    return p if p.exists() else Path.home()


def _resolve_path(raw: str) -> Path:
    s = raw.strip()
    key = s.lower()
    if key in FOLDER_ALIASES:
        return FOLDER_ALIASES[key]
    return Path(s).expanduser()


def search_files(query: str, folder: str | None = None, max_results: int = 15) -> dict[str, Any]:
    q = query.strip().lower()
    if not q:
        return {"ok": False, "error": "Aranacak dosya adı/kelimesi boş."}

    root = _resolve_folder(folder)
    if not root.exists():
        return {"ok": False, "error": f"Klasör bulunamadı: {root}"}

    matches: list[dict[str, Any]] = []
    max_results = max(1, min(30, int(max_results)))
    visited = 0

    def walk(cur: Path, depth: int) -> None:
        nonlocal visited
        if depth > 4 or len(matches) >= max_results or visited > 2500:
            return
        try:
            entries = list(cur.iterdir())
        except PermissionError:
            return
        for entry in entries:
            visited += 1
            if len(matches) >= max_results or visited > 2500:
                return
            name = entry.name
            if entry.is_dir():
                if name in SKIP_DIRS or name.startswith("."):
                    continue
                walk(entry, depth + 1)
            else:
                if q in name.lower():
                    try:
                        size_kb = round(entry.stat().st_size / 1024, 1)
                    except OSError:
                        size_kb = 0.0
                    matches.append({"name": name, "path": str(entry), "size_kb": size_kb})

    walk(root, 0)
    return {"ok": True, "root": str(root), "count": len(matches), "files": matches}


def inspect_file(file_path: str) -> dict[str, Any]:
    """Dosya veya klasörün boyut, tarih, uzantı, satır/öğe sayısı gibi ayrıntılı bilgilerini döner."""
    p = _resolve_path(file_path)
    if not p.exists():
        return {"ok": False, "error": f"Yol bulunamadı: {p}"}
    try:
        st = p.stat()
        info: dict[str, Any] = {
            "ok": True,
            "name": p.name,
            "path": str(p.resolve()),
            "type": "directory" if p.is_dir() else "file",
            "created_at": datetime.fromtimestamp(st.st_ctime).strftime("%d.%m.%Y %H:%M:%S"),
            "modified_at": datetime.fromtimestamp(st.st_mtime).strftime("%d.%m.%Y %H:%M:%S"),
        }
        if p.is_dir():
            items = list(p.iterdir())
            info["item_count"] = len(items)
            info["sample_items"] = [i.name for i in items[:12]]
        else:
            info["extension"] = p.suffix.lower()
            info["size_bytes"] = st.st_size
            info["size_kb"] = round(st.st_size / 1024, 2)
            info["size_mb"] = round(st.st_size / (1024**2), 3)
            if p.suffix.lower() in TEXT_EXTS and st.st_size <= 2_000_000:
                with p.open("r", encoding="utf-8", errors="replace") as fh:
                    info["line_count"] = sum(1 for _ in fh)
        return info
    except Exception as exc:
        return {"ok": False, "error": f"Dosya incelenemedi: {exc}"}


def read_file_excerpt(file_path: str, max_chars: int = 6000) -> dict[str, Any]:
    p = _resolve_path(file_path)
    if not p.exists() or not p.is_file():
        return {"ok": False, "error": f"Dosya bulunamadı: {p}"}

    ext = p.suffix.lower()
    max_chars = max(500, min(20000, int(max_chars)))

    if ext == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(p))
            pages_text: list[str] = []
            total = 0
            for idx, page in enumerate(reader.pages):
                txt = (page.extract_text() or "").strip()
                if txt:
                    pages_text.append(f"[Sayfa {idx + 1}]\n{txt}")
                    total += len(txt)
                    if total >= max_chars:
                        break
            content = "\n\n".join(pages_text)[:max_chars]
            return {"ok": True, "path": str(p), "pages": len(reader.pages), "content": content}
        except ImportError:
            return {"ok": False, "error": r"PDF okumak için pypdf kurulu değil (.\setup.ps1 çalıştırın)."}
        except Exception as exc:
            return {"ok": False, "error": f"PDF okunamadı: {exc}"}

    if ext and ext not in TEXT_EXTS and p.stat().st_size > 200_000:
        return {"ok": False, "error": f"Bu dosya türü ({ext}) metin olarak okunamıyor."}

    try:
        text = p.read_text(encoding="utf-8", errors="replace")
        return {
            "ok": True,
            "path": str(p),
            "truncated": len(text) > max_chars,
            "content": text[:max_chars],
        }
    except Exception as exc:
        return {"ok": False, "error": f"Dosya okunamadı: {exc}"}


def write_file_safe(file_path: str, content: str) -> dict[str, Any]:
    p = _resolve_path(file_path)
    if not str(p).strip():
        return {"ok": False, "error": "Dosya yolu boş."}
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return {"ok": True, "path": str(p), "bytes": len(content.encode("utf-8"))}
    except Exception as exc:
        return {"ok": False, "error": f"Dosya yazılamadı: {exc}"}


def copy_file_safe(source: str, destination: str) -> dict[str, Any]:
    """Bir dosyayı veya klasörü hedef konuma kopyalar."""
    src = _resolve_path(source)
    dst = _resolve_path(destination)
    if not src.exists():
        return {"ok": False, "error": f"Kaynak bulunamadı: {src}"}
    try:
        if src.is_dir():
            target = dst / src.name if dst.exists() and dst.is_dir() else dst
            shutil.copytree(src, target, dirs_exist_ok=True)
            return {"ok": True, "source": str(src), "destination": str(target), "type": "directory"}
        if dst.exists() and dst.is_dir():
            target = dst / src.name
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            target = dst
        shutil.copy2(src, target)
        return {"ok": True, "source": str(src), "destination": str(target), "type": "file"}
    except Exception as exc:
        return {"ok": False, "error": f"Kopyalama başarısız: {exc}"}


def move_file_safe(source: str, destination: str) -> dict[str, Any]:
    """Bir dosyayı veya klasörü taşır ya da yeniden adlandırır."""
    src = _resolve_path(source)
    dst = _resolve_path(destination)
    if not src.exists():
        return {"ok": False, "error": f"Kaynak bulunamadı: {src}"}
    try:
        if not dst.exists() and not dst.suffix:
            dst.mkdir(parents=True, exist_ok=True)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
        final_path = shutil.move(str(src), str(dst))
        return {"ok": True, "source": str(src), "destination": str(final_path)}
    except Exception as exc:
        return {"ok": False, "error": f"Taşıma başarısız: {exc}"}


def hash_file(file_path: str, algorithm: str = "sha256") -> dict[str, Any]:
    """Dosyanın SHA-256, MD5 veya SHA-1 özet (hash) değerini hesaplar."""
    p = _resolve_path(file_path)
    if not p.exists() or not p.is_file():
        return {"ok": False, "error": f"Dosya bulunamadı: {p}"}
    algo = algorithm.strip().lower().replace("-", "")
    if algo not in {"sha256", "md5", "sha1", "sha512"}:
        return {"ok": False, "error": f"Desteklenmeyen algoritma: {algorithm}. Kullanılabilir: sha256, md5, sha1, sha512"}
    try:
        h = hashlib.new(algo)
        with p.open("rb") as fh:
            while chunk := fh.read(1024 * 1024):
                h.update(chunk)
        return {
            "ok": True,
            "path": str(p),
            "algorithm": algo,
            "digest": h.hexdigest(),
            "size_bytes": p.stat().st_size,
        }
    except Exception as exc:
        return {"ok": False, "error": f"Hash hesaplanamadı: {exc}"}


def _category_for_ext(ext: str) -> str:
    low = ext.lower()
    for cat, exts in DOWNLOAD_CATEGORIES.items():
        if low in exts:
            return cat
    return "Diğer"


def cleanup_downloads(
    mode: str = "preview",
    older_than_days: int = 30,
    folder: str | None = None,
) -> dict[str, Any]:
    """İndirilenler klasörünü analiz eder, türe göre düzenler veya eski/geçici dosyaları temizler."""
    root = _resolve_folder(folder or "downloads")
    if not root.exists():
        return {"ok": False, "error": f"Klasör bulunamadı: {root}"}

    act = mode.strip().lower()
    cutoff = time.time() - max(1, int(older_than_days)) * 86400
    files_list = [f for f in root.iterdir() if f.is_file()]

    by_cat: dict[str, int] = {}
    old_files: list[Path] = []
    temp_files: list[Path] = []
    total_bytes = 0

    for f in files_list:
        try:
            st = f.stat()
        except OSError:
            continue
        total_bytes += st.st_size
        cat = _category_for_ext(f.suffix)
        by_cat[cat] = by_cat.get(cat, 0) + 1
        if f.suffix.lower() in TEMP_DOWNLOAD_EXTS:
            temp_files.append(f)
        if st.st_mtime < cutoff:
            old_files.append(f)

    if act == "preview":
        largest = sorted(files_list, key=lambda x: x.stat().st_size if x.exists() else 0, reverse=True)[:5]
        return {
            "ok": True,
            "mode": "preview",
            "folder": str(root),
            "total_files": len(files_list),
            "total_mb": round(total_bytes / (1024**2), 2),
            "categories": by_cat,
            "old_files_count": len(old_files),
            "older_than_days": older_than_days,
            "temp_files_count": len(temp_files),
            "largest_files": [
                {"name": f.name, "size_mb": round(f.stat().st_size / (1024**2), 2)} for f in largest
            ],
        }

    if act == "organize":
        moved = 0
        for f in files_list:
            if f.suffix.lower() in TEMP_DOWNLOAD_EXTS:
                continue
            cat_dir = root / _category_for_ext(f.suffix)
            cat_dir.mkdir(exist_ok=True)
            dest = cat_dir / f.name
            if dest.exists():
                dest = cat_dir / f"{f.stem}_{int(time.time())}{f.suffix}"
            try:
                shutil.move(str(f), str(dest))
                moved += 1
            except OSError:
                continue
        return {"ok": True, "mode": "organize", "folder": str(root), "moved_files": moved}

    if act == "clean_old":
        archive_dir = root / "_Mira_Eski_Dosyalar"
        archived = 0
        removed_temp = 0
        for tf in temp_files:
            try:
                tf.unlink()
                removed_temp += 1
            except OSError:
                continue
        for of in old_files:
            if not of.exists():
                continue
            archive_dir.mkdir(exist_ok=True)
            dest = archive_dir / of.name
            if dest.exists():
                dest = archive_dir / f"{of.stem}_{int(time.time())}{of.suffix}"
            try:
                shutil.move(str(of), str(dest))
                archived += 1
            except OSError:
                continue
        return {
            "ok": True,
            "mode": "clean_old",
            "folder": str(root),
            "archived_old_files": archived,
            "archive_folder": str(archive_dir),
            "removed_temp_files": removed_temp,
        }

    return {"ok": False, "error": f"Bilinmeyen temizlik modu: {mode}. Kullanılabilir: preview, organize, clean_old"}


def create_local_backup(source_path: str, backup_dir: str = "", label: str = "") -> dict[str, Any]:
    """Bir dosya veya klasörün zaman damgalı yerel ZIP yedeğini oluşturur."""
    src = _resolve_path(source_path)
    if not src.exists():
        return {"ok": False, "error": f"Yedeklenecek yol bulunamadı: {src}"}

    target_dir = _resolve_path(backup_dir) if backup_dir.strip() else (Path.home() / "Documents" / "Mira_Backups")
    target_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    clean_label = "".join(c for c in (label.strip() or src.stem) if c.isalnum() or c in {"-", "_"}) or "yedek"
    zip_path = target_dir / f"{clean_label}_{stamp}.zip"

    file_count = 0
    try:
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            if src.is_file():
                zf.write(src, arcname=src.name)
                file_count = 1
            else:
                for item in src.rglob("*"):
                    rel = item.relative_to(src)
                    if any(part in SKIP_DIRS for part in rel.parts):
                        continue
                    if item.is_file():
                        try:
                            zf.write(item, arcname=str(rel))
                            file_count += 1
                        except OSError:
                            continue
        size_mb = round(zip_path.stat().st_size / (1024**2), 3)
        return {
            "ok": True,
            "source": str(src),
            "backup_file": str(zip_path),
            "file_count": file_count,
            "size_mb": size_mb,
        }
    except Exception as exc:
        return {"ok": False, "error": f"Yedekleme başarısız: {exc}"}


async def get_clipboard(memory: MemoryStore | None = None) -> dict[str, Any]:
    if platform.system() != "Windows":
        return {"ok": False, "error": "Pano okuma şu an yalnızca Windows'ta destekleniyor."}
    proc = await asyncio.create_subprocess_exec(
        "powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5)
    if proc.returncode != 0:
        return {"ok": False, "error": stderr.decode("utf-8", errors="replace").strip()}
    text = stdout.decode("utf-8", errors="replace").strip()
    if text and memory is not None:
        memory.add_clipboard_entry(text)
    return {"ok": True, "text": text[:6000], "empty": not bool(text)}


async def set_clipboard(text: str, memory: MemoryStore | None = None) -> dict[str, Any]:
    if platform.system() != "Windows":
        return {"ok": False, "error": "Pano yazma şu an yalnızca Windows'ta destekleniyor."}
    proc = await asyncio.create_subprocess_exec(
        "powershell", "-NoProfile", "-Command", "$input | Set-Clipboard",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await asyncio.wait_for(proc.communicate(input=text.encode("utf-8")), timeout=5)
    if proc.returncode != 0:
        return {"ok": False, "error": stderr.decode("utf-8", errors="replace").strip()}
    if text.strip() and memory is not None:
        memory.add_clipboard_entry(text)
    return {"ok": True, "chars": len(text)}


async def clipboard_helper(action: str, text: str = "", memory: MemoryStore | None = None) -> dict[str, Any]:
    """Pano yardımcısı: oku (get), yaz (set), ekle (append), temizle (clear), geçmişi listele (history)."""
    act = action.strip().lower()
    if act == "get":
        return await get_clipboard(memory)
    if act == "set":
        return await set_clipboard(text, memory)
    if act == "append":
        cur = await get_clipboard(memory=None)
        prev = cur.get("text", "") if cur.get("ok") else ""
        combined = f"{prev}\n{text}" if prev else text
        return await set_clipboard(combined, memory)
    if act == "clear":
        if platform.system() != "Windows":
            return {"ok": False, "error": "Pano temizleme yalnızca Windows'ta destekleniyor."}
        proc = await asyncio.create_subprocess_exec(
            "powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $null",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(proc.communicate(), timeout=5)
        return {"ok": True, "action": "cleared"}
    if act == "history":
        if memory is None:
            return {"ok": True, "history": []}
        return {"ok": True, "history": memory.list_clipboard_history(limit=10)}
    return {"ok": False, "error": f"Bilinmeyen pano işlemi: {action}. Kullanılabilir: get, set, append, clear, history"}
