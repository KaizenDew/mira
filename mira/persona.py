"""MIRA_PERSONA ile seçilen konuşma kişiliği, kisilikler/<ad>.toml dosyasından okunur.

Kişilik dosyaları kullanıcıya aittir ve depoya girmez (.gitignore); biçim için kisilikler/README.md.
Gemini TTS modelleri sistem talimatı kabul etmiyor ve metnin başındaki üslup talimatını yüksek sesle
okuyor; bu yüzden yazılı sohbette ses tonu, sesin okuyacağı cümlelerin kendisinden gelir. Live sesi
live_tone talimatını doğrudan uygular.
"""

from __future__ import annotations

import logging
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from mira.config import PROJECT_ROOT

log = logging.getLogger("mira.persona")

PERSONA_DIR = PROJECT_ROOT / "kisilikler"
_NAME = re.compile(r"^[a-z0-9_-]{1,40}$")


@dataclass(frozen=True)
class Persona:
    prompt: str = ""  # sistem istemine eklenir, satır sonuyla biter
    live_tone: str = ""  # Live sesinin talimatına eklenir
    time_aware: bool = False  # son konuşmadan bu yana geçen süre modele bildirilir


NONE = Persona()
_cache: dict[Path, tuple[float, Persona]] = {}
_warned: set[str] = set()


def load(name: str | None) -> Persona:
    name = (name or "").strip().lower()
    if not name or name == "normal":
        return NONE
    if not _NAME.match(name):
        _warn_once(name, "MIRA_PERSONA geçersiz: %r (yalnız harf, rakam, - ve _)")
        return NONE
    path = PERSONA_DIR / f"{name}.toml"
    try:
        mtime = path.stat().st_mtime
    except OSError:
        _warn_once(name, "Kişilik dosyası yok: kisilikler/%s.toml, varsayılan kişilik kullanılıyor")
        return NONE
    hit = _cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        _warn_once(name, "Kişilik dosyası okunamadı (kisilikler/%s.toml): %s", exc)
        return NONE
    prompt = str(data.get("prompt", "")).strip()
    tone = str(data.get("live_tone", "")).strip()
    persona = Persona(
        prompt=f"{prompt}\n" if prompt else "",
        live_tone=f"\n{tone}" if tone else "",
        time_aware=bool(data.get("time_aware", False)),
    )
    _cache[path] = (mtime, persona)
    return persona


def _warn_once(name: str, msg: str, *args: object) -> None:
    if name not in _warned:
        _warned.add(name)
        log.warning(msg, name, *args)
