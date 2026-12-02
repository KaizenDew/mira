"""Bilgisayarda tarayıcısız sesli Mira: arka planda "Hey Mira" bekler, Gemini Live ile konuşur.

Tarayıcıdaki arayüz kapalıyken de çalışır. start.ps1 bunu Mira ile birlikte başlatır.

- **Uyandırma:** "Hey Mira" tamamen bilgisayarda, internetsiz algılanır (Vosk, telefondakiyle aynı
  kelime listesi ve eşik). Bu sırada ses hiçbir yere gönderilmez. Sessizlikte tanıyıcı çalışmaz.
  Ayrıca Ctrl+Alt+M kısayolu da sohbeti başlatır; sohbet sürerken basınca sohbeti bitirir.
- **Sohbet:** Mira sunucusuna /ws üzerinden bağlanır ve tarayıcıdaki canlı sohbetin aynısını kurar
  (Gemini Live, 16 kHz giriş / 24 kHz çıkış). Bilgisayarda yankı giderici olmadığı için Mira
  konuşurken mikrofon sese gönderilmez (yarı çift yönlü); sözünü kesmek için kısayola bas.
- **Yedek:** Gemini Live kullanılamazsa (kota, bağlantı) Türkçe konuşma bilgisayarda yazıya
  çevrilir (Vosk Türkçe modeli) ve Mira'nın normal sesiyle cevap çalınır.
- **Onay:** Riskli bir işlem için Windows onay penceresi açılır (İzin ver / Reddet).
- **Bitiş:** "görüşürüz", "bu kadar" gibi bir vedayla, 30 sn sessizlikle ya da kısayolla.

Çalıştırma:  .venv\\Scripts\\pythonw.exe -m mira.desktop_voice
Ses modelleri (bir kere iner): data/vosk-wake (İngilizce küçük model, uyandırma için),
data/vosk-tr (Türkçe küçük model, yalnızca yedek için).
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import queue
import re
import shutil
import tempfile
import threading
import time
import urllib.request
import zipfile
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mira.config import PROJECT_ROOT, load_settings
from mira.ducking import Ducker

log = logging.getLogger("mira.desktop_voice")

RATE_IN = 16000
RATE_OUT = 24000
FRAME = 1600  # 100 ms
IDLE_END_SECONDS = 30.0
HOTKEY_LABEL = "Ctrl+Alt+M"

WAKE_MODEL = ("vosk-model-small-en-us-0.15", "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip")
TR_MODEL = ("vosk-model-small-tr-0.3", "https://alphacephei.com/vosk/models/vosk-model-small-tr-0.3.zip")
ANDROID_WAKE_MODEL = PROJECT_ROOT / "android" / "app" / "src" / "main" / "assets" / "vosk-model"

# ---------------------------------------------------------------- uyandırma (telefondakiyle aynı)
WAKE_GRAMMAR = [
    "hey mira", "hey meera", "hey", "mirror", "here", "amir", "era", "okay", "amen", "human",
    "heaven", "hey man", "hemming", "gel", "lemon", "melissa", "miss", "me", "mean", "meal", "[unk]",
]
WAKE_MIN_CONF = 0.3
GATE_HOLD_SECONDS = 1.8
GATE_MIN_LEVEL = 90.0
PRE_ROLL_FRAMES = 4


def wake_confirmed(result_json: str, min_conf: float = WAKE_MIN_CONF) -> bool:
    """Vosk sonucu "hey" + "mira/meera" art arda ve ikisi de yeterince eminse uyandırır."""
    try:
        words = json.loads(result_json).get("result") or []
    except ValueError:
        return False
    for a, b in zip(words, words[1:]):
        if a.get("word") == "hey" and b.get("word") in {"mira", "meera"}:
            if min(float(a.get("conf", 0)), float(b.get("conf", 0))) >= min_conf:
                return True
    return False


def wake_words(result_json: str, min_conf: float = WAKE_MIN_CONF) -> tuple[dict, dict] | None:
    """İlk aşamanın bulduğu "hey" + "mira/meera" kelimeleri (zamanlarıyla); yoksa None."""
    try:
        words = json.loads(result_json).get("result") or []
    except ValueError:
        return None
    for a, b in zip(words, words[1:]):
        if a.get("word") == "hey" and b.get("word") in {"mira", "meera"}:
            if min(float(a.get("conf", 0)), float(b.get("conf", 0))) >= min_conf:
                return a, b
    return None


# İkinci aşama: aynı ses listesiz (serbest) çözülünce "mira"ya benzeyen bir kelime duyulmalı.
# Gerçek "Hey Mira" serbest çözümde "hey mira / mirror / myra / meta" olur; "Hey Melis", "hey Mila",
# "hey bir dakika" ise "melissa", "mila", "medicine" gibi başka kelimelere gider. Video ve sohbetle
# yapılan ölçümde yanlış uyanma saatte ~42'den 0'a indi (telefondaki WakeWord.kt ile aynı kural).
MIRA_LIKE = frozenset({
    "mira", "meera", "mirror", "myra", "meta", "nita", "mirra", "amira", "mera", "miro", "mirah", "nira",
    "neera", "meara",
})
# "kira", "lira", "nida" çıkarıldı (2026-12-01): gündelik Türkçe kelimeler; kalabalıkta "...lira..." Mira sanılıyordu
MIRA_ENDINGS = ("mira", "myra", "mera", "meera", "mirror", "mirra", "nira", "nita", "meta")
VERIFY_BEFORE = 0.25  # "hey"den önce alınan ses (sn)
VERIFY_AFTER = 0.35  # "mira"dan sonra alınan ses (sn)
# Arka planda konuşma/video varken tek pencere gerçek "Hey Mira"yı sık kaçırıyordu (15'te 9). Şüpheli an
# birkaç farklı kesimle çözülür, biri "mira"ya benzerse yeter: 15'te 12, yanlış uyanma yine 0 (2026-11-30).
VERIFY_WINDOWS = ((VERIFY_BEFORE, VERIFY_AFTER), (0.1, 0.2), (0.4, 0.6), (0.0, 0.5))
WAKE_BUFFER_SECONDS = 20.0  # tanıyıcıya verilen sesin en fazla bu kadarı tutulur


def mira_like(free_text: str) -> bool:
    return any(w in MIRA_LIKE or w.endswith(MIRA_ENDINGS) for w in (free_text or "").lower().split())


def verify_segment(
    audio: bytes, dropped_samples: int, hey: dict, mira: dict, before: float = VERIFY_BEFORE, after: float = VERIFY_AFTER
) -> bytes:
    """Tanıyıcıya verilen sesten (baştan atılan örnek sayısıyla) "hey ... mira" kısmını keser."""
    start = max(0, int((float(hey["start"]) - before) * RATE_IN) - dropped_samples)
    end = max(start, int((float(mira["end"]) + after) * RATE_IN) - dropped_samples)
    return audio[start * 2 : end * 2]


class WakeDetector:
    """İki aşamalı "Hey Mira": kısa listeyle yakalar, şüpheli anı serbest tanımayla doğrular."""

    def __init__(self, model: Any) -> None:
        from vosk import KaldiRecognizer

        self.model = model
        self.rec = KaldiRecognizer(model, RATE_IN, json.dumps(WAKE_GRAMMAR))
        self.rec.SetWords(True)
        self.audio = bytearray()  # son Reset'ten beri tanıyıcıya verilen ses
        self.dropped = 0  # tampondan baştan atılan örnek sayısı (kelime zamanları baştan sayılır)

    def reset(self) -> None:
        # Vosk Reset() kelime zamanlarını sıfırlamıyor, saymaya devam ediyor. Eskiden burada dropped=0
        # yapılınca doğrulama sesin bittiği yerden sonrasını (boşluğu) kesiyor ve ilk uyanmadan sonraki
        # her gerçek "Hey Mira" reddediliyordu (günlükte "duyulan: ' /  /  / '", 29 Kasım'dan beri).
        self.rec.Reset()
        self.dropped += len(self.audio) // 2
        self.audio.clear()

    def feed(self, pcm: bytes) -> bool:
        self.audio += pcm
        limit = int(WAKE_BUFFER_SECONDS * RATE_IN) * 2
        if len(self.audio) > limit:
            cut = len(self.audio) - limit
            del self.audio[:cut]
            self.dropped += cut // 2
        if self.rec.AcceptWaveform(pcm):
            return self._check(self.rec.Result())
        partial = json.loads(self.rec.PartialResult()).get("partial", "")
        # Anlık sonuçta göründüyse son kararı hemen iste: hem hızlı hem arka plan sesinde daha isabetli
        if "hey mira" in partial or "hey meera" in partial:
            return self._check(self.rec.FinalResult())
        return False

    def _check(self, result_json: str) -> bool:
        found = wake_words(result_json)
        if found is None:
            return False
        from vosk import KaldiRecognizer

        audio = bytes(self.audio)
        silence = bytes(2 * int(0.2 * RATE_IN))
        heard = []
        for before, after in VERIFY_WINDOWS:
            seg = verify_segment(audio, self.dropped, *found, before=before, after=after)
            free = KaldiRecognizer(self.model, RATE_IN)
            free.AcceptWaveform(silence + seg + silence)
            text = json.loads(free.FinalResult()).get("text", "")
            if mira_like(text):
                return True
            heard.append(text)
        log.info("Hey Mira'ya benzeyen ses doğrulanmadı (duyulan: %r)", " / ".join(heard))
        return False


class NoiseGate:
    """Ortam gürültüsünün belirgin üstünde ses gelince açılır; sessizlikte tanıyıcı çalışmasın."""

    def __init__(self) -> None:
        self.floor = 300.0
        self.open_until = 0.0
        self.is_open = False

    def update(self, level: float, now: float) -> bool:
        if level > max(self.floor * 2.5, GATE_MIN_LEVEL):
            self.open_until = now + GATE_HOLD_SECONDS
        # Sessizlikte hızlı, ses varken yavaş uyum: açık televizyon kapıyı hep açık tutmasın
        rate = 0.002 if self.is_open else 0.02
        self.floor = self.floor * (1 - rate) + level * rate
        return now < self.open_until


# ---------------------------------------------------------------- sohbetin bitişi (web ile aynı)
END_PHRASES = {
    "görüşürüz", "görüşmek üzere", "hoşça kal", "hoşçakal", "bay bay", "bye bye", "güle güle",
    "bu kadar", "şimdilik bu kadar", "tamam bu kadar", "bu kadar yeter", "yeter", "tamam yeter",
    "sohbeti bitir", "sohbeti kapat", "konuşmayı bitir", "dinlemeyi bırak", "beni dinleme", "sus artık",
    "teşekkürler bu kadar", "sağ ol bu kadar", "sağol bu kadar", "iyi geceler",
    "kapat", "kapatabilirsin", "sohbeti kapatabilirsin", "bay", "hadi bay", "kendine iyi bak",
    "yok başka bir şey", "başka bir şey yok", "yok bu kadar", "hayır bu kadar",
}


def _normalize(text: str) -> str:
    text = (text or "").replace("I", "ı").replace("İ", "i").lower()
    text = re.sub(r"[.,!?;:…\"'’]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_end_phrase(text: str, name: str = "Mira") -> bool:
    said = _normalize(text)
    filler = ["tamam", "tamamdır", "eyvallah", "peki", "hadi", "o zaman", "şimdilik", "artık",
              "teşekkürler", "teşekkür ederim", "sağ ol", "sağol", "hey", _normalize(name)]
    changed = True
    while changed and said:
        changed = False
        for f in filler:
            if said == f:
                return False
            if said.startswith(f + " "):
                said, changed = said[len(f) + 1:], True
            if said.endswith(" " + f):
                said, changed = said[: -(len(f) + 1)], True
    return said in END_PHRASES


class UtteranceDetector:
    """Yedek mod için: konuşma başlayınca toplar, ~1,2 sn sessizlikte bitirir (en fazla 15 sn)."""

    def __init__(self, end_silence: float = 1.2, max_seconds: float = 15.0) -> None:
        self.end_frames = int(end_silence * 10)
        self.max_frames = int(max_seconds * 10)
        self.floor = 300.0
        self.frames: list[bytes] = []
        self.silent = 0
        self.speaking = False

    def push(self, pcm: bytes, level: float) -> bytes | None:
        loud = level > max(self.floor * 3.0, 250.0)
        if not self.speaking:
            self.floor = self.floor * 0.95 + level * 0.05
            if loud:
                self.speaking, self.frames, self.silent = True, [pcm], 0
            return None
        self.frames.append(pcm)
        self.silent = 0 if loud else self.silent + 1
        if self.silent >= self.end_frames or len(self.frames) >= self.max_frames:
            out = b"".join(self.frames)
            self.speaking, self.frames, self.silent = False, [], 0
            return out
        return None


def pcm_level(pcm: bytes) -> float:
    import numpy as np

    samples = np.frombuffer(pcm, dtype=np.int16)
    return float(np.abs(samples).mean()) if samples.size else 0.0


# ---------------------------------------------------------------- ses modelleri


def ensure_model(target: Path, name: str, url: str, copy_from: Path | None = None) -> Path:
    """Model yoksa bir kere indirir (ya da Android uygulamasının yanındaki kopyadan alır)."""
    if (target / "am" / "final.mdl").exists():
        return target
    if copy_from and (copy_from / "am" / "final.mdl").exists():
        shutil.copytree(copy_from, target, dirs_exist_ok=True)
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        zpath = Path(tmp) / "model.zip"
        log.info("Ses modeli indiriliyor: %s", url)
        urllib.request.urlretrieve(url, zpath)
        with zipfile.ZipFile(zpath) as z:
            z.extractall(tmp)
        shutil.move(str(Path(tmp) / name), str(target))
    return target


# ---------------------------------------------------------------- ses giriş / çıkış


class Mic:
    """16 kHz mono 100 ms'lik PCM kareleri; okuma kuyruktan."""

    def __init__(self) -> None:
        import sounddevice as sd

        self.q: queue.Queue[bytes] = queue.Queue(maxsize=200)
        self.stream = sd.RawInputStream(samplerate=RATE_IN, blocksize=FRAME, channels=1, dtype="int16", callback=self._cb)
        self.stream.start()

    def _cb(self, data: Any, frames: int, t: Any, status: Any) -> None:
        try:
            self.q.put_nowait(bytes(data))
        except queue.Full:
            pass

    def read(self, timeout: float = 1.0) -> bytes | None:
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None

    def drain(self) -> None:
        while not self.q.empty():
            self.q.get_nowait()

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()


class Player:
    """24 kHz PCM'i boşluksuz çalar; stop() kuyruğu anında boşaltır."""

    def __init__(self, rate: int = RATE_OUT) -> None:
        import sounddevice as sd

        self.buf = bytearray()
        self.lock = threading.Lock()
        self.last_audio = 0.0
        self.stream = sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16", blocksize=1200, callback=self._cb)
        self.stream.start()

    def _cb(self, out: Any, frames: int, t: Any, status: Any) -> None:
        need = frames * 2
        with self.lock:
            chunk = bytes(self.buf[:need])
            del self.buf[:need]
        if chunk:
            self.last_audio = time.monotonic()
        out[: len(chunk)] = chunk
        if len(chunk) < need:
            out[len(chunk):] = b"\x00" * (need - len(chunk))

    def enqueue(self, pcm: bytes) -> None:
        with self.lock:
            self.buf.extend(pcm)

    def stop(self) -> None:
        with self.lock:
            self.buf.clear()

    @property
    def playing(self) -> bool:
        # Arabellekte ses varsa ya da son kare 0,3 sn içinde çalındıysa (hoparlör kuyruğu)
        with self.lock:
            pending = bool(self.buf)
        return pending or time.monotonic() - self.last_audio < 0.3

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()


def chime(up: bool = True) -> None:
    """Uyanınca / bitince kısa, yumuşak bir ses."""
    try:
        import numpy as np
        import sounddevice as sd

        t = np.linspace(0, 0.16, int(RATE_OUT * 0.16), endpoint=False)
        f = np.linspace(660, 990, t.size) if up else np.linspace(880, 520, t.size)
        tone = (np.sin(2 * np.pi * f * t) * np.hanning(t.size) * 0.18 * 32767).astype(np.int16)
        sd.play(tone, RATE_OUT, blocking=True)
    except Exception:
        pass


def play_file_blocking(data: bytes, mime: str) -> None:
    """Yedek moddaki tek cümlelik sesi (mp3/wav) Windows'un kendi oynatıcısıyla (MCI) çalar."""
    import ctypes

    ext = ".wav" if "wav" in (mime or "") else ".mp3"
    fd, path = tempfile.mkstemp(suffix=ext)
    os.write(fd, data)
    os.close(fd)
    mci = ctypes.windll.winmm.mciSendStringW
    alias = f"mira{threading.get_ident()}"
    try:
        mci(f'open "{path}" alias {alias}', None, 0, None)
        mci(f"play {alias} wait", None, 0, None)
    finally:
        mci(f"close {alias}", None, 0, None)
        Path(path).unlink(missing_ok=True)


# ---------------------------------------------------------------- Windows yardımcıları


def ask_approval_dialog(name: str, arguments: str) -> bool:
    import ctypes

    MB_YESNO, MB_ICONQUESTION, MB_TOPMOST, MB_SETFOREGROUND, IDYES = 0x4, 0x20, 0x40000, 0x10000, 6
    args = (arguments or "").strip()
    if len(args) > 400:
        args = args[:400] + "…"
    text = f"Mira şu işlemi yapmak istiyor:\n\n{name}\n{args}\n\nİzin veriyor musun?"
    flags = MB_YESNO | MB_ICONQUESTION | MB_TOPMOST | MB_SETFOREGROUND
    return ctypes.windll.user32.MessageBoxW(None, text, "Mira · onay", flags) == IDYES


def single_instance(name: str = "Local\\MiraDesktopVoice") -> Any:
    import ctypes

    handle = ctypes.windll.kernel32.CreateMutexW(None, False, name)
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


def hotkey_thread(on_press: Callable[[], None]) -> threading.Thread:
    """Ctrl+Alt+M genel kısayolu (başka bir program kullanıyorsa sessizce devre dışı)."""
    import ctypes
    from ctypes import wintypes

    def run() -> None:
        user32 = ctypes.windll.user32
        MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, WM_HOTKEY = 0x1, 0x2, 0x4000, 0x0312
        if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("M")):
            log.warning("%s kısayolu alınamadı (başka bir program kullanıyor olabilir)", HOTKEY_LABEL)
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                on_press()

    th = threading.Thread(target=run, name="mira-hotkey", daemon=True)
    th.start()
    return th


# ---------------------------------------------------------------- sohbet oturumu


class DesktopVoice:
    def __init__(self) -> None:
        self.cfg = load_settings()
        self.ws_url = f"ws://127.0.0.1:{self.cfg.port}/ws"
        self.http = f"http://127.0.0.1:{self.cfg.port}"
        self.data = self.cfg.data_dir
        self.mic: Mic | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.trigger = threading.Event()  # kısayol ya da "Hey Mira"
        self.in_session = False
        self.end_requested = threading.Event()
        self.live_blocked_until = 0.0
        self._wake_model: Any = None
        self._tr_model: Any = None

    # -------- kısayol
    def on_hotkey(self) -> None:
        if self.in_session:
            self.end_requested.set()
        else:
            self.trigger.set()

    # -------- uyandırma döngüsü (ayrı iş parçacığı)
    def wake_loop(self) -> None:
        from vosk import Model, SetLogLevel

        SetLogLevel(-1)  # Vosk'un ayrıntılı günlüğü kapalı
        if self._wake_model is None:
            path = ensure_model(self.data / "vosk-wake", *WAKE_MODEL, copy_from=ANDROID_WAKE_MODEL)
            self._wake_model = Model(str(path))
        rec = WakeDetector(self._wake_model)
        gate = NoiseGate()
        pre: deque[bytes] = deque(maxlen=PRE_ROLL_FRAMES)
        while True:
            if self.in_session:
                time.sleep(0.1)
                pre.clear()
                gate.is_open = False
                rec.reset()
                continue
            pcm = self.mic.read() if self.mic else None
            if pcm is None:
                continue
            now = time.monotonic()
            if gate.update(pcm_level(pcm), now):
                if not gate.is_open:
                    gate.is_open = True
                    for old in pre:
                        if self._feed(rec, old):
                            break
                    pre.clear()
                if self._feed(rec, pcm):
                    rec.reset()
            else:
                if gate.is_open:
                    gate.is_open = False
                    rec.reset()
                pre.append(pcm)

    def _feed(self, rec: WakeDetector, pcm: bytes) -> bool:
        if rec.feed(pcm):
            if self._browser_listening():
                log.info("Hey Mira duyuldu ama tarayıcıdaki Mira dinliyor; ona bırakıldı")
                return True
            log.info("Hey Mira duyuldu")
            self.trigger.set()
            return True
        return False

    def _browser_listening(self) -> bool:
        """Tarayıcı sekmesinde "Hey Mira" açıksa iki Mira birden cevap vermesin (kısayol yine çalışır)."""
        try:
            with urllib.request.urlopen(self.http + "/api/hud", timeout=1) as r:
                hud = json.loads(r.read().decode("utf-8"))
            return bool(hud.get("wake")) and (hud.get("age") or 99) < 15
        except Exception:
            return False

    # -------- sunucu bilgisi
    def _config(self) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(self.http + "/api/config", timeout=3) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            return {}

    async def _hud(self, ws: Any, phase: str, level: float = 0.0, text: str = "") -> None:
        try:
            await ws.send(json.dumps({"type": "hud", "phase": phase, "level": round(level, 3), "text": text, "wake": False}))
        except Exception:
            pass

    async def _approve(self, ws: Any, msg: dict[str, Any]) -> None:
        ok = await asyncio.to_thread(ask_approval_dialog, str(msg.get("name", "")), str(msg.get("arguments", "")))
        await ws.send(json.dumps({"type": "approval_response", "id": msg.get("id"), "approved": ok}))

    # -------- bir sohbet
    async def session(self) -> None:
        import websockets

        cfg = self._config()
        voice = str(cfg.get("tts_voice") or self.cfg.tts_voice)
        name = str(cfg.get("assistant_name") or "Mira")
        self.in_session = True
        self.end_requested.clear()
        ducker = Ducker()
        ducked = await asyncio.to_thread(ducker.duck)  # müzik açıkken Mira seni duyabilsin
        if ducked:
            log.info("Sohbet boyunca sesi kısıldı: %s", ", ".join(ducked))
        await asyncio.to_thread(chime, True)
        try:
            async with websockets.connect(self.ws_url, max_size=8 * 1024 * 1024, open_timeout=5) as ws:
                use_live = bool(self.cfg.gemini_api_key) and time.time() > self.live_blocked_until
                fell_back = await self._live(ws, voice, name) if use_live else True
                if fell_back and not self.end_requested.is_set():
                    await self._fallback(ws, voice, name)
                await self._hud(ws, "idle")
        except Exception as e:
            log.warning("Sohbet kurulamadı: %s", e)
        finally:
            self.in_session = False
            if self.mic:
                self.mic.drain()
            await asyncio.to_thread(chime, False)
            await asyncio.to_thread(ducker.restore)

    async def _live(self, ws: Any, voice: str, name: str) -> bool:
        """Gemini Live sohbeti. True dönerse yedek moda geçilmeli."""
        player = Player()
        ready = asyncio.Event()
        ended: dict[str, Any] = {}
        heard = {"text": ""}
        state = {"end_after_reply": False, "last_activity": time.monotonic(), "level": 0.0}
        pending: list[str] = []

        async def receiver() -> None:
            async for raw in ws:
                msg = json.loads(raw)
                t = msg.get("type")
                if t == "live_ready":
                    ready.set()
                    for b64 in pending:
                        await ws.send(json.dumps({"type": "live_audio", "data": b64}))
                    pending.clear()
                elif t == "live_audio":
                    player.enqueue(base64.b64decode(msg.get("data", "")))
                    state["last_activity"] = time.monotonic()
                elif t == "live_heard":
                    # Duyulan söz süreyi uzatmaz: kalabalıkta hep biri konuşur, sohbet hiç kapanmıyordu
                    heard["text"] += msg.get("text", "")
                elif t == "live_interrupted":
                    player.stop()
                elif t == "live_turn_done":
                    if is_end_phrase(heard["text"], name):
                        state["end_after_reply"] = True
                    heard["text"] = ""
                elif t == "live_end_requested":
                    state["end_after_reply"] = True
                elif t == "approval_request":
                    asyncio.create_task(self._approve(ws, msg))
                elif t == "live_ended":
                    ended.update(msg)
                    return

        async def sender() -> None:
            was_playing = False
            while not ended and not self.end_requested.is_set():
                pcm = await asyncio.to_thread(self.mic.read, 0.2)
                if pcm is None:
                    continue
                playing = player.playing
                level = pcm_level(pcm)
                state["level"] = level
                if playing:
                    was_playing = True
                    continue  # yarı çift yönlü: Mira'nın kendi sesi geri gitmesin
                if was_playing:
                    was_playing = False
                    state["last_activity"] = time.monotonic()
                    if state["end_after_reply"]:
                        return
                b64 = base64.b64encode(pcm).decode("ascii")
                if ready.is_set():
                    await ws.send(json.dumps({"type": "live_audio", "data": b64}))
                elif len(pending) < 80:
                    pending.append(b64)
                # Süre yalnızca Mira konuşunca yenilenir; mikrofondaki ses (başkalarının konuşması) yenilemez
                if time.monotonic() - state["last_activity"] > IDLE_END_SECONDS:
                    return

        async def hud() -> None:
            while not ended:
                phase = "speaking" if player.playing else ("listening" if ready.is_set() else "thinking")
                await self._hud(ws, phase, min(1.0, state["level"] / 3000), heard["text"][-120:])
                await asyncio.sleep(0.12)

        await ws.send(json.dumps({"type": "live_start", "voice": voice, "client": "desktop"}))
        recv_task = asyncio.create_task(receiver())
        hud_task = asyncio.create_task(hud())
        try:
            send_task = asyncio.create_task(sender())
            done, _ = await asyncio.wait({recv_task, send_task}, return_when=asyncio.FIRST_COMPLETED)
            if recv_task in done and ended.get("fallback"):
                self.live_blocked_until = time.time() + 600
                log.info("Gemini Live kullanılamıyor; yedek sese geçiliyor")
                return True
            # Veda cümlesi çalınıp bitsin
            while player.playing and not self.end_requested.is_set():
                await asyncio.sleep(0.1)
            if not ended:
                await ws.send(json.dumps({"type": "live_stop"}))
            return False
        finally:
            for task in (recv_task, hud_task):
                task.cancel()
            # İptaller bitsin: yoksa son "dinliyor" durumu "boşta"dan sonra gidip HUD'da takılı kalır
            await asyncio.gather(recv_task, hud_task, return_exceptions=True)
            player.close()

    async def _fallback(self, ws: Any, voice: str, name: str) -> None:
        """Gemini Live yokken: bilgisayarda Türkçe tanıma + Mira'nın normal sesi."""
        from vosk import KaldiRecognizer, Model

        if self._tr_model is None:
            await self._hud(ws, "thinking", 0, "Türkçe ses modeli hazırlanıyor…")
            path = await asyncio.to_thread(ensure_model, self.data / "vosk-tr", *TR_MODEL)
            self._tr_model = await asyncio.to_thread(Model, str(path))
        speak_voice = voice if not voice.startswith("gemini:") else "tr-TR-EmelNeural"
        last = time.monotonic()
        while not self.end_requested.is_set() and time.monotonic() - last < IDLE_END_SECONDS:
            await self._hud(ws, "listening")
            det = UtteranceDetector()
            utter = None
            while utter is None and not self.end_requested.is_set() and time.monotonic() - last < IDLE_END_SECONDS:
                pcm = await asyncio.to_thread(self.mic.read, 0.2)
                if pcm is not None:
                    utter = det.push(pcm, pcm_level(pcm))
            if utter is None:
                return
            rec = KaldiRecognizer(self._tr_model, RATE_IN)
            rec.AcceptWaveform(utter)
            text = json.loads(rec.FinalResult()).get("text", "").strip()
            if not text:
                continue
            last = time.monotonic()
            await self._hud(ws, "thinking", 0, text)
            await ws.send(json.dumps({"type": "chat", "text": text, "speak": True, "voice": speak_voice, "client": "desktop"}))
            while True:
                msg = json.loads(await ws.recv())
                t = msg.get("type")
                if t == "audio_chunk":
                    await self._hud(ws, "speaking")
                    data = base64.b64decode(msg.get("audio_b64", ""))
                    await asyncio.to_thread(play_file_blocking, data, str(msg.get("audio_mime", "")))
                elif t == "approval_request":
                    await self._approve(ws, msg)
                elif t in {"done", "cancelled", "error"}:
                    break
            self.mic.drain()  # kendi sesi tanınmasın
            last = time.monotonic()
            if is_end_phrase(text, name):
                return

    # -------- ana döngü
    def run(self) -> None:
        if single_instance() is None:
            log.info("Masaüstü sesi zaten çalışıyor")
            return
        self.mic = Mic()
        threading.Thread(target=self.wake_loop, name="mira-wake", daemon=True).start()
        hotkey_thread(self.on_hotkey)
        log.info("Hazır: 'Hey Mira' ya da %s", HOTKEY_LABEL)
        while True:
            self.trigger.wait()
            self.trigger.clear()
            asyncio.run(self.session())


def main() -> None:
    cfg = load_settings()
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(cfg.data_dir / "desktop_voice.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )
    try:
        DesktopVoice().run()
    except Exception:
        log.exception("Masaüstü sesi durdu")
        raise


if __name__ == "__main__":
    main()
