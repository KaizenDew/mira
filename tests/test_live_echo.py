"""Gemini araç çağrısından sonra kullanıcının sözünü yeniden gönderince aynı cümle üç kez kaydediliyordu."""
import time

from mira.live import _is_echo, _same_words


def test_repeated_transcript_is_recognised_as_echo():
    now = time.monotonic()
    last = "Şarkı sesini yükseltir misin? Ya da bilgisayar sesini."
    assert _is_echo(" Şarkı sesini", last, now)
    assert _same_words("şarkı sesini yükseltir misin ya da bilgisayar sesini", last)
    assert not _is_echo("Tamamdır.", last, now)
    assert not _is_echo(" Şarkı sesini", last, now - 60)  # çok eskiyse gerçekten yeniden söylenmiştir


class FakeMemory:
    def __init__(self):
        self.saved = []

    def add_message(self, role, text):
        self.saved.append((role, text))


def _bridge(heard, said):
    from mira.live import LiveBridge

    b = LiveBridge.__new__(LiveBridge)
    b.memory, b._heard, b._said, b._echo = FakeMemory(), heard, said, False
    b._music_played, b._rejected, b._last_heard = False, set(), ("", 0.0)
    return b


def test_silent_turn_and_background_talk_are_not_saved():
    # Mira başkasına söylenen sözde sessiz kaldı; model yazıya "<no speech>{pause}" ya da "..." koyuyor
    for said in ("<no speech>{pause}", "...", ""):
        b = _bridge("Getiriyor lan, basılı tutunca gitti değil mi kanka?", said)
        b._save_turn()
        assert b.memory.saved == [], said


def test_real_reply_is_saved_without_markers():
    b = _bridge("Bana bir şarkı aç", "{pause}Tamam, açıyorum.")
    b._save_turn()
    assert b.memory.saved == [("user", "Bana bir şarkı aç"), ("assistant", "Tamam, açıyorum.")]
