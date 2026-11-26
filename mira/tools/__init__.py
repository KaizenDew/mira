from __future__ import annotations

import asyncio
import inspect
import json
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable

from mira.config import Settings
from mira.memory import MemoryStore
from mira.tools import automation, files, media, personal, spotify, system, vision, web, windows
from mira.tools.schemas import TOOL_RISK, TOOL_SCHEMAS

__all__ = ["TOOL_RISK", "TOOL_SCHEMAS", "TOOL_HANDLERS", "execute_tool", "needs_confirmation"]

Args = dict[str, Any]
Handler = Callable[[Args, MemoryStore, Settings], Any]

# Loglara yazılırken kısaltılacak (gizli/uzun olabilecek) argümanlar
_REDACT_ARGS = {"content", "text", "command"}
_LOG_MAX_BYTES = 2 * 1024 * 1024


def needs_confirmation(tool_name: str, security_mode: str) -> tuple[bool, str]:
    """(onay_gerekli_mi, tamamen_engelli_mi_mesaji) döner."""
    risk = TOOL_RISK.get(tool_name, "confirm")
    if risk == "safe":
        return False, ""
    if security_mode == "safe_only":
        return False, "Güvenlik modu 'safe_only' olduğu için bu işlem engellendi."
    if security_mode == "autonomous":
        return False, ""
    return True, ""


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
    "set_volume": lambda a, m, s: _thread(system.set_volume, a.get("level"), a.get("mute")),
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
    "morning_briefing": lambda a, m, s: personal.morning_briefing(m, s, a.get("city")),
    "save_routine": lambda a, m, s: {"ok": True, "routine": m.save_routine(a.get("name", ""), a.get("prompt", ""))},
    "list_routines": lambda a, m, s: {"ok": True, "routines": m.list_routines()},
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
    ),
    "spotify_now_playing": lambda a, m, s: spotify.spotify_now_playing(settings=s),
    "spotify_control": lambda a, m, s: spotify.spotify_control(a.get("action", "resume"), a.get("value"), settings=s),
    "spotify_queue": lambda a, m, s: spotify.spotify_queue(a.get("query", ""), settings=s),
    "spotify_status": lambda a, m, s: spotify.spotify_status(settings=s),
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


def _delete_note(args: Args, memory: MemoryStore) -> dict[str, Any]:
    try:
        note_id = int(args.get("note_id", -1))
    except (TypeError, ValueError):
        return {"ok": False, "error": "note_id bir sayı olmalı."}
    return {"ok": memory.delete_note(note_id), "note_id": note_id}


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


async def execute_tool(name: str, raw_args: str | dict[str, Any], memory: MemoryStore, settings: Settings) -> str:
    args = _parse_args(raw_args)
    handler = TOOL_HANDLERS.get(name)
    try:
        if handler is None:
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
    line = f"[Mira Tool] {name}({_args_for_log(args)}) -> {out_str[:220]}"
    print(line, flush=True)
    _append_log(settings, line)
    return out_str
