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


class SentenceBuffer:
    """Akış halindeki token'ları cümle sınırlarında bölerek canlı TTS'e besler."""

    _END_RE = re.compile(r"([.!?…]+(?:\s+|$)|\n+)")

    def __init__(self, min_chars: int = 24) -> None:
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
                    ready.append(before.strip())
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
            if len(candidate) < self.min_chars and "\n" not in match.group(0):
                next_match = self._END_RE.search(self._buf, end_idx)
                if not next_match:
                    break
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
