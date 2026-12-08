from __future__ import annotations

import base64
import io
import re
import wave

import httpx

from mira import model_health

GEMINI_VOICES: list[dict[str, str]] = [
    {"id": "gemini:Kore", "label": "★ Kore (Gemini — Gerçekçi Doğal Kadın)"},
    {"id": "gemini:Aoede", "label": "★ Aoede (Gemini — Sıcak & Samimi Kadın)"},
    {"id": "gemini:Zephyr", "label": "★ Zephyr (Gemini — Canlı Kadın)"},
    {"id": "gemini:Leda", "label": "★ Leda (Gemini — Genç & Enerjik Kadın)"},
    {"id": "gemini:Puck", "label": "★ Puck (Gemini — Doğal Erkek)"},
    {"id": "gemini:Charon", "label": "★ Charon (Gemini — Derin Jarvis Erkek)"},
]

ELEVENLABS_VOICES: list[dict[str, str]] = [
    {"id": "elevenlabs:EXAVITQu4vr4xnSDxMaL", "label": "★ Sarah (ElevenLabs — Gerçekçi Türkçe)"},
    {"id": "elevenlabs:cgSgspJ2msm6clMCkdW9", "label": "★ Jessica (ElevenLabs — Doğal Kadın)"},
    {"id": "elevenlabs:9BWtsMINqrJLrRacOk9x", "label": "★ Aria (ElevenLabs — Sıcak Kadın)"},
    {"id": "elevenlabs:CwhRBWXzGAHq8TQ4Fs17", "label": "★ Roger (ElevenLabs — Jarvis Erkek)"},
    {"id": "elevenlabs:iP95p4xoKVk53GoZ742B", "label": "★ Chris (ElevenLabs — Samimi Erkek)"},
]

VOICE_PRESETS: list[dict[str, str]] = [
    {"id": "tr-TR-EmelNeural", "label": "Emel — Ücretsiz Anadil Türkçe"},
    {"id": "tr-TR-AhmetNeural", "label": "Ahmet — Ücretsiz Anadil Erkek"},
    {"id": "en-US-AvaMultilingualNeural", "label": "Ava — Çok Dilli Kadın"},
    {"id": "en-US-AndrewMultilingualNeural", "label": "Andrew — Çok Dilli Erkek"},
]

_TR_PRONUNCIATION: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bMIRA\b"), "Mira"),
    (re.compile(r"\bMİRA\b"), "Mira"),
    (re.compile(r"\bSpotify\b", re.I), "Sıpotifay"),
    (re.compile(r"\bYouTube\b", re.I), "Yutub"),
    (re.compile(r"\bVS\s*Code\b", re.I), "Vi Es Kod"),
    (re.compile(r"\bWi-?Fi\b", re.I), "vayfay"),
    (re.compile(r"\bCPU\b"), "işlemci"),
    (re.compile(r"\bRAM\b"), "rem"),
    (re.compile(r"\bPDF\b"), "pi di ef"),
    (re.compile(r"\bPowerShell\b", re.I), "Pavırşel"),
    (re.compile(r"\bChrome\b", re.I), "Krom"),
    (re.compile(r"\bDiscord\b", re.I), "Diskord"),
    (re.compile(r"\bWhatsApp\b", re.I), "Vatsap"),
    (re.compile(r"\bAI\b"), "yapay zekâ"),
    (re.compile(r"%(\d+)"), r"yüzde \1"),
    (re.compile(r"\biPhone\b", re.I), "ayfon"),
    (re.compile(r"\bNetflix\b", re.I), "Netfliks"),
    (re.compile(r"\bWindows\b"), "Vindovs"),
    (re.compile(r"\bExcel\b"), "Eksel"),
    (re.compile(r"\bChatGPT\b", re.I), "Çet Ci Pi Ti"),
    (re.compile(r"\bOpenAI\b", re.I), "Open Ey Ay"),
    (re.compile(r"\bGmail\b", re.I), "Ci meyl"),
    (re.compile(r"\bUSB\b"), "yu es bi"),
    (re.compile(r"\bSMS\b"), "es em es"),
]

# Kısaltmalar ve birimler: hangi ses okursa okusun Türkçe açılımı söylensin ("Dr." -> "Doktor").
# Seslendirici "Prof." gibi kısaltmaları harf harf ya da İngilizce okuyabiliyordu. Kesme işaretli ek
# alanlar ("TL'ye") olduğu gibi bırakılır; açılım eki bozardı.
_TR_ABBREVIATIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bProf\.\s*"), "Profesör "),
    (re.compile(r"\bDoç\.\s*"), "Doçent "),
    (re.compile(r"\bDr\.\s*"), "Doktor "),
    (re.compile(r"\bAv\.\s*"), "Avukat "),
    (re.compile(r"\bUzm\.\s*"), "Uzman "),
    (re.compile(r"\bMüh\.\s*"), "Mühendis "),
    (re.compile(r"\bSn\.\s*"), "Sayın "),
    (re.compile(r"\bvb\.?(?=[\s,;)]|$)"), "ve benzeri"),
    (re.compile(r"\bvs\.?(?=[\s,;)]|$)"), "vesaire"),
    (re.compile(r"\b[öÖ]rn?\.\s*"), "örneğin "),
    (re.compile(r"\bbkz\.\s*"), "bakınız "),
    (re.compile(r"\bMah\.\s*"), "Mahallesi "),
    (re.compile(r"\bCad\.\s*"), "Caddesi "),
    (re.compile(r"\bSok\.\s*"), "Sokağı "),
    (re.compile(r"\bApt\.\s*"), "Apartmanı "),
    (re.compile(r"\bNo:\s*(\d)"), r"numara \1"),
    (re.compile(r"(\d+(?:[.,]\d+)*)\s*km/sa?\b"), r"saatte \1 kilometre"),
    (re.compile(r"(\d)\s*m²"), r"\1 metrekare"),
    (re.compile(r"(\d)\s*km\b(?!')"), r"\1 kilometre"),
    (re.compile(r"(\d)\s*kg\b(?!')"), r"\1 kilogram"),
    (re.compile(r"(\d)\s*cm\b(?!')"), r"\1 santimetre"),
    (re.compile(r"(\d)\s*dk\b\.?(?!')"), r"\1 dakika"),
    (re.compile(r"(\d)\s*sn\b\.?(?!')"), r"\1 saniye"),
    (re.compile(r"(\d)\s*°\s*C\b(?!')"), r"\1 derece"),
    (re.compile(r"(\d)\s*°(?!\s*C)"), r"\1 derece"),
    (re.compile(r"(\d)\s*TL\b(?!')"), r"\1 lira"),
    (re.compile(r"₺\s*(\d+(?:[.,]\d+)*)"), r"\1 lira"),
    (re.compile(r"(\d+(?:[.,]\d+)*)\s*₺"), r"\1 lira"),
    (re.compile(r"\$\s*(\d+(?:[.,]\d+)*)"), r"\1 dolar"),
    (re.compile(r"€\s*(\d+(?:[.,]\d+)*)"), r"\1 avro"),
    (re.compile(r"(\d+(?:[.,]\d+)*)\s*€"), r"\1 avro"),
]


def clean_for_speech(text: str, turkish_phonetics: bool = True, turkish_text: bool = True) -> str:
    """Markdown, kod blokları, emojiler ve yabancı kelimeleri doğal Türkçe okuma için temizler.

    turkish_text=False: metin İngilizce (arayüz dili English); Türkçe kısaltma açılımları (km/sa → saatte…) uygulanmaz.
    """
    s = re.sub(r"```[\s\S]*?```", " Kod bloğu ekranda gösteriliyor. " if turkish_text else " The code is on the screen. ", text)
    s = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"[#*_~>|•▪▸◆►]", " ", s)
    # Emojiler: çoğu U+10000 üstünde, ama ❤ ☺ ✨ ⭐ gibi bazıları temel düzlemde; seslendirici bunları
    # "heart" diye okuyordu. Birleştiriciler (FE0F, 200D, 20E3) de atılır.
    s = re.sub(r"[\U00010000-\U0010ffff☀-➿⬀-⯿︀-️‍⃣]", "", s)
    s = re.sub(r"\s*[-–—]{2,}\s*", ", ", s)
    if turkish_text:
        for pat, repl in _TR_ABBREVIATIONS:
            s = pat.sub(repl, s)
    if turkish_phonetics and turkish_text:
        for pat, repl in _TR_PRONUNCIATION:
            s = pat.sub(repl, s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:1500]


class SentenceBuffer:
    """Akış halindeki token'ları doğal tonlamayı bozmadan cümle bloklarına böler."""

    # "Dr. Ayşe" ya da "Prof. Dr." gibi kısaltmaların noktası cümle sonu sayılmasın (yoksa araya duraklama girer)
    _END_RE = re.compile(
        r"((?<!\bDr)(?<!\bProf)(?<!\bDoç)(?<!\bAv)(?<!\bSn)(?<!\bMah)(?<!\bCad)(?<!\bSok)(?<!\bvb)(?<!\bvs)(?<!\börn)"
        r"[.!?…]+(?:\s+|$)|\n+)"
    )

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


def _pcm_to_wav(pcm_bytes: bytes, sample_rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


# Yeniden eskiye. gemini-2.5-flash-preview-tts kotası doldu (429); kotalı/kaldırılmış model
# model_health ile bir süre atlanır, böylece her cümlede önce başarısız istek beklenmez.
PROVIDER_REST_SECONDS = 600.0
GEMINI_TTS_MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-2.5-flash-preview-tts")
# Gemini sesinde cevap bu uzunluğa kadar tek istekle seslendirilir (kısa cevaplar = 1 istek). Çok büyük
# olursa uzun cevapta ses, metnin tamamı yazılana kadar bekliyordu (araç kullanan cevapta ~20 sn).
GEMINI_TTS_CHUNK_CHARS = 250


async def _gemini_tts(text: str, api_key: str, voice_name: str = "Kore") -> tuple[bytes, str]:
    last: Exception | str = "hepsi dinlenmede (kota ya da önceki hata)"
    for model in model_health.candidates("gemini_tts", GEMINI_TTS_MODELS):
        try:
            out = await _gemini_tts_once(model, text, api_key, voice_name)
            model_health.mark_ok("gemini_tts", model)
            return out
        except Exception as exc:
            status = model_health.status_of(exc)
            if status in {404, 410}:
                model_health.mark_failed(model, status)
            else:
                # Her hata modeli dinlendirir: aksi halde bir cümle yedek sese düşüp sonraki
                # cümle yeniden Gemini'ye döner ve ses cümleden cümleye değişir.
                model_health.block(model, _retry_seconds(exc))
            last = exc
    raise RuntimeError(f"Gemini TTS modelleri kullanılamıyor: {last}")


def _retry_seconds(exc: BaseException) -> float:
    """Kota hatasında Google'ın bildirdiği bekleme süresi (günlük kota saatler sürer), yoksa varsayılan."""
    response = getattr(exc, "response", None)
    text = getattr(response, "text", "") or ""
    match = re.search(r'"retryDelay":\s*"(\d+)(?:\.\d+)?s"', text)
    return max(PROVIDER_REST_SECONDS, float(match.group(1))) if match else PROVIDER_REST_SECONDS


def gemini_voice_notice(voice: str) -> str:
    """Gemini sesi seçili ama kota/hata yüzünden yedek ses çalıyorsa kullanıcıya gösterilecek kısa not ("" = sorun yok).

    Ücretsiz Gemini anahtarında ses modeli başına günde yalnızca 10 istek var; dolunca ses sessizce
    Emel'e geçiyordu ve kullanıcı "ses hep aynı" sanıyordu.
    """
    if not voice.startswith("gemini:"):
        return ""
    wait = model_health.wait_seconds(GEMINI_TTS_MODELS)
    if wait <= 0:
        return ""
    from mira import live_tts

    if live_tts.available():
        return ""  # aynı ses canlı sohbet modeliyle okunuyor; kullanıcı farkı duymaz
    name = voice.split(":", 1)[1] or "Gemini"
    backup = "Ahmet" if fallback_voice(voice).startswith("tr-TR-Ahmet") else "Emel"
    if wait == float("inf"):
        return f"{name} sesi şu an kullanılamıyor; yerine {backup} sesi çalıyor."
    hours, minutes = int(wait // 3600), int(wait % 3600 // 60)
    when = f"{hours} saat {minutes} dakika" if hours else f"{max(1, minutes)} dakika"
    return (
        f"Gemini'nin ücretsiz ses kotası doldu ve canlı sohbet modeli de şu an okuyamıyor; {name} yerine {backup} sesi çalıyor. "
        f"Yaklaşık {when} sonra {name} geri gelir. Canlı sohbetin sesi bundan etkilenmez."
    )


def fallback_voice(voice: str) -> str:
    """Bulut sesi kullanılamadığında aynı cinsiyetteki ücretsiz Türkçe ses."""
    male = ("Puck", "Charon", "CwhRBWXzGAHq8TQ4Fs17", "iP95p4xoKVk53GoZ742B")
    return "tr-TR-AhmetNeural" if voice.split(":", 1)[-1] in male else "tr-TR-EmelNeural"


async def _gemini_tts_once(model: str, text: str, api_key: str, voice_name: str) -> tuple[bytes, str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [
            {
                "parts": [
                    # Yalnız okunacak metin gönderilir. Eskiden başa "...bir Türk gibi oku:" talimatı
                    # ekleniyordu; yeni TTS modelleri bunu metnin parçası sanıp yüksek sesle okuyor.
                    {"text": text}
                ]
            }
        ],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice_name or "Kore"}
                }
            },
        },
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, json=payload, headers={"x-goog-api-key": api_key})
        resp.raise_for_status()
        data = resp.json()
        inline = data["candidates"][0]["content"]["parts"][0]["inlineData"]
        raw = base64.b64decode(inline["data"])
        mime = (inline.get("mimeType") or "").lower()
        if "wav" in mime or "mpeg" in mime or "mp3" in mime or "ogg" in mime:
            return raw, mime.split(";")[0]
        return _pcm_to_wav(raw, 24000), "audio/wav"


async def _elevenlabs_tts(text: str, api_key: str, voice_id: str) -> tuple[bytes, str]:
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"}
    payload = {
        "text": text,
        "model_id": "eleven_flash_v2_5",
        "language_code": "tr",
        "voice_settings": {"stability": 0.45, "similarity_boost": 0.80, "style": 0.30},
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.content, "audio/mpeg"


async def _local_tts(text: str, url: str) -> tuple[bytes, str]:
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, json={"input": text, "language": "tr", "response_format": "mp3"})
        resp.raise_for_status()
        mime = resp.headers.get("content-type", "audio/mpeg").split(";")[0]
        return resp.content, mime


# Arayüz İngilizceyken Türkçe Edge sesleri (Emel/Ahmet) İngilizce cevabı Türkçe aksanla okur:
# aynı cinsiyetten çok dilli bir sese geçilir. Gemini, ElevenLabs ve yerel sesler zaten çok dilli.
_ENGLISH_EDGE_VOICES = {"tr-TR-AhmetNeural": "en-US-AndrewMultilingualNeural"}
_ENGLISH_EDGE_DEFAULT = "en-US-AvaMultilingualNeural"


def voice_for_language(voice: str, lang: str) -> str:
    if lang != "en" or not voice.startswith("tr-TR-"):
        return voice
    return _ENGLISH_EDGE_VOICES.get(voice, _ENGLISH_EDGE_DEFAULT)


async def synthesize_speech_audio(
    text: str,
    voice: str = "tr-TR-EmelNeural",
    rate: str = "-2%",
    pitch: str = "-2Hz",
    gemini_api_key: str = "",
    elevenlabs_api_key: str = "",
    elevenlabs_voice_id: str = "EXAVITQu4vr4xnSDxMaL",
    local_tts_url: str = "",
    use_live: bool = True,
    lang: str = "tr",
) -> tuple[bytes, str]:
    """(audio_bytes, mime_type) döner. Gemini 2.5 Flash TTS, ElevenLabs, Yerel TTS veya Edge-TTS."""
    is_native_tr = voice.startswith("tr-TR")
    cleaned = clean_for_speech(text, turkish_phonetics=is_native_tr, turkish_text=lang != "en")
    if not cleaned:
        return b"", "audio/mpeg"

    if gemini_api_key and voice.startswith("gemini:"):
        vname = voice.split(":", 1)[1] or "Kore"
        try:
            return await _gemini_tts(cleaned, gemini_api_key, vname)
        except Exception as exc:
            print(f"[Mira Gemini TTS HATA] {exc}", flush=True)
        # TTS kotası dolunca aynı ses canlı sohbet modeliyle okunur (kotası ayrı)
        if use_live:
            from mira import live_tts

            try:
                return await live_tts.speak_wav(cleaned, gemini_api_key, vname), "audio/wav"
            except Exception as exc:
                print(f"[Mira Live okuyucu HATA] {exc}", flush=True)
        voice = fallback_voice(voice)

    if elevenlabs_api_key and voice.startswith("elevenlabs"):
        vid = voice.split(":", 1)[1] if ":" in voice else elevenlabs_voice_id
        if model_health.candidates("elevenlabs_tts", ("elevenlabs",)):
            try:
                return await _elevenlabs_tts(cleaned, elevenlabs_api_key, vid or elevenlabs_voice_id)
            except Exception:
                model_health.block("elevenlabs", PROVIDER_REST_SECONDS)
        voice = fallback_voice(voice)

    if local_tts_url and voice == "local":
        if model_health.candidates("local_tts", ("local_tts",)):
            try:
                return await _local_tts(cleaned, local_tts_url)
            except Exception:
                model_health.block("local_tts", PROVIDER_REST_SECONDS)
        voice = "tr-TR-EmelNeural"

    # Anahtarı olmayan bulut sesi seçiliyse de ücretsiz sese düş
    if voice.startswith(("gemini:", "elevenlabs")) or voice == "local":
        voice = fallback_voice(voice)

    import edge_tts

    is_native_tr = voice.startswith("tr-TR")
    effective_rate = rate if is_native_tr else "+0%"
    effective_pitch = pitch if is_native_tr else "+0Hz"
    communicate = edge_tts.Communicate(cleaned, voice=voice, rate=effective_rate, pitch=effective_pitch)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks), "audio/mpeg"


async def synthesize_speech_mp3(text: str, voice: str = "tr-TR-EmelNeural", rate: str = "-2%", **kwargs) -> bytes:
    audio, _ = await synthesize_speech_audio(text, voice=voice, rate=rate, **kwargs)
    return audio


async def synthesize_speech_b64(text: str, voice: str = "tr-TR-EmelNeural", rate: str = "-2%", **kwargs) -> tuple[str, str]:
    audio, mime = await synthesize_speech_audio(text, voice=voice, rate=rate, **kwargs)
    return (base64.b64encode(audio).decode("ascii") if audio else ""), mime
