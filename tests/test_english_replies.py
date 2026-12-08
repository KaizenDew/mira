"""Arayüz İngilizceyken Mira İngilizce cevap verir ve İngilizce okur."""

from __future__ import annotations

import asyncio

from mira.brain import ENGLISH_NOTE, MiraBrain
from mira.memory import MemoryStore
from mira.voice import clean_for_speech, voice_for_language
from tests.test_mira import _Choice, _Chunk, _Delta, _FakeOpenAI, _make_settings


async def _noop(*_a, **_k):
    return True


def _system_notes(tmp_path, session):
    client = _FakeOpenAI([[_Chunk([_Choice(_Delta(content="Hi!"))])]])
    brain = MiraBrain(_make_settings(tmp_path), MemoryStore(tmp_path / "m.db"), client=client)

    async def on_event(_ev):
        pass

    asyncio.run(brain.chat("Hello", on_event, _noop, session=session))
    messages = client.chat.completions.calls[0]["messages"]
    return [m["content"] for m in messages if m["role"] == "system"]


def test_english_ui_asks_the_model_for_english(tmp_path):
    notes = _system_notes(tmp_path, {"lang": "en"})
    assert ENGLISH_NOTE in notes[-1]
    # Sabit sistem istemi değişmez (model sunucusu önbelleği bozulmasın)
    assert ENGLISH_NOTE not in notes[0]


def test_turkish_ui_adds_no_language_note(tmp_path):
    assert all(ENGLISH_NOTE not in n for n in _system_notes(tmp_path, {}))


def test_turkish_edge_voices_switch_to_multilingual_voices_in_english():
    assert voice_for_language("tr-TR-EmelNeural", "en") == "en-US-AvaMultilingualNeural"
    assert voice_for_language("tr-TR-AhmetNeural", "en") == "en-US-AndrewMultilingualNeural"
    assert voice_for_language("gemini:Kore", "en") == "gemini:Kore"
    assert voice_for_language("tr-TR-EmelNeural", "tr") == "tr-TR-EmelNeural"


def test_english_speech_skips_turkish_expansions():
    text = "Drive 15 km/sa on Main St. It costs 20 TL."
    assert "saatte" in clean_for_speech(text)
    english = clean_for_speech(text, turkish_text=False)
    assert "saatte" not in english and "lira" not in english and "15 km/sa" in english
