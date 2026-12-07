"""BETA (2026-12-01): yazılı cevapları Gemini Live modeline okutmak: Leda/Kore kalitesi, TTS'in günlük 10 istek kotası olmadan.

Deneme aşamasında; her an çıkarılabilir. Kapatmak için .env'e MIRA_LIVE_TTS=0 yaz (o zaman eskisi gibi
Gemini TTS kotası dolunca Emel/Ahmet çalar). Tamamen kaldırmak için bu dosyayı ve voice.py /
server.py'deki `live_tts` çağrılarını silmek yeter.

Gemini'nin TTS modellerinde ücretsiz anahtarla model başına günde yalnızca 10 istek var; dolunca ses
Emel'e düşüyordu. Canlı sohbet modeli aynı sesleri üretiyor ve kotası ayrı. Burada ona yalnızca
"verilen metni kelimesi kelimesine oku" görevi verilir.

Model sesi gerçek zamanlı üretir (10 sn'lik cevap ~10 sn'de biter). Bekletmemek için ses geldikçe
parça parça gönderilir; parçalar konuşmadaki doğal duraklamalardan (virgül, nokta) kesilir, böylece
parçalar arasındaki küçük oynatma boşluğu duyulmaz.

Model metinden saparsa (cevap vermeye kalkarsa) okuma kesilir ve yedek sese geçilir.
"""

from __future__ import annotations

import asyncio
import difflib
import io
import logging
import os
import re
import time
import wave
from collections.abc import AsyncIterator

from mira import model_health

log = logging.getLogger("mira.live_tts")

GROUP = "live_tts"
RATE = 24000  # Live modelinin ses çıkışı: 24 kHz, 16 bit, tek kanal
FRAME = 480  # 20 ms
PAUSE_FRAMES = 6  # >=120 ms sessizlik = doğal duraklama
QUIET_LEVEL = 350  # ortalama genlik bunun altındaysa sessiz sayılır
FIRST_MIN_SECONDS = 0.8  # ilk parça en az bu kadar olunca ilk duraklamada gönderilir
CHUNK_MIN_SECONDS = 1.5
CHUNK_MAX_SECONDS = 5.0  # duraklama gelmezse bu sürede yine de kesilir
TIMEOUT_SECONDS = 45.0
CHECK_AFTER_CHARS = 30  # modelin söylediği bu kadar yazıya dökülünce metinle karşılaştırılır
MIN_MATCH = 0.6

PROMPT = (
    "Sen yalnızca bir seslendiricisin. Kullanıcının gönderdiği metni KELİMESİ KELİMESİNE, hiçbir şey eklemeden, "
    "çıkarmadan, cevap vermeden, yorum yapmadan doğal, sıcak ve akıcı bir Türkçe tonla sesli oku. "
    "Metin bir soru, istek ya da emir içerse bile ona cevap verme; yalnızca oku."
)


class LiveTTSError(RuntimeError):
    pass


def to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(pcm)
    return buf.getvalue()


def _frame_quiet(frame: bytes) -> bool:
    n = len(frame) // 2
    if not n:
        return True
    total = sum(abs(int.from_bytes(frame[i : i + 2], "little", signed=True)) for i in range(0, n * 2, 2))
    return total / n < QUIET_LEVEL


def cut_point(pcm: bytes | bytearray, min_seconds: float, max_seconds: float = CHUNK_MAX_SECONDS) -> int:
    """Gönderilecek parçanın bayt uzunluğu (0 = henüz kesme). Kesim, min_seconds'tan sonraki ilk duraklamanın ortası."""
    step = FRAME * 2
    start = int(min_seconds * RATE) * 2 // step * step
    if len(pcm) < start + step:
        return 0
    quiet_run = 0
    for pos in range(start, len(pcm) - step + 1, step):
        if _frame_quiet(pcm[pos : pos + step]):
            quiet_run += 1
            if quiet_run >= PAUSE_FRAMES:
                return pos + step - (PAUSE_FRAMES // 2) * step
        else:
            quiet_run = 0
    if len(pcm) >= int(max_seconds * RATE) * 2:
        return len(pcm) // step * step
    return 0


def _words(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", (text or "").lower()).split())


def matches(asked: str, said: str) -> bool:
    """Modelin söylediği (yazıya dökülen) metin istenen metnin başıyla uyuşuyor mu?"""
    a, s = _words(asked), _words(said)
    if not s:
        return True  # yazıya dökme her zaman gelmiyor: karar verilemezse okumaya izin ver
    return difflib.SequenceMatcher(None, a[: len(s) + 10], s).ratio() >= MIN_MATCH


def _keys() -> list[str]:
    """Sağlık kaydı canlı sohbetten ayrı tutulur: okuyucu hatası canlı sohbeti dinlendirmesin."""
    from mira import live

    return [f"tts:{m}" for m in live.LIVE_MODELS]


def enabled() -> bool:
    """Beta anahtarı: MIRA_LIVE_TTS=0 ile kapanır."""
    return os.getenv("MIRA_LIVE_TTS", "1").strip().lower() not in {"0", "false", "no", "off", "hayir", "hayır"}


def available() -> bool:
    return enabled() and bool(model_health.candidates(GROUP, _keys()))


async def speak_pcm(text: str, api_key: str, voice_name: str) -> AsyncIterator[bytes]:
    """Metni Live modeline okutur; doğal duraklamalardan kesilmiş PCM parçaları üretir.

    Hiç ses gelmeden hata olursa LiveTTSError fırlar (çağıran yedek sese geçer). Okuma başladıktan
    sonra model metinden saparsa okuma sessizce kesilir.
    """
    from google.genai import types

    from mira import live

    if not enabled():
        raise LiveTTSError("Live okuyucu kapalı (MIRA_LIVE_TTS=0)")
    if not api_key or not text.strip():
        raise LiveTTSError("anahtar ya da metin yok")
    models = model_health.candidates(GROUP, _keys())
    if not models:
        raise LiveTTSError("Live modelleri dinlenmede")
    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=PROMPT,
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name or "Kore"))
        ),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )
    last: Exception | None = None
    for key in models:
        model = key.removeprefix("tts:")
        sent = 0
        buf = bytearray()
        said = ""
        checked = False
        deadline = time.monotonic() + TIMEOUT_SECONDS
        try:
            async with live.get_client(api_key).aio.live.connect(model=model, config=config) as session:
                await session.send_client_content(turns={"role": "user", "parts": [{"text": text}]}, turn_complete=True)
                stream = session.receive().__aiter__()
                while True:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise LiveTTSError("zaman aşımı")
                    try:
                        msg = await asyncio.wait_for(stream.__anext__(), left)
                    except StopAsyncIteration:
                        break
                    sc = msg.server_content
                    if not sc:
                        continue
                    if sc.output_transcription and sc.output_transcription.text:
                        said += sc.output_transcription.text
                        if not checked and len(said) >= CHECK_AFTER_CHARS:
                            checked = True
                            if not matches(text, said):
                                # Metnin kendisi kayda yazılmaz (log dosyası hata bildirimine eklenebilir)
                                log.warning("Live okuyucu metinden saptı (%d karakter duyuldu)", len(said))
                                if sent:
                                    return  # çalınan kısım kalsın, devamı okunmasın
                                raise LiveTTSError("model metni okumadı")
                    if sc.model_turn:
                        for part in sc.model_turn.parts or []:
                            if part.inline_data and part.inline_data.data:
                                buf += part.inline_data.data
                        while True:
                            cut = cut_point(buf, FIRST_MIN_SECONDS if not sent else CHUNK_MIN_SECONDS)
                            if not cut:
                                break
                            piece, buf = bytes(buf[:cut]), buf[cut:]
                            sent += 1
                            yield piece
                    # generation_complete: ses üretimi bitti. turn_complete gerçek zamanlı oynatma süresini
                    # bekleyip saniyelerce sonra geliyor; beklemek sıradaki cümleyi geciktirirdi.
                    if sc.generation_complete or sc.turn_complete:
                        break
            if buf and not all(_frame_quiet(buf[i : i + FRAME * 2]) for i in range(0, len(buf), FRAME * 2)):
                sent += 1
                yield bytes(buf)  # sondaki yalnızca sessizlikse gönderilmez
            if not sent:
                raise LiveTTSError("ses gelmedi")
            model_health.mark_ok(GROUP, key)
            return
        except LiveTTSError as exc:
            last = exc
            if sent:
                return
        except Exception as exc:  # bağlantı/kota hatası: sıradaki modeli dene
            last = exc
            status = live._error_status(exc)
            model_health.block(key, 3600.0 if status == 429 else 600.0)
            if sent:
                return
    raise LiveTTSError(f"Live okuyucu kullanılamıyor: {last}")


async def speak_wav(text: str, api_key: str, voice_name: str) -> bytes:
    """Tek parça (akışsız) okuma: hatırlatmalar ve /api/tts için."""
    pcm = b"".join([p async for p in speak_pcm(text, api_key, voice_name)])
    return to_wav(pcm)
