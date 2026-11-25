from __future__ import annotations

import base64
import re


def clean_for_speech(text: str) -> str:
    """Markdown, kod blokları ve URL'leri sesli okuma için temizler."""
    s = re.sub(r"```[\s\S]*?```", " Kod bloğu ekranda gösteriliyor. ", text)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"https?://\S+", "bağlantı", s)
    s = re.sub(r"[#*_~>|]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:1200]


async def synthesize_speech_mp3(text: str, voice: str = "tr-TR-EmelNeural", rate: str = "+5%") -> bytes:
    """Edge-TTS ile Türkçe doğal ses üretir (ücretsiz, API anahtarı gerektirmez)."""
    cleaned = clean_for_speech(text)
    if not cleaned:
        return b""

    import edge_tts

    communicate = edge_tts.Communicate(cleaned, voice=voice, rate=rate)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


async def synthesize_speech_b64(text: str, voice: str = "tr-TR-EmelNeural", rate: str = "+5%") -> str:
    audio = await synthesize_speech_mp3(text, voice=voice, rate=rate)
    return base64.b64encode(audio).decode("ascii") if audio else ""
