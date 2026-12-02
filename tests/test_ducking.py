"""Mira dinlerken çalan müziğin sesi kısılır, sohbet bitince eski haline döner."""

import os

from mira.ducking import DUCK_FACTOR, AppVolume, Ducker


class FakeApp:
    def __init__(self, pid, name, level, active=True):
        self.pid, self.name, self.level, self.active = pid, name, level, active

    def view(self):
        return AppVolume(self.pid, self.name, self.active, lambda: self.level, lambda x: setattr(self, "level", x))


def make(apps):
    return Ducker(lambda: [a.view() for a in apps])


def test_playing_music_is_lowered_then_restored():
    spotify = FakeApp(10, "spotify.exe", 0.8)
    d = make([spotify])
    assert d.duck() == ["spotify.exe"]
    assert abs(spotify.level - 0.8 * DUCK_FACTOR) < 1e-6
    d.restore()
    assert spotify.level == 0.8


def test_silent_apps_non_media_apps_and_mira_itself_are_left_alone():
    paused = FakeApp(11, "spotify.exe", 0.8, active=False)
    discord = FakeApp(12, "discord.exe", 0.9)
    mira = FakeApp(os.getpid(), "chrome.exe", 0.7)
    d = make([paused, discord, mira])
    assert d.duck() == []
    assert (paused.level, discord.level, mira.level) == (0.8, 0.9, 0.7)


def test_volume_the_user_changed_during_chat_is_kept():
    spotify = FakeApp(10, "spotify.exe", 0.8)
    d = make([spotify])
    d.duck()
    spotify.level = 0.5  # kullanıcı sohbet sırasında kendisi değiştirdi
    d.restore()
    assert spotify.level == 0.5


def test_errors_do_not_break_the_chat():
    def boom():
        raise OSError("ses aygıtı yok")

    d = Ducker(boom)
    assert d.duck() == []
    d.restore()
