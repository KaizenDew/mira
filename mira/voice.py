from __future__ import annotations

import base64
import re

import httpx

ELEVENLABS_VOICES: list[dict[str, str]] = [
    {"id": "elevenlabs:EXAVITQu4vr4xnSDxMaL", "label": "★ Sarah (ElevenLabs — Ultra Gerçekçi)"},
    {"id": "elevenlabs:cgSgspJ2msm6clMCkdW9", "label": "★ Jessica (ElevenLabs — Doğal Kadın)"},
    {"id": "elevenlabs:9BWtsMINqrJLrRacOk9x", "label": "★ Aria (ElevenLabs — Sıcak Kadın)"},
    {"id": "elevenlabs:CwhRBWXzGAHq8TQ4Fs17", "label": "★ Roger (ElevenLabs — Jarvis Erkek)"},
    {"id": "elevenlabs:iP95p4xoKVk53GoZ742B", "label": "★ Chris (ElevenLabs — Samimi Erkek)"},
]

VOICE_PRESETS: list[dict[str, str]] = [
    {"id": "en-US-AvaMultilingualNeural", "label": "Ava — Doğal Kadın (Önerilen)"},
    {"id": "en-US-EmmaMultilingualNeural", "label": "Emma — Samimi Kadın"},
    {"id": "en-US-AndrewMultilingualNeural", "label": "Andrew — Jarvis Erkek"},
    {"id": "en-US-BrianMultilingualNeural", "label": "Brian — Sakin Erkek"},
    {"id": "tr-TR-EmelNeural", "label": "Emel — Klasik Türkçe"},
    {"id": "tr-TR-AhmetNeural", "label": "Ahmet — Klasik Türkçe"},
]


def clean_for_speech(text: str) -> str:
    """Markdown, kod blokları, emojiler ve URL'leri doğal sesli okuma için temizler."""
    s = re.sub(r"```[\s\S]*?```", " Kod bloğu ekranda gösteriliyor. ", text)
    s = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"[#*_~>|•▪▸◆►]", " ", s)
    # Emojileri ve özel sembolleri temizle (sesli okumada duraksama yapmasın)
    s = re.sub(r"[\U00010000-\U0010ffff]", "", s)
    s = re.sub(r"\s*[-–—]{2,}\s*", ", ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:1500]


class SentenceBuffer:
    """Akış halindeki token'ları doğal tonlamayı bozmadan cümle bloklarına böler."""

    _END_RE = re.compile(r"([.!?…]+(?:\s+|$)|\n+)")

    def __init__(self, min_chars: int = 80) -> None:
        self.min_chars = min_chars
        self._buf = ""
        self._in_code = False

    def push(self, chunk: str) -> list[str]:
        self._buf += chunk
        ready: list[str] = []

        while True:
            fence = self._buf.find("```")
            if fence >= 0:
                before = self._buf[:fence]
                if not self._in_code and before.strip():
                    cleaned = clean_for_speech(before)
                    if cleaned:
                        ready.append(cleaned)
                self._buf = self._buf[fence + 3 :]
                self._in_code = not self._in_code
                continue

            if self._in_code:
                break

            match = self._END_RE.search(self._buf)
            if not match:
                break

            end_idx = match.end()
            candidate = self._buf[:end_idx].strip()

            # Çok kısa parçaları birleştir ki tonlama doğal ve akıcı kalsın
            while len(candidate) < self.min_chars:
                next_match = self._END_RE.search(self._buf, end_idx)
                if not next_match:
                    return ready
                end_idx = next_match.end()
                candidate = self._buf[:end_idx].strip()

            self._buf = self._buf[end_idx:]
            cleaned = clean_for_speech(candidate)
            if cleaned:
                ready.append(cleaned)

        return ready

    def flush(self) -> str:
        if self._in_code:
            self._buf = ""
            self._in_code = False
            return ""
        cleaned = clean_for_speech(self._buf)
        self._buf = ""
        return cleaned


async def _elevenlabs_tts(text: str, api_key: str, voice_id: str) -> bytes:
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"}
    payload = {
        "text": text,
        "model_id": "eleven_flash_v2_5",
        "voice_settings": {"stability": 0.48, "similarity_boost": 0.78, "style": 0.25},
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.content


async def synthesize_speech_mp3(
    text: str,
    voice: str = "en-US-AvaMultilingualNeural",
    rate: str = "+0%",
    elevenlabs_api_key: str = "",
    elevenlabs_voice_id: str = "EXAVITQu4vr4xnSDxMaL",
) -> bytes:
    """Doğal Türkçe ses üretir. ElevenLabs anahtarı varsa onu, yoksa Edge Multilingual Neural kullanır."""
    cleaned = clean_for_speech(text)
    if not cleaned:
        return b""

    if elevenlabs_api_key and voice.startswith("elevenlabs"):
        vid = voice.split(":", 1)[1] if ":" in voice else elevenlabs_voice_id
        try:
            return await _elevenlabs_tts(cleaned, elevenlabs_api_key, vid or elevenlabs_voice_id)
        except Exception:
            voice = "en-US-AvaMultilingualNeural"

    import edge_tts

    communicate = edge_tts.Communicate(cleaned, voice=voice, rate=rate)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


async def synthesize_speech_b64(
    text: str,
    voice: str = "en-US-AvaMultilingualNeural",
    rate: str = "+0%",
    elevenlabs_api_key: str = "",
    elevenlabs_voice_id: str = "EXAVITQu4vr4xnSDxMaL",
) -> str:
    audio = await synthesize_speech_mp3(
        text,
        voice=voice,
        rate=rate,
        elevenlabs_api_key=elevenlabs_api_key,
        elevenlabs_voice_id=elevenlabs_voice_id,
    )
    return base64.b64encode(audio).decode("ascii") if audio else ""
