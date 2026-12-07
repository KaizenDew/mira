"""Mira dinlerken/konuşurken bilgisayarda çalan müziğin sesini kısar, sohbet bitince geri açar.

Müzik açıkken Mira hem kullanıcıyı zor duyuyordu hem de kendi sesi müziğe karışıyordu. Yalnızca o an
ses çalan medya uygulamaları (Spotify, tarayıcı, VLC...) kısılır; Windows'un ana ses düzeyine dokunulmaz.
Sohbet sırasında kullanıcı bir uygulamanın sesini kendisi değiştirdiyse o uygulama geri açılmaz.
"""

from __future__ import annotations

import logging
import os
import platform
from collections.abc import Callable, Iterable
from dataclasses import dataclass

log = logging.getLogger("mira.ducking")

MEDIA_APPS = frozenset(
    {
        "spotify.exe", "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe",
        "vlc.exe", "foobar2000.exe", "wmplayer.exe", "music.ui.exe", "applemusic.exe", "itunes.exe",
        "deezer.exe", "tidal.exe", "mpc-hc64.exe", "potplayermini64.exe",
    }
)
DUCK_FACTOR = 0.25  # çalan uygulama sesinin dörtte birine iner
_ACTIVE = 1  # AudioSessionStateActive: o an ses çalıyor


@dataclass
class AppVolume:
    pid: int
    name: str
    active: bool
    get: Callable[[], float]
    set: Callable[[float], None]


def _windows_sessions() -> list[AppVolume]:
    from comtypes import CoInitialize
    from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume

    CoInitialize()
    out: list[AppVolume] = []
    for s in AudioUtilities.GetAllSessions():
        if not s.Process:
            continue
        vol = s._ctl.QueryInterface(ISimpleAudioVolume)
        try:
            active = s._ctl.GetState() == _ACTIVE
        except Exception:
            active = False
        out.append(
            AppVolume(
                pid=s.Process.pid,
                name=s.Process.name().lower(),
                active=active,
                get=lambda v=vol: float(v.GetMasterVolume()),
                set=lambda x, v=vol: v.SetMasterVolume(max(0.0, min(1.0, x)), None),
            )
        )
    return out


class Ducker:
    def __init__(self, sessions: Callable[[], Iterable[AppVolume]] | None = None) -> None:
        self._sessions = sessions or (_windows_sessions if platform.system() == "Windows" else (lambda: []))
        self._saved: dict[int, tuple[float, float]] = {}  # pid -> (önceki ses, kısılmış ses)

    def duck(self) -> list[str]:
        """Çalan medya uygulamalarını kısar; kısılan uygulama adlarını döner. Hata Mira'yı durdurmaz."""
        if self._saved:
            return []
        names: list[str] = []
        try:
            for app in self._sessions():
                if app.pid == os.getpid() or app.name not in MEDIA_APPS or not app.active:
                    continue
                before = app.get()
                if before <= 0.02:
                    continue
                low = round(before * DUCK_FACTOR, 3)
                app.set(low)
                self._saved[app.pid] = (before, low)
                names.append(app.name)
        except Exception as exc:
            log.warning("Müzik sesi kısılamadı: %s", exc)
        return names

    def restore(self) -> None:
        if not self._saved:
            return
        saved, self._saved = self._saved, {}
        try:
            for app in self._sessions():
                if app.pid not in saved:
                    continue
                before, low = saved[app.pid]
                # Kullanıcı sohbet sırasında sesi kendisi değiştirdiyse onun ayarı kalır
                if abs(app.get() - low) < 0.02:
                    app.set(before)
        except Exception as exc:
            log.warning("Müzik sesi geri açılamadı: %s", exc)
