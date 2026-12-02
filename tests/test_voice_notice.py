"""Gemini ses kotası dolunca ses sessizce Emel'e geçmesin: kullanıcıya not gösterilir."""

from mira import live_tts, model_health, voice


def setup_function():
    model_health.reset()


def teardown_function():
    model_health.reset()


def block_live_reader():
    for k in live_tts._keys():
        model_health.block(k, 3600)


def test_no_notice_while_gemini_voice_works():
    assert voice.gemini_voice_notice("gemini:Leda") == ""
    assert voice.gemini_voice_notice("tr-TR-EmelNeural") == ""


def test_notice_names_backup_voice_and_wait_time_when_quota_is_full():
    for m in voice.GEMINI_TTS_MODELS:
        model_health.block(m, 2 * 3600 + 5 * 60)
    block_live_reader()
    text = voice.gemini_voice_notice("gemini:Leda")
    assert "Leda" in text and "Emel" in text and "2 saat" in text


def test_male_voice_falls_back_to_ahmet():
    for m in voice.GEMINI_TTS_MODELS:
        model_health.block(m, 120)
    block_live_reader()
    assert "Ahmet" in voice.gemini_voice_notice("gemini:Puck")


def test_one_working_model_means_no_notice():
    model_health.block(voice.GEMINI_TTS_MODELS[0], 3600)
    assert voice.gemini_voice_notice("gemini:Leda") == ""


def test_gemini_replies_are_spoken_in_one_request():
    buf = voice.SentenceBuffer(min_chars=voice.GEMINI_TTS_CHUNK_CHARS)
    reply = "Selam tatlım, hoş geldin! Seni duyduğuma çok sevindim. Günün nasıl geçiyor? Bir şey lazım mı?"
    assert buf.push(reply) == []
    assert buf.flush()
