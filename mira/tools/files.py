from __future__ import annotations

import asyncio
import platform
from pathlib import Path
from typing import Any

FOLDER_ALIASES: dict[str, Path] = {
    "desktop": Path.home() / "Desktop",
    "masaustu": Path.home() / "Desktop",
    "masaüstü": Path.home() / "Desktop",
    "documents": Path.home() / "Documents",
    "belgeler": Path.home() / "Documents",
    "downloads": Path.home() / "Downloads",
    "indirilenler": Path.home() / "Downloads",
    "home": Path.home(),
}

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "AppData", "$RECYCLE.BIN"}
TEXT_EXTS = {
    ".txt", ".md", ".py", ".js", ".ts", ".jsx", ".tsx", ".json", ".yaml", ".yml",
    ".toml", ".csv", ".log", ".html", ".css", ".sql", ".xml", ".ini", ".env.example", ".ps1",
}


def _resolve_folder(folder: str | None) -> Path:
    if not folder or not folder.strip():
        return Path.home() / "Desktop"
    key = folder.strip().lower()
    if key in FOLDER_ALIASES and FOLDER_ALIASES[key].exists():
        return FOLDER_ALIASES[key]
    p = Path(folder.strip()).expanduser()
    return p if p.exists() else Path.home()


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


def read_file_excerpt(file_path: str, max_chars: int = 6000) -> dict[str, Any]:
    p = Path(file_path.strip()).expanduser()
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
    p = Path(file_path.strip()).expanduser()
    if not str(p).strip():
        return {"ok": False, "error": "Dosya yolu boş."}
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return {"ok": True, "path": str(p), "bytes": len(content.encode("utf-8"))}
    except Exception as exc:
        return {"ok": False, "error": f"Dosya yazılamadı: {exc}"}


async def get_clipboard() -> dict[str, Any]:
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
    return {"ok": True, "text": text[:6000], "empty": not bool(text)}


async def set_clipboard(text: str) -> dict[str, Any]:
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
    return {"ok": True, "chars": len(text)}
