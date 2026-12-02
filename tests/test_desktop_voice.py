"""Masaüstü sesi: uyandırma doğrulaması, gürültü kapısı, veda sözleri, konuşma algılama (mikrofonsuz)."""

import json

import pytest

from mira import desktop_voice as dv
from mira.desktop_voice import NoiseGate, UtteranceDetector, is_end_phrase, wake_confirmed


def _result(*words):
    return json.dumps({"result": [{"word": w, "conf": c} for w, c in words], "text": " ".join(w for w, _ in words)})


@pytest.mark.parametrize(
    "words, expected",
    [
        ([("hey", 0.9), ("mira", 0.8)], True),
        ([("okay", 0.9), ("hey", 0.95), ("meera", 0.7)], True),
        ([("hey", 0.9), ("mira", 0.1)], False),  # emin değil
        ([("mira", 0.9), ("hey", 0.9)], False),  # sıra ters
        ([("hey", 0.9), ("man", 0.9)], False),
        ([("hey", 0.9)], False),
    ],
)
def test_wake_needs_hey_then_mira_with_confidence(words, expected):
    assert wake_confirmed(_result(*words)) is expected


def test_wake_ignores_partial_or_broken_results():
    assert not wake_confirmed('{"partial": "hey mira"}')
    assert not wake_confirmed("bozuk")


def test_noise_gate_opens_on_speech_and_closes_after_hold():
    gate = NoiseGate()
    for i in range(50):
        assert not gate.update(40.0, i * 0.1)  # sessiz oda
    assert gate.update(2000.0, 5.0)  # konuşma
    assert gate.update(40.0, 6.0)  # kısa duraklamada açık kalır
    assert not gate.update(40.0, 7.5)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("görüşürüz", True),
        ("Tamam Mira görüşürüz.", True),
        ("şimdilik bu kadar teşekkürler", True),
        ("tamam", False),
        ("Mira", False),
        ("yarın görüşürüz diye not al", False),
        ("neden bu kadar pahalı", False),
    ],
)
def test_end_phrase(text, expected):
    assert is_end_phrase(text) is expected


def test_utterance_detector_collects_speech_until_silence():
    det = UtteranceDetector(end_silence=0.3, max_seconds=5)
    quiet, loud = b"\x00" * 3200, b"\x01" * 3200
    for _ in range(20):
        assert det.push(quiet, 50.0) is None
    assert det.push(loud, 3000.0) is None
    assert det.push(loud, 3000.0) is None
    out = None
    for _ in range(3):
        out = det.push(quiet, 50.0) or out
    assert out is not None and len(out) == 5 * 3200


# ---- İki aşamalı uyandırma (2026-11-29: video ve sohbette saatte ~42 yanlış uyanma vardı) ----
def test_second_stage_accepts_only_mira_like_words():
    from mira.desktop_voice import mira_like

    for heard in ("hey mira", "hey mirror", "hey myra", "and hey meta", "you're a mirror and"):
        assert mira_like(heard), heard
    # Ölçümde yanlış uyandıran sesler serbest çözümde bunlara dönüşüyordu
    for heard in ("said hey mila have you", "hey meet us miss it", "hey medicine that", "maybe mia at the", ""):
        assert not mira_like(heard), heard
    # Kalabalıkta geçen gündelik Türkçe kelimeler de uyandırmamalı
    for heard in ("hey kira", "on lira", "hey nida"):
        assert not mira_like(heard), heard


def test_reset_keeps_counting_time_like_vosk_does():
    """Vosk Reset() kelime zamanlarını sıfırlamaz; atılan ses sayılmazsa doğrulama boş sesi keser."""

    class FakeRec:
        def Reset(self):
            pass

    det = dv.WakeDetector.__new__(dv.WakeDetector)
    det.rec, det.audio, det.dropped = FakeRec(), bytearray(2 * 16000 * 2), 0  # 2 sn ses duyuldu
    det.reset()
    hey_mira = bytes(range(256)) * 50
    det.audio += bytes(2 * 16000) + hey_mira  # reset'ten sonra 1 sn sessizlik + "hey mira"
    # Vosk zamanı baştan sayar: "hey" 3. saniyede
    hey, mira = {"start": 3.0}, {"end": 3.0 + len(hey_mira) / 2 / 16000}
    seg = dv.verify_segment(bytes(det.audio), det.dropped, hey, mira, before=0, after=0)
    assert seg == hey_mira


def test_verify_segment_uses_word_times_and_dropped_samples():
    from mira.desktop_voice import RATE_IN, verify_segment

    audio = bytes(range(256)) * 1000  # 128 000 örnek = 8 sn
    hey, mira = {"start": 2.0, "end": 2.2}, {"start": 2.2, "end": 2.6}
    seg = verify_segment(audio, 0, hey, mira)
    assert len(seg) == int((2.6 + 0.35 - (2.0 - 0.25)) * RATE_IN) * 2
    # Tampon baştan kırpıldıysa aynı anı kesmeye devam eder
    assert verify_segment(audio[16000 * 2:], 16000, hey, mira) == seg


def test_wake_words_need_hey_then_mira_with_confidence():
    from mira.desktop_voice import wake_words

    found = wake_words(_result(("hey", 1.0), ("mira", 0.6)))
    assert found and found[1]["word"] == "mira"
    assert wake_words(_result(("hey", 1.0), ("mira", 0.1))) is None
    assert wake_words(_result(("mira", 1.0), ("hey", 1.0))) is None
    assert wake_words("bozuk") is None


def test_verify_windows_cut_wider_and_narrower_segments():
    from mira import desktop_voice as dv

    audio = bytes(range(256)) * 250  # 32000 bayt = 1 sn
    hey, mira = {"start": 0.4}, {"end": 0.6}
    sizes = {len(dv.verify_segment(audio, 0, hey, mira, before=b, after=a)) for b, a in dv.VERIFY_WINDOWS}
    assert len(sizes) == len(dv.VERIFY_WINDOWS)  # her pencere farklı bir kesim
    assert dv.VERIFY_WINDOWS[0] == (dv.VERIFY_BEFORE, dv.VERIFY_AFTER)
    assert dv.verify_segment(audio, 0, hey, mira) == dv.verify_segment(audio, 0, hey, mira, dv.VERIFY_BEFORE, dv.VERIFY_AFTER)
