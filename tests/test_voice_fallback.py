from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace

import httpx
import pytest

from mira import model_health, voice


@pytest.fixture(autouse=True)
def _clean_health():
    model_health.reset()
    yield
    model_health.reset()


@pytest.fixture
def edge(monkeypatch):
    used: list[str] = []

    class _Communicate:
        def __init__(self, text, voice, rate, pitch):
            used.append(voice)

        async def stream(self):
            yield {"type": "audio", "data": b"edge"}

    monkeypatch.setitem(sys.modules, "edge_tts", SimpleNamespace(Communicate=_Communicate))
    return used


def _http_error(status: int, text: str = "") -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://example.invalid")
    return httpx.HTTPStatusError("x", request=request, response=httpx.Response(status, text=text, request=request))


def _say(sentences, voice_id="gemini:Kore"):
    async def run():
        return [await voice.synthesize_speech_audio(s, voice=voice_id, gemini_api_key="k") for s in sentences]

    return asyncio.run(run())


@pytest.mark.parametrize("status", [400, 429, 500])
def test_voice_does_not_flip_back_after_a_failure(monkeypatch, edge, status):
    calls: list[str] = []

    async def failing(model, text, key, name):
        calls.append(model)
        raise _http_error(status)

    monkeypatch.setattr(voice, "_gemini_tts_once", failing)
    out = _say(["Birinci cümle.", "İkinci cümle.", "Üçüncü cümle."])
    assert [a for a, _ in out] == [b"edge"] * 3 and edge == ["tr-TR-EmelNeural"] * 3
    assert len(calls) == len(voice.GEMINI_TTS_MODELS)  # yalnız ilk cümlede denendi


def test_daily_quota_waits_as_long_as_google_says():
    assert voice._retry_seconds(_http_error(429, '{"retryDelay": "66087s"}')) == 66087
    assert voice._retry_seconds(_http_error(500)) == voice.PROVIDER_REST_SECONDS


def test_male_voice_falls_back_to_male_voice(monkeypatch, edge):
    async def failing(*_a):
        raise _http_error(429)

    monkeypatch.setattr(voice, "_gemini_tts_once", failing)
    _say(["Merhaba."], "gemini:Charon")
    assert edge == ["tr-TR-AhmetNeural"]


def test_working_gemini_stays_gemini(monkeypatch, edge):
    async def ok(*_a):
        return b"gemini", "audio/wav"

    monkeypatch.setattr(voice, "_gemini_tts_once", ok)
    assert [a for a, _ in _say(["Bir.", "İki."])] == [b"gemini"] * 2 and edge == []
