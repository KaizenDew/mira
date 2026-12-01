"""Mira araçlarını gerçek bilgisayarda tek tek dener (pytest DEĞİL; elle çalıştırılır).

    .\\.venv\\Scripts\\python tests\\smoke_tools.py            # güvenli araçlar
    .\\.venv\\Scripts\\python tests\\smoke_tools.py --visible  # + ekranda bir şey açan araçlar (Not Defteri)

- Sunucu `uvicorn --reload` ile Windows'ta SelectorEventLoop kullanır; testler de bu döngüde koşar,
  böylece "geliştirme ortamında çalışıyor ama Mira'da çalışmıyor" farkı yakalanır.
- Hafıza, gerçek veritabanının geçici bir KOPYASINDA test edilir; dosya araçları geçici klasörde çalışır.
- Ses/parlaklık/kapatma/güç/klavye gibi ayarlarını değiştiren araçlar hiç çalıştırılmaz.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import shutil
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mira.config import load_settings  # noqa: E402
from mira.memory import MemoryStore  # noqa: E402
from mira.tools import TOOL_HANDLERS, execute_tool  # noqa: E402

VISIBLE = "--visible" in sys.argv

NEVER_RUN = {
    "set_volume": "ses seviyeni değiştirir",
    "set_app_volume": "uygulama sesini değiştirir",
    "set_brightness": "parlaklığı değiştirir",
    "power_action": "kilitler / uyutur / kapatır",
    "close_app": "uygulama kapatır",
    "ghost_type_r": "odaktaki pencereye klavyeyle yazar",
    "send_hotkey": "klavye kısayolu gönderir",
    "media_control": "çalan müziği durdurur/değiştirir",
    "minimize_all_windows": "tüm pencereleri küçültür",
    "split_screen": "pencerelerini yeniden dizer",
    "cleanup_downloads": "İndirilenler klasörünü düzenler",
    "system_repair": "explorer/ses hizmetini yeniden başlatabilir (yalnız flush_dns denenir)",
    "play_music": "müzik çalar (Spotify testi ayrı yapıldı)",
    "spotify_play": "müzik çalar (Spotify testi ayrı yapıldı)",
    "spotify_control": "çalan müziği değiştirir",
    "spotify_queue": "Spotify sırasına şarkı ekler",
    "open_url": "tarayıcıda sekme açar",
    "launch_profile": "birden çok uygulama açar",
}


async def main() -> int:
    base = load_settings()
    tmp = Path(tempfile.mkdtemp(prefix="mira-smoke-"))
    data = tmp / "data"
    data.mkdir()
    if base.db_path.exists():
        shutil.copy2(base.db_path, data / "memory.db")
    # Bağlantı jetonları da kopyalanır; yoksa --accounts testleri hesaplar bağlıyken "bağlı değil" der
    for token in ("google_token.json", "spotify_token.json"):
        if (base.data_dir / token).exists():
            shutil.copy2(base.data_dir / token, data / token)
    cfg = dataclasses.replace(base, data_dir=data)
    mem = MemoryStore(cfg.db_path)
    work = tmp / "work"
    work.mkdir()
    sample = work / "ornek.txt"
    sample.write_text("Merhaba Mira! Türkçe karakter: ğüşiöç İĞÜŞÖÇ\n" * 3, encoding="utf-8")

    results: list[tuple[str, str, str]] = []

    async def t(name: str, args: dict | None = None, check=None, label: str | None = None):
        t0 = time.perf_counter()
        raw = await execute_tool(name, args or {}, mem, cfg)
        dt = time.perf_counter() - t0
        try:
            res = json.loads(raw)
        except Exception:
            res = {"ok": False, "error": raw[:200]}
        ok = res.get("ok", True) is not False and "error" not in res
        note = ""
        if ok and check:
            try:
                verdict = check(res)
                if verdict is not True:
                    ok, note = False, str(verdict)
            except Exception as exc:  # kontrol fonksiyonunun kendisi patladıysa
                ok, note = False, f"kontrol: {exc}"
        if not ok and not note:
            note = str(res.get("error") or res)[:160]
        results.append((label or name, "OK" if ok else "HATA", f"{dt:.1f}s {note}".strip()))
        return res

    # ---- Sistem & ağ ----
    await t("get_system_status", check=lambda r: "cpu_percent" in r or "cpu_percent yok")
    await t("get_network_info", check=lambda r: bool(r.get("primary_ip")) or "IP yok")
    await t("list_audio_apps")
    await t("diagnose_system")
    await t("run_powershell", {"command": "Write-Output 'çalışıyor ğüş'"},
            check=lambda r: "çalışıyor ğüş" in r.get("stdout", "") or f"çıktı bozuk: {r.get('stdout')!r}")
    await t("system_repair", {"action": "flush_dns"}, label="system_repair(flush_dns)")
    # ---- Pencereler ----
    await t("list_windows", check=lambda r: r.get("count", 0) > 0 or "pencere yok")
    # ---- Hafıza (kopya veritabanı) ----
    note = await t("add_note", {"title": "Smoke", "content": "test notu"})
    await t("list_notes", {"query": "Smoke"}, check=lambda r: len(r["notes"]) > 0 or "not bulunamadı")
    if note.get("note"):
        await t("delete_note", {"note_id": note["note"]["id"]})
    await t("add_reminder", {"text": "smoke hatırlatma", "in_minutes": 90})
    await t("add_reminder", {"text": "yarın sabah", "remind_at": "2099-01-01T09:00"}, label="add_reminder(saat ile)")
    await t("list_reminders", check=lambda r: any("smoke" in x["text"] for x in r["reminders"]) or "eklenen yok")
    await t("save_memory", {"key": "smoke_test", "value": "evet"})
    await t("save_routine", {"name": "Smoke Rutin", "prompt": "test"})
    await t("list_routines")
    await t("save_profile", {"name": "smoke", "apps": ["notepad"]})
    await t("list_profiles")
    await t("delete_profile", {"name": "smoke"})
    await t("morning_briefing", check=lambda r: bool(r) or "boş")
    # ---- Dosyalar (geçici klasör) ----
    await t("search_files", {"query": "ornek", "folder": str(work)}, check=lambda r: len(r.get("results") or r.get("files") or []) > 0 or f"bulunamadı: {str(r)[:120]}")
    await t("inspect_file", {"file_path": str(sample)})
    await t("read_file_excerpt", {"file_path": str(sample)}, check=lambda r: "ğüşiöç" in json.dumps(r, ensure_ascii=False) or "Türkçe bozuk")
    await t("hash_file", {"file_path": str(sample)})
    await t("write_file", {"file_path": str(work / "yeni.txt"), "content": "yazıldı"})
    await t("copy_file", {"source": str(sample), "destination": str(work / "kopya.txt")})
    await t("move_file", {"source": str(work / "kopya.txt"), "destination": str(work / "tasindi.txt")})
    await t("create_local_backup", {"source_path": str(work), "backup_dir": str(tmp / "yedek"), "label": "smoke"})
    await t("preview_downloads")
    # ---- Pano (önce mevcut içerik saklanır, sonra geri konur) ----
    before = await t("get_clipboard", label="get_clipboard")
    probe = "Mira pano testi ğüşİÖÇ"
    await t("set_clipboard", {"text": probe})
    await t("get_clipboard", check=lambda r: r.get("text") == probe or f"geri okunan: {r.get('text')!r}", label="get_clipboard(Türkçe geri okuma)")
    await t("clipboard_helper", {"action": "history"})
    if before.get("ok") and not before.get("empty"):
        await execute_tool("set_clipboard", {"text": before.get("text", "")}, mem, cfg)
    # ---- Web ----
    await t("web_search", {"query": "Hayko Cepkin Dans Et"}, check=lambda r: len(r.get("results") or []) > 0 or "sonuç yok")
    await t("fetch_webpage", {"url": "https://example.com"}, check=lambda r: "Example" in json.dumps(r) or "içerik yok")
    # ---- Spotify / medya (yalnız okuma) ----
    await t("spotify_now_playing")
    await t("spotify_status")
    # ---- Ekranı görme (ekran görüntüsü yapay zekâ servisine gider) ----
    await t("analyze_screen", {"question": "Ekranda hangi uygulamalar açık? Tek cümle."})

    # ---- Hafıza arama ----
    await t("recall_memory", {"query": "smoke"})
    await t("search_conversations", {"query": "müzik", "limit": 3})
    # ---- Bağlı hesaplar (yalnız okuma; bağlı değilse "bağlı değil" hatası beklenir) ----
    if "--accounts" in sys.argv:
        await t("calendar_list_events", {"days": 7})
        await t("google_tasks_list")
        await t("gmail_labels")
        await t("gmail_search", {"query": "newer_than:2d", "max_results": 2})
        await t("contacts_search", {"query": "ali"})
        await t("drive_search", {"max_results": 3})
        await t("youtube_search", {"query": "Tarkan", "max_results": 2})
        await t("youtube_new_videos", {"days": 3, "max_results": 2})
        await t("youtube_liked", {"max_results": 2})
        await t("youtube_my_playlists")
        await t("spotify_my_playlists")
        for h in ("health_activity", "health_heart", "health_sleep", "health_weight"):
            await t(h, {"days": 3})

    if VISIBLE:
        # Pencere araçları yalnız bu betiğin açtığı, benzersiz başlıklı pencerede denenir. "Not Defteri"
        # gibi genel bir başlık kullanıcının açık penceresiyle eşleşip onu kapatabiliyordu (Windows 11
        # Not Defteri yeni dosyaları kullanıcının mevcut penceresinde sekme olarak da açar).
        title = f"Mira Smoke Pencere {int(time.time())}"
        window = subprocess.Popen([
            sys.executable, "-c",
            f"import tkinter as t; r=t.Tk(); r.title({title!r}); r.geometry('320x120'); r.after(30000, r.destroy); r.mainloop()",
        ])
        await asyncio.sleep(1.5)
        await t("manage_window", {"title_query": title, "action": "snap_right"}, label="manage_window(snap_right)")
        await t("focus_window", {"title_query": title})
        await t("close_window", {"title_query": title})
        if window.poll() is None:
            window.kill()
        # open_app: kullanıcının zaten açık olmayan, tek pencereli bir sistem programı
        windows = json.loads(await execute_tool("list_windows", {}, mem, cfg)).get("windows", [])
        if any("Karakter" in w.get("title", "") or "Character Map" in w.get("title", "") for w in windows):
            results.append(("open_app", "ATLANDI", "Karakter Eşlem zaten açık, kullanıcının penceresine dokunulmadı"))
        else:
            await t("open_app", {"app_name": "charmap"})
            await asyncio.sleep(1.5)
            await t("close_window", {"title_query": "Karakter Eşlem"}, label="close_window(charmap)")

    tested = {r[0].split("(")[0] for r in results}
    skipped = [n for n in TOOL_HANDLERS if n not in tested]

    width = max(len(r[0]) for r in results)
    for name, state, note in results:
        print(f"{ {'OK': '✔', 'HATA': '✘'}.get(state, '–') } {name:<{width}}  {note}")
    fails = [r for r in results if r[1] == "HATA"]
    print(f"\n{len(results) - len(fails)}/{len(results)} başarılı.")
    print("\nOtomatik denenmeyenler:")
    for n in skipped:
        print(f"  - {n}: {NEVER_RUN.get(n, 'ekranda pencere açar (--visible ile denenir)')}")
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if fails else 0


if __name__ == "__main__":
    # Sunucuyla aynı koşul: Windows'ta uvicorn --reload SelectorEventLoop kullanır
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    sys.exit(asyncio.run(main(), loop_factory=factory) if factory else asyncio.run(main()))
