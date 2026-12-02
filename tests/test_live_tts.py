"""Gemini TTS kotası dolunca yazılı cevaplar aynı sesle canlı sohbet modeline okutulur."""

import asyncio

from mira import live_tts, model_health, voice

RATE = live_tts.RATE


def tone(seconds: float, amp: int = 4000) -> bytes:
    n = int(seconds * RATE)
    return b"".join((amp if i % 2 else -amp).to_bytes(2, "little", signed=True) for i in range(n))


def silence(seconds: float) -> bytes:
    return bytes(int(seconds * RATE) * 2)


def setup_function():
    model_health.reset()


def teardown_function():
    model_health.reset()


def test_cut_lands_inside_a_natural_pause():
    pcm = tone(1.0) + silence(0.3) + tone(1.0)
    cut = live_tts.cut_point(pcm, min_seconds=0.8)
    assert int(1.0 * RATE) * 2 < cut < int(1.3 * RATE) * 2


def test_no_cut_before_min_length_or_without_pause():
    assert live_tts.cut_point(tone(0.5) + silence(0.3), min_seconds=0.8) == 0
    assert live_tts.cut_point(tone(3.0), min_seconds=0.8) == 0


def test_long_speech_without_pause_is_still_cut():
    cut = live_tts.cut_point(tone(live_tts.CHUNK_MAX_SECONDS + 0.2), min_seconds=1.5)
    assert cut > 0 and cut % (live_tts.FRAME * 2) == 0


def test_reading_check_catches_a_model_that_answers_instead():
    asked = "Takviminde bugün bir şey görünmüyor. Yarın Deniz'in doğum günü var."
    assert live_tts.matches(asked, "Takviminde bugün bir şey görünmüyor. Yarın")
    assert live_tts.matches(asked, "")  # yazıya dökme gelmediyse engelleme
    assert not live_tts.matches(asked, "Tabii, hemen bakıyorum, başka bir isteğin var mı?")


def test_gemini_voice_uses_live_reader_when_tts_quota_is_full(monkeypatch):
    for m in voice.GEMINI_TTS_MODELS:
        model_health.block(m, 3600)

    async def fake_live(text, key, name):
        assert name == "Leda"
        return b"RIFFlive"

    monkeypatch.setattr(live_tts, "speak_wav", fake_live)
    audio, mime = asyncio.run(voice.synthesize_speech_audio("Selam", voice="gemini:Leda", gemini_api_key="k"))
    assert (audio, mime) == (b"RIFFlive", "audio/wav")
    assert voice.gemini_voice_notice("gemini:Leda") == ""  # ses değişmediği için not yok


def test_falls_back_to_emel_and_tells_the_user_when_live_reader_also_fails(monkeypatch):
    for m in voice.GEMINI_TTS_MODELS:
        model_health.block(m, 3600)
    for k in live_tts._keys():
        model_health.block(k, 3600)

    async def broken(*a):
        raise live_tts.LiveTTSError("kota")

    monkeypatch.setattr(live_tts, "speak_wav", broken)
    assert "Emel" in voice.gemini_voice_notice("gemini:Leda")


def test_beta_switch_turns_the_live_reader_off(monkeypatch):
    monkeypatch.setenv("MIRA_LIVE_TTS", "0")
    assert not live_tts.available()
    for m in voice.GEMINI_TTS_MODELS:
        model_health.block(m, 3600)
    assert "Emel" in voice.gemini_voice_notice("gemini:Leda")
