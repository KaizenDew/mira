"""Cihazlar arası devir: "bunu telefona aktar", "bilgisayardan devam edelim".

Ne aktarılır (what):
- page:  Mira'nın en son açtığı sayfa (ya da verilen adres) diğer cihazda açılır.
- music: Spotify çalması diğer cihaza geçer (Spotify Connect; o cihazda Spotify açık olmalı).
- conversation: kaldığınız yerin kısa özeti diğer cihaza gider ve orada okunur. Hafıza zaten ortak
  olduğu için sohbet o cihazda aynen sürer.
- auto (varsayılan): o an geçerli olanların hepsi (çalan müzik, son 30 dakikada açılan sayfa, sohbet).

Hedef verilmezse isteğin geldiği cihazın tersi seçilir (telefondan -> bilgisayar).
Bilgisayara aktarmak için bir pencere açık olması gerekmez: Mira zaten bilgisayarda çalışır.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from mira.config import Settings
from mira.memory import MemoryStore

SendTo = Callable[[str, dict[str, Any]], Awaitable[int]]
RECENT_URL_SECONDS = 30 * 60

CONTEXT: dict[str, Any] = {"url": "", "title": "", "device": "", "at": 0.0}


def remember_url(url: str, device: str, title: str = "") -> None:
    if url:
        CONTEXT.update(url=url, title=title, device=device, at=time.time())


def recent_url() -> str:
    return CONTEXT["url"] if CONTEXT["url"] and time.time() - CONTEXT["at"] < RECENT_URL_SECONDS else ""


def conversation_note(memory: MemoryStore, limit: int = 6) -> str:
    rows = memory.get_recent_messages(limit=limit)
    last_user = next((r["content"] for r in reversed(rows) if r["role"] == "user"), "")
    last_reply = next((r["content"] for r in reversed(rows) if r["role"] == "assistant"), "")
    if not last_user:
        return ""
    note = f"Kaldığımız yer: '{' '.join(last_user.split())[:160]}' demiştin."
    if last_reply:
        note += f" Son cevabım: {' '.join(last_reply.split())[:220]}"
    return note


async def _transfer_spotify(target: str, settings: Settings) -> dict[str, Any]:
    from mira.tools import spotify

    api, err = spotify._need_api(settings)
    if err:
        return err
    devices = await api.get_devices()
    want = "smartphone" if target == "phone" else "computer"
    match = next((d for d in devices if str(d.get("type", "")).lower() == want and d.get("id")), None)
    if match is None:
        where = "telefonunda" if target == "phone" else "bilgisayarında"
        return {"ok": False, "error": f"Spotify {where} açık görünmüyor; uygulamayı açınca tekrar dene."}
    if match.get("is_active"):
        return {"ok": True, "note": "Müzik zaten orada çalıyor.", "device": match.get("name")}
    code, _ = await api._request("PUT", "/me/player", json_body={"device_ids": [match["id"]], "play": True})
    if code in (200, 202, 204):
        return {"ok": True, "device": match.get("name")}
    return {"ok": False, "error": f"Spotify çalmayı aktaramadı (kod {code})."}


async def _spotify_playing(settings: Settings) -> bool:
    try:
        from mira.tools import spotify

        api, err = spotify._need_api(settings)
        if err:
            return False
        code, data = await api._request("GET", "/me/player")
        return code == 200 and isinstance(data, dict) and bool(data.get("is_playing"))
    except Exception:
        return False


async def handoff(
    args: dict[str, Any],
    from_phone: bool,
    memory: MemoryStore,
    settings: Settings,
    send_to: SendTo,
    open_on_pc: Callable[[str], Any],
    speak: Callable[[str], Awaitable[tuple[str, str]]] | None = None,
) -> dict[str, Any]:
    target = str(args.get("target") or "").lower()
    if target not in {"phone", "pc"}:
        target = "pc" if from_phone else "phone"
    what = str(args.get("what") or "auto").lower()
    url = str(args.get("url") or "").strip() or recent_url()
    done: list[dict[str, Any]] = []

    want_music = what == "music" or (what == "auto" and await _spotify_playing(settings))
    want_page = what == "page" or (what == "auto" and bool(url))
    want_chat = what in {"conversation", "auto"}

    if what == "page" and not url:
        return {"ok": False, "error": "Aktarılacak bir sayfa yok: son yarım saatte bir sayfa açmadım. Adresini söyleyebilirsin."}

    if want_music:
        done.append({"what": "music", **(await _transfer_spotify(target, settings))})

    if want_page and url:
        if target == "pc":
            res = await asyncio.to_thread(open_on_pc, url)
            done.append({"what": "page", "ok": bool(res.get("ok")), "url": url})
        else:
            n = await send_to("phone", {"type": "phone_open", "url": url})
            done.append({"what": "page", "ok": n > 0, "url": url, **({} if n else {"error": "Telefon şu an Mira'ya bağlı değil."})})
        if done[-1]["ok"]:
            remember_url(url, target, CONTEXT.get("title", ""))

    if want_chat:
        note = conversation_note(memory)
        if note:
            audio_b64, mime = "", "audio/mpeg"
            if speak:
                try:
                    audio_b64, mime = await speak(note)
                except Exception:
                    pass
            n = await send_to(target, {"type": "handoff", "text": note, "audio_b64": audio_b64, "audio_mime": mime})
            if n or what == "conversation":
                done.append({"what": "conversation", "ok": n > 0, **({} if n else {"error": "Hedef cihazda Mira açık değil."})})

    if not done:
        return {"ok": False, "error": "Aktarılacak bir şey bulamadım (çalan müzik, açık sayfa ya da sohbet yok)."}
    where = "telefona" if target == "phone" else "bilgisayara"
    return {"ok": any(d.get("ok") for d in done), "target": target, "summary": f"{where} aktarıldı", "items": done}
