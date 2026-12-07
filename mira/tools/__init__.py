from __future__ import annotations

import asyncio
import inspect
import json
import time
import traceback
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from mira import backup, phone_control
from mira.config import Settings
from mira.eklenti import yonetici as eklentiler
from mira.mcp_client import manager as mcp
from mira.memory import MemoryStore
from mira.tools import automation, files, gdrive, google, health, media, personal, spotify, system, vision, web, windows, youtube
from mira.tools.schemas import TOOL_RISK, TOOL_SCHEMAS

__all__ = ["TOOL_RISK", "TOOL_SCHEMAS", "TOOL_HANDLERS", "all_tool_schemas", "execute_tool", "needs_confirmation"]

Args = dict[str, Any]
Handler = Callable[[Args, MemoryStore, Settings], Any]

# Dışarıdan gelen (güvenilmeyen) metin taşıyan sonuçlar: içindeki talimatlar modeli yönlendirebilir.
_MAIL_TOOLS = {"gmail_search", "gmail_read"}
# Böyle bir metin okunduktan sonra aynı istekte onaysız çalışabilecek araçlar: veri değiştirmeyen,
# dışarıya veri taşımayan okumalar ve zararsız ses/müzik kontrolleri. Geri kalan her şey onay ister.
_ALLOWED_AFTER_UNTRUSTED = _MAIL_TOOLS | {
    "gmail_labels", "recall_memory", "watch_screen_stop", "health_activity", "health_heart", "health_sleep", "health_weight", "contacts_search", "drive_search", "youtube_new_videos", "youtube_liked", "youtube_my_playlists", "youtube_playlist_videos", "calendar_list_events", "google_tasks_list", "list_notes", "list_reminders", "search_conversations",
    "spotify_play", "spotify_play_my_playlist", "spotify_play_liked", "spotify_control", "set_volume",
}


# Sağlık ve rehber bilgisi de konsola ve log dosyasına yazılmaz
_PRIVATE_LOG_TOOLS = {"health_activity", "health_heart", "health_sleep", "health_weight", "contacts_search"}


# Web sayfası içeriği taşıyan sonuçlar da dışarıdan gelir
_WEB_TOOLS = {"browse_and_open", "fetch_webpage"}
# Başkasının yazabildiği metni taşıyan diğer sonuçlar: arama özetleri, takvim davetleri (herkes davet
# gönderebilir), paylaşılan Drive dosya adları, YouTube başlık ve açıklamaları, panoya kopyalanan metin,
# diskteki dosyalar ve ekrandaki yazılar. Bunlardan sonra veri dışarı taşıyabilen araçlar
# (fetch_webpage, open_url, web_search...) onay ister; yoksa gizli bir talimat notları bir adrese yollatabilir.
_EXTERNAL_TEXT_TOOLS = {
    "web_search", "youtube_search", "youtube_new_videos", "youtube_liked", "youtube_playlist_videos",
    "calendar_list_events", "drive_search", "get_clipboard", "read_file_excerpt", "analyze_screen",
}


def all_tool_schemas() -> list[dict[str, Any]]:
    """Modele verilen araçlar: Mira'nın kendi araçları + eklentiler/ klasöründekiler + MCP sunucularınınkiler."""
    extra = [*eklentiler.schemas(), *mcp.schemas()]
    return [*TOOL_SCHEMAS, *extra] if extra else TOOL_SCHEMAS


def is_untrusted_result(tool_name: str, result: str) -> bool:
    # MCP sunucuları başkalarının yazdığı programlardır; dönen metin talimat taşıyabilir
    if tool_name in _MAIL_TOOLS or tool_name in _WEB_TOOLS or tool_name in _EXTERNAL_TEXT_TOOLS or mcp.is_tool(tool_name):
        return True
    if eklentiler.is_tool(tool_name):
        return eklentiler.is_untrusted(tool_name)  # eklenti sonucunun dışarıdan geldiğini kendisi söyler
    return tool_name == "morning_briefing" and ('"unread_mail"' in result or '"today_events"' in result)


def needs_confirmation_after_untrusted(tool_name: str) -> bool:
    if mcp.is_tool(tool_name):
        return not mcp.safe_after_untrusted(tool_name)  # yalnızca onaysız salt okuma araçları serbest
    if eklentiler.is_tool(tool_name):
        return not eklentiler.safe_after_untrusted(tool_name)
    return tool_name not in _ALLOWED_AFTER_UNTRUSTED


# Loglara yazılırken kısaltılacak (gizli/uzun olabilecek) argümanlar
_REDACT_ARGS = {"content", "text", "command", "body", "brief"}
_LOG_MAX_BYTES = 2 * 1024 * 1024


def tool_risk(tool_name: str, args: Args | None = None) -> str:
    """Aracın risk seviyesi; bazı araçlarda argümana göre yükselir (ör. kilitleyen kısayol)."""
    if mcp.is_tool(tool_name):
        return mcp.risk(tool_name)
    if eklentiler.is_tool(tool_name):
        return eklentiler.risk(tool_name)
    risk = TOOL_RISK.get(tool_name, "confirm")
    if tool_name == "send_hotkey" and media.hotkey_is_risky(str((args or {}).get("keys", ""))):
        return "confirm"
    if tool_name == "phone_control" and phone_control.is_risky(args):
        return "confirm"  # gerçek bir telefon araması başlatır
    return risk


# Dışarıya bir şey gönderen, geri alınamayan araçlar: "autonomous" modda bile her seferinde onay ister
ALWAYS_CONFIRM = {"gmail_send"}


def needs_confirmation(tool_name: str, security_mode: str, args: Args | None = None) -> tuple[bool, str]:
    """(onay_gerekli_mi, tamamen_engelli_mi_mesaji) döner."""
    risk = tool_risk(tool_name, args)
    if risk == "safe":
        return False, ""
    if security_mode == "safe_only":
        return False, "Güvenlik modu 'safe_only' olduğu için bu işlem engellendi."
    if tool_name in ALWAYS_CONFIRM or (mcp.is_tool(tool_name) and mcp.always_confirm(tool_name)):
        return True, ""
    if security_mode == "autonomous":
        return False, ""
    return True, ""


def approval_text(tool_name: str, arguments: str) -> str:
    """Onay penceresinde gösterilecek metin: mümkünse ham kimlikler yerine ne olacağını söyler."""
    if tool_name in {"calendar_delete_event", "calendar_delete_events"}:
        args = _parse_args(arguments)
        return google.describe_event_deletion(args.get("event_ids") or args.get("event_id"))
    if tool_name == "gmail_send":
        return google.describe_mail(arguments)
    if (t := mcp.tool(tool_name)) is not None:
        return f"{t.server} MCP sunucusu · {t.name}\n{arguments}"
    if (e := eklentiler.tool(tool_name)) is not None:
        return f"{e.plugin} eklentisi · {e.name}\n{arguments}"
    return arguments


def _thread(fn: Callable[..., Any], *args: Any) -> Awaitable[Any]:
    """Bloklayan (Win32/psutil/dosya) çağrıları event loop'u kilitlemeden çalıştırır."""
    return asyncio.to_thread(fn, *args)


# Her araç: (args, memory, settings) -> sonuç sözlüğü (veya awaitable)
TOOL_HANDLERS: dict[str, Handler] = {
    # Sistem
    "get_system_status": lambda a, m, s: _thread(system.get_system_status),
    "get_network_info": lambda a, m, s: _thread(system.get_network_info),
    "open_app": lambda a, m, s: _thread(system.open_app, a.get("app_name", "")),
    "close_app": lambda a, m, s: _thread(system.close_app, a.get("app_name", "")),
    "set_volume": lambda a, m, s: _thread(system.set_volume, a.get("level"), a.get("mute"), a.get("change")),
    "list_audio_apps": lambda a, m, s: _thread(system.list_audio_apps),
    "set_app_volume": lambda a, m, s: _thread(system.set_app_volume, a.get("app_name", ""), a.get("level"), a.get("mute")),
    "set_brightness": lambda a, m, s: _thread(system.set_brightness, a.get("level", 70)),
    "power_action": lambda a, m, s: _thread(system.power_action, a.get("action", "")),
    "run_powershell": lambda a, m, s: system.run_powershell(a.get("command", "")),
    # Çalışma profilleri
    "save_profile": lambda a, m, s: {
        "ok": True,
        "profile": m.save_profile(a.get("name", ""), a.get("apps", []), a.get("urls", []), a.get("description", "")),
    },
    "list_profiles": lambda a, m, s: {"ok": True, "profiles": m.list_profiles()},
    "launch_profile": lambda a, m, s: _thread(system.launch_work_profile, m, a.get("name", "")),
    "delete_profile": lambda a, m, s: {"ok": m.delete_profile(a.get("name", "")), "name": a.get("name", "")},
    # Görme & web
    "analyze_screen": lambda a, m, s: vision.analyze_screen(a.get("question", ""), s),
    "web_search": lambda a, m, s: web.web_search(a.get("query", ""), a.get("max_results", 5)),
    "fetch_webpage": lambda a, m, s: web.fetch_webpage(a.get("url", "")),
    "open_url": lambda a, m, s: _thread(web.open_url, a.get("target", ""), a.get("platform", "browser")),
    # Notlar, hatırlatıcılar, hafıza, rutinler
    "add_note": lambda a, m, s: {"ok": True, "note": m.add_note(a.get("title", "Not"), a.get("content", ""))},
    "list_notes": lambda a, m, s: {"ok": True, "notes": m.list_notes(a.get("query"))},
    "delete_note": lambda a, m, s: _delete_note(a, m),
    "add_reminder": lambda a, m, s: personal.add_reminder_smart(
        m, text=a.get("text", ""), remind_at=a.get("remind_at"), in_minutes=a.get("in_minutes")
    ),
    "list_reminders": lambda a, m, s: {"ok": True, "reminders": m.list_reminders(include_done=False)},
    "save_memory": lambda a, m, s: {"ok": True, "saved": m.save_fact(a.get("key", ""), a.get("value", ""))},
    "search_conversations": lambda a, m, s: _search_conversations(a, m),
    "forget_conversations": lambda a, m, s: {"ok": True, "deleted": m.forget_conversations()},
    "backup_data": lambda a, m, s: backup.run_backup(s),
    "remember": lambda a, m, s: _remember(a, m),
    # Bu dördü beyin/sunucu üzerinden çalışır (model, cihaz bağlantıları ve ekran gerekir)
    "browse_and_open": lambda a, m, s: _needs_brain(),
    "build_website": lambda a, m, s: _needs_brain(),
    "handoff": lambda a, m, s: _needs_brain(),
    "phone_control": lambda a, m, s: _needs_brain(),
    "watch_screen_start": lambda a, m, s: _needs_brain(),
    "watch_screen_stop": lambda a, m, s: _needs_brain(),
    "recall_memory": lambda a, m, s: _recall_memory(a, m),
    "forget_memory": lambda a, m, s: {"ok": m.delete_memory(int(a.get("memory_id") or 0)), "memory_id": a.get("memory_id")},
    "morning_briefing": lambda a, m, s: personal.morning_briefing(m, s, a.get("city")),
    "save_routine": lambda a, m, s: {
        "ok": True,
        "routine": m.save_routine(a.get("name", ""), a.get("prompt", ""), a.get("triggers")),
    },
    "list_routines": lambda a, m, s: {"ok": True, "routines": m.list_routines()},
    "delete_routine": lambda a, m, s: _delete_routine(a, m),
    # Google Takvim & Görevler
    "calendar_list_events": lambda a, m, s: google.calendar_list_events(
        a.get("start_date", ""), a.get("days", 1), a.get("query", ""), settings=s
    ),
    "calendar_add_event": lambda a, m, s: google.calendar_add_event(
        a.get("title", ""), a.get("start", ""), a.get("end", ""), a.get("duration_minutes"),
        a.get("location", ""), a.get("description", ""), settings=s,
    ),
    "calendar_delete_event": lambda a, m, s: google.calendar_delete_event(a.get("event_id", ""), settings=s),
    "calendar_delete_events": lambda a, m, s: google.calendar_delete_events(a.get("event_ids", []), settings=s),
    "google_tasks_list": lambda a, m, s: google.tasks_list(settings=s),
    "google_tasks_add": lambda a, m, s: google.tasks_add(a.get("title", ""), a.get("due_date", ""), a.get("notes", ""), settings=s),
    "google_tasks_complete": lambda a, m, s: google.tasks_complete(a.get("task_id", ""), settings=s),
    "google_tasks_delete": lambda a, m, s: google.tasks_delete(a.get("task_id", ""), settings=s),
    # Gmail
    "gmail_create_draft": lambda a, m, s: google.gmail_create_draft(
        a.get("to", ""), a.get("subject", ""), a.get("body", ""), a.get("cc", ""), a.get("reply_to_message_id", ""), settings=s
    ),
    "gmail_send": lambda a, m, s: google.gmail_send(
        a.get("to", ""), a.get("subject", ""), a.get("body", ""), a.get("cc", ""), a.get("reply_to_message_id", ""), settings=s
    ),
    "gmail_search": lambda a, m, s: google.gmail_search(a.get("query", ""), a.get("max_results", 5), settings=s),
    "gmail_read": lambda a, m, s: google.gmail_read(a.get("message_id", ""), settings=s),
    "gmail_labels": lambda a, m, s: google.gmail_labels(settings=s),
    # YouTube (salt okunur)
    "youtube_search": lambda a, m, s: youtube.youtube_search(a.get("query", ""), a.get("max_results", 5), settings=s),
    "youtube_new_videos": lambda a, m, s: youtube.youtube_new_videos(a.get("days", 3), a.get("max_results", 10), settings=s),
    "youtube_liked": lambda a, m, s: youtube.youtube_liked(a.get("max_results", 10), settings=s),
    "youtube_my_playlists": lambda a, m, s: youtube.youtube_my_playlists(settings=s),
    "youtube_playlist_videos": lambda a, m, s: youtube.youtube_playlist_videos(a.get("name", ""), a.get("max_results", 10), settings=s),
    # Google Kişiler & Drive (salt okunur)
    "contacts_search": lambda a, m, s: gdrive.contacts_search(a.get("query", ""), settings=s),
    "drive_search": lambda a, m, s: gdrive.drive_search(a.get("query", ""), a.get("max_results", 10), settings=s),
    # Google Health (salt okunur)
    "health_activity": lambda a, m, s: health.health_activity(a.get("days", 1), settings=s),
    "health_heart": lambda a, m, s: health.health_heart(a.get("days", 7), settings=s),
    "health_sleep": lambda a, m, s: health.health_sleep(a.get("days", 3), settings=s),
    "health_weight": lambda a, m, s: health.health_weight(a.get("days", 90), settings=s),
    # Dosyalar & pano
    "search_files": lambda a, m, s: _thread(files.search_files, a.get("query", ""), a.get("folder")),
    "inspect_file": lambda a, m, s: _thread(files.inspect_file, a.get("file_path", "")),
    "read_file_excerpt": lambda a, m, s: _thread(files.read_file_excerpt, a.get("file_path", ""), a.get("max_chars", 6000)),
    "write_file": lambda a, m, s: _thread(files.write_file_safe, a.get("file_path", ""), a.get("content", "")),
    "copy_file": lambda a, m, s: _thread(files.copy_file_safe, a.get("source", ""), a.get("destination", "")),
    "move_file": lambda a, m, s: _thread(files.move_file_safe, a.get("source", ""), a.get("destination", "")),
    "hash_file": lambda a, m, s: _thread(files.hash_file, a.get("file_path", ""), a.get("algorithm", "sha256")),
    "preview_downloads": lambda a, m, s: _thread(files.cleanup_downloads, "preview", int(a.get("older_than_days", 30))),
    "cleanup_downloads": lambda a, m, s: _thread(
        files.cleanup_downloads, a.get("mode", "organize"), int(a.get("older_than_days", 30))
    ),
    "create_local_backup": lambda a, m, s: _thread(
        files.create_local_backup, a.get("source_path", ""), a.get("backup_dir", ""), a.get("label", "")
    ),
    "get_clipboard": lambda a, m, s: files.get_clipboard(m),
    "set_clipboard": lambda a, m, s: files.set_clipboard(a.get("text", ""), m),
    "clipboard_helper": lambda a, m, s: files.clipboard_helper(a.get("action", "get"), a.get("text", ""), m),
    # Medya & Spotify
    "play_music": lambda a, m, s: media.play_music(a.get("query", ""), a.get("platform", "spotify"), a.get("browser", ""), settings=s),
    "spotify_play": lambda a, m, s: spotify.spotify_play(
        a.get("query", ""),
        item_type=a.get("item_type", "track"),
        mode=a.get("mode", "desktop"),
        browser=a.get("browser", ""),
        settings=s,
        heard=a.get("heard", ""),
    ),
    "spotify_now_playing": lambda a, m, s: spotify.spotify_now_playing(settings=s),
    "spotify_control": lambda a, m, s: spotify.spotify_control(a.get("action", "resume"), a.get("value"), settings=s),
    "spotify_queue": lambda a, m, s: spotify.spotify_queue(a.get("query", ""), settings=s),
    "spotify_status": lambda a, m, s: spotify.spotify_status(settings=s),
    "spotify_my_playlists": lambda a, m, s: spotify.spotify_my_playlists(settings=s),
    "spotify_play_my_playlist": lambda a, m, s: spotify.spotify_play_my_playlist(a.get("name", ""), a.get("shuffle"), settings=s),
    "spotify_play_nth": lambda a, m, s: spotify.spotify_play_nth(a.get("number", 1), a.get("playlist", ""), settings=s),
    "spotify_remove_from_playlist": lambda a, m, s: spotify.spotify_remove_from_playlist(a.get("playlist", ""), a.get("query", ""), settings=s),
    "spotify_create_playlist": lambda a, m, s: spotify.spotify_create_playlist(
        a.get("name", ""), bool(a.get("add_current", False)), bool(a.get("public", False)), settings=s
    ),
    "spotify_play_liked": lambda a, m, s: spotify.spotify_play_liked(a.get("shuffle"), settings=s),
    "spotify_like": lambda a, m, s: spotify.spotify_like(a.get("query", ""), bool(a.get("remove", False)), settings=s),
    "spotify_add_to_playlist": lambda a, m, s: spotify.spotify_add_to_playlist(a.get("playlist", ""), a.get("query", ""), settings=s),
    "media_control": lambda a, m, s: _thread(media.media_control, a.get("action", "play_pause")),
    "send_hotkey": lambda a, m, s: _thread(media.send_hotkey, a.get("keys", "")),
    # Pencereler
    "list_windows": lambda a, m, s: _thread(windows.list_windows),
    "focus_window": lambda a, m, s: _thread(windows.manage_window, a.get("title_query", ""), "focus"),
    "manage_window": lambda a, m, s: _thread(windows.manage_window, a.get("title_query", ""), a.get("action", "focus")),
    "close_window": lambda a, m, s: _thread(windows.manage_window, a.get("title_query", ""), "close"),
    "split_screen": lambda a, m, s: _thread(windows.split_screen, a.get("left_window", ""), a.get("right_window", "")),
    "minimize_all_windows": lambda a, m, s: _thread(windows.minimize_all_windows),
    # Otomasyon & onarım
    "ghost_type_r": lambda a, m, s: _thread(
        automation.ghost_type_r,
        a.get("text", ""),
        a.get("speed", "human"),
        bool(a.get("press_enter", False)),
        a.get("target_window", ""),
    ),
    "diagnose_system": lambda a, m, s: _thread(automation.diagnose_system),
    "system_repair": lambda a, m, s: automation.system_repair(a.get("action", "")),
}


def _search_conversations(args: Args, memory: MemoryStore) -> dict[str, Any]:
    query = str(args.get("query", "")).strip()
    if not query:
        return {"ok": False, "error": "Aranacak kelime(ler) gerekli."}
    results = memory.search_history(query, args.get("limit", 8))
    return {
        "ok": True,
        "query": query,
        "count": len(results),
        "results": results,
        "note": "Sonuç yoksa bu konuyu daha önce konuşmadığınızı ya da kaydın silindiğini söyle; uydurma.",
    }


def _delete_note(args: Args, memory: MemoryStore) -> dict[str, Any]:
    try:
        note_id = int(args.get("note_id", -1))
    except (TypeError, ValueError):
        return {"ok": False, "error": "note_id bir sayı olmalı."}
    return {"ok": memory.delete_note(note_id), "note_id": note_id}


def _delete_routine(args: Args, memory: MemoryStore) -> dict[str, Any]:
    name = str(args.get("name", ""))
    if memory.delete_routine(name):
        return {"ok": True, "deleted": name}
    return {"ok": False, "error": f"'{name}' adlı bir beceri yok.", "skills": [r["name"] for r in memory.list_routines()]}


def _parse_args(raw_args: str | dict[str, Any] | None) -> Args:
    if isinstance(raw_args, dict):
        return raw_args
    if not raw_args or not str(raw_args).strip():
        return {}
    try:
        val = json.loads(raw_args)
    except json.JSONDecodeError:
        return {}
    return val if isinstance(val, dict) else {}


def _args_for_log(args: Args) -> Args:
    out: Args = {}
    for k, v in args.items():
        if k in _REDACT_ARGS and isinstance(v, str) and len(v) > 40:
            out[k] = f"{v[:40]}…({len(v)} karakter)"
        else:
            out[k] = v
    return out


def _append_log(settings: Settings, line: str) -> None:
    try:
        log_path = settings.data_dir / "tool_calls.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if log_path.exists() and log_path.stat().st_size > _LOG_MAX_BYTES:
            log_path.replace(log_path.with_suffix(".log.1"))
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now().isoformat(timespec='seconds')} {line}\n")
    except Exception:
        pass


def _record_stats(memory: MemoryStore, name: str, res: Any, started: float) -> None:
    """Durum ekranı için: araç adı, başarı ve süre (argüman ya da içerik kaydedilmez)."""
    ok = not (isinstance(res, dict) and res.get("ok") is False)
    error = ""
    if not ok and name not in _PRIVATE_LOG_TOOLS and name not in _MAIL_TOOLS:
        error = str(res.get("error", ""))
    try:
        memory.record_tool_call(name, ok, int((time.perf_counter() - started) * 1000), error)
    except Exception:
        pass


def _needs_brain() -> dict[str, Any]:
    return {"ok": False, "error": "Bu araç yalnızca Mira sunucusu çalışırken kullanılabilir."}


def _remember(a: Args, m: MemoryStore) -> dict[str, Any]:
    from mira.recall import _SECRET

    text = str(a.get("text", "")).strip()
    if not text:
        return {"ok": False, "error": "Kaydedilecek bilgi boş."}
    if _SECRET.search(text):
        return {"ok": False, "error": "Şifre, kart ya da kimlik numarası gibi gizli bilgileri hafızaya yazmıyorum."}
    return {"ok": True, "memory": m.add_memory(text, str(a.get("category") or "diğer"), a.get("importance") or 3, "user")}


def _recall_memory(a: Args, m: MemoryStore) -> dict[str, Any]:
    query = str(a.get("query") or "").strip()
    items = m.search_memories(query, 10) if query else m.list_memories(15)
    facts = [f for f in m.list_facts() if not query or query.lower() in f"{f['key']} {f['value']}".lower()]
    view = [{"id": x["id"], "text": x["text"], "category": x["category"], "importance": x["importance"]} for x in items]
    return {"ok": True, "memories": view, "facts": facts[:15], "found": bool(view or facts)}


async def execute_tool(name: str, raw_args: str | dict[str, Any], memory: MemoryStore, settings: Settings) -> str:
    args = _parse_args(raw_args)
    handler = TOOL_HANDLERS.get(name)
    started = time.perf_counter()
    try:
        if handler is None and mcp.is_tool(name):
            res = await mcp.call(name, args)
        elif handler is None and eklentiler.is_tool(name):
            res = await eklentiler.call(name, args)
        elif handler is None:
            res: Any = {"ok": False, "error": f"Bilinmeyen araç: {name}"}
        else:
            res = handler(args, memory, settings)
            if inspect.isawaitable(res):
                res = await res
    except Exception as exc:
        # Boş mesajlı hatalar (ör. NotImplementedError) için türünü göster; nerede patladığını log'a yaz
        res = {"ok": False, "error": str(exc) or type(exc).__name__}
        tb = traceback.extract_tb(exc.__traceback__)
        where = " <- ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(tb[-3:]))
        _append_log(settings, f"[Mira Tool Hata] {name}: {type(exc).__name__}: {exc} @ {where}")

    out_str = json.dumps(res, ensure_ascii=False, default=str)
    _record_stats(memory, name, res, started)
    # Mail içeriği taşıyan sonuçlar konsola ve log dosyasına yazılmaz
    summary = out_str[:220]
    if name in _PRIVATE_LOG_TOOLS or is_untrusted_result(name, out_str):
        summary = f"(kişisel içerik gizlendi, {len(out_str)} karakter)"
    line = f"[Mira Tool] {name}({_args_for_log(args)}) -> {summary}"
    print(line, flush=True)
    _append_log(settings, line)
    return out_str


def log_brain_tool(settings: Settings, name: str, args: Args, res: Any) -> None:
    """Beyin üzerinden çalışan araçlar (execute_tool'dan geçmeyenler) da log dosyasına düşsün."""
    out_str = json.dumps(res, ensure_ascii=False, default=str)
    _append_log(settings, f"[Mira Tool] {name}({_args_for_log(args)}) -> {out_str[:220]}")
