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
