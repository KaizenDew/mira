"""Masaüstü sesi: uyandırma doğrulaması, gürültü kapısı, veda sözleri, konuşma algılama (mikrofonsuz)."""

import json

import pytest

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
