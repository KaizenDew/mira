"""Canlı ekran izleme: Gemini Live sohbeti sırasında bilgisayar ekranını Mira'ya gösterir.

Ekran yalnızca kullanıcı isteyince ("ekranıma bak") ya da HUD'daki düğmeyle açılır ve en fazla
MAX_SECONDS sürer. Görüntüler hiçbir yere kaydedilmez; yalnızca açık Live oturumuna gider.
Kota ve işlemci için: saniyede en fazla bir kare, ekran değişmediyse kare gönderilmez
(arada bir KEEPALIVE_SECONDS'de bir tazelenir).
"""

from __future__ import annotations

import asyncio
import io
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

log = logging.getLogger("mira.screen")

INTERVAL_SECONDS = 1.0
KEEPALIVE_SECONDS = 15.0
MAX_SECONDS = 5 * 60
MAX_WIDTH = 1280  # yazılar okunabilsin ama kare küçük kalsın
JPEG_QUALITY = 60
# Değişim imzası: ekranın 160x90 gri küçük kopyası. Ortalama fark yerine "belirgin değişen piksel
# sayısı" bakılır: bütün ekranın ortalaması, yeni açılan bir pencereyi bile "değişmedi" sayıyordu.
SIGNATURE_SIZE = (160, 90)
PIXEL_DELTA = 10  # bir imza pikselinin değişmiş sayılması için en az fark (0-255)
MIN_CHANGED_PIXELS = 3  # tek bir rakamın değişmesi bile ~4 piksel eder; ekran görüntüsünde fare imleci yoktur

Frame = tuple[bytes, bytes]  # (jpeg, değişim imzası)
Rect = tuple[int, int, int, int]  # (sol, üst, genişlik, yükseklik) fiziksel piksel, sanal masaüstünde

# Hangi ekran: "active" = kullanıcının çalıştığı pencerenin olduğu ekran (varsayılan),
# "all" = bütün ekranlar yan yana, 1/2/3... = o numaralı ekran (soldan sağa)
DEFAULT_MONITOR = "active"


def _active_point() -> tuple[int, int] | None:
    """Öndeki pencerenin ortası; yoksa fare imlecinin yeri (Windows dışında None)."""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        r = wintypes.RECT()
        if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(r)) and r.right > r.left:
            return (r.left + r.right) // 2, (r.top + r.bottom) // 2
        pt = wintypes.POINT()
        if user32.GetCursorPos(ctypes.byref(pt)):
            return pt.x, pt.y
    except Exception:
        pass
    return None


def ordered_monitors(monitors: list[dict]) -> list[dict]:
    """Tek tek ekranlar (mss'in 0. elemanı hepsinin birleşimidir), soldan sağa ve yukarıdan aşağı."""
    singles = monitors[1:] if len(monitors) > 1 else monitors
    return sorted(singles, key=lambda m: (m["left"], m["top"]))


def pick_monitor(monitors: list[dict], mode: Any = DEFAULT_MONITOR, point: tuple[int, int] | None = None) -> dict:
    """İzlenecek ekranı seçer. Eskiden hep mss'in 1. ekranı alınıyordu: iki ekranlı bilgisayarda bu,
    ana ekran değil soldaki ekran olabiliyordu (ışıma ise ana ekranda çıkıyordu)."""
    singles = ordered_monitors(monitors)
    if mode == "all" and len(monitors) > 1:
        return monitors[0]
    if isinstance(mode, int) or (isinstance(mode, str) and mode.isdigit()):
        index = int(mode) - 1
        if 0 <= index < len(singles):
            return singles[index]
    if point is not None:
        x, y = point
        for m in singles:
            if m["left"] <= x < m["left"] + m["width"] and m["top"] <= y < m["top"] + m["height"]:
                return m
    return next((m for m in singles if m.get("is_primary")), singles[0])


def capture(mode: Any = DEFAULT_MONITOR) -> tuple[Any, Rect, int]:
    """Seçilen ekranın görüntüsü (PIL), konumu ve toplam ekran sayısı."""
    import mss
    from PIL import Image

    factory = getattr(mss, "MSS", None) or mss.mss  # yeni sürümlerde mss.mss kullanımdan kalkıyor
    with factory() as sct:  # mss, süreci DPI'a duyarlı yapar: aşağıdaki koordinatlar fiziksel piksel
        monitor = pick_monitor(sct.monitors, mode, _active_point() if mode == DEFAULT_MONITOR else None)
        raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.rgb)
        count = len(ordered_monitors(sct.monitors))
    return img, (monitor["left"], monitor["top"], monitor["width"], monitor["height"]), count


def grab_frame(mode: Any = DEFAULT_MONITOR, max_width: int = MAX_WIDTH, quality: int = JPEG_QUALITY) -> tuple[bytes, bytes, Rect]:
    """Seçilen ekranın JPEG'i, değişim imzası ve ekranın konumu (ışıma o ekranda çıksın)."""
    img, rect, _ = capture(mode)
    # Bütün ekranlar yan yana tek karede: yazılar okunabilsin diye biraz daha geniş tutulur
    width = max_width * 2 if mode == "all" else max_width
    jpeg, sig = encode_frame(img, width, quality)
    return jpeg, sig, rect


def encode_frame(img: Any, max_width: int = MAX_WIDTH, quality: int = JPEG_QUALITY) -> Frame:
    from PIL import Image

    if img.width > max_width:
        img = img.resize((max_width, round(img.height * max_width / img.width)), Image.Resampling.BILINEAR)
    signature = img.convert("L").resize(SIGNATURE_SIZE, Image.Resampling.BILINEAR).tobytes()
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=False)
    return buf.getvalue(), signature


def changed(a: bytes | None, b: bytes, delta: int = PIXEL_DELTA, min_pixels: int = MIN_CHANGED_PIXELS) -> bool:
    if a is None or len(a) != len(b):
        return True
    count = 0
    for x, y in zip(a, b):
        if abs(x - y) > delta:
            count += 1
            if count >= min_pixels:
                return True
    return False


class ScreenWatcher:
    """Ekranı aralıklarla yakalayıp send_frame(jpeg) ile gönderir. grab ve clock testlerde değiştirilir."""

    def __init__(
        self,
        send_frame: Callable[[bytes], Awaitable[None]],
        on_stop: Callable[[str], Awaitable[None]] | None = None,
        grab: Callable[[], Any] | None = None,
        interval: float = INTERVAL_SECONDS,
        keepalive: float = KEEPALIVE_SECONDS,
        max_seconds: float = MAX_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.send_frame = send_frame
        self.on_stop = on_stop
        self.mode: Any = DEFAULT_MONITOR
        self.grab = grab or (lambda: grab_frame(self.mode))
        self.rect: Rect | None = None  # şu an izlenen ekranın konumu (ışıma burada çıkar)
        self.on_rect: Callable[[Rect], None] | None = None
        self.interval = interval
        self.keepalive = keepalive
        self.max_seconds = max_seconds
        self.clock = clock
        self._task: asyncio.Task[None] | None = None
        self._last_sig: bytes | None = None
        self._last_sent = 0.0
        self._started = 0.0
        self.frames_sent = 0
        self.last_jpeg: bytes | None = None

    @property
    def active(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        """İlk kareyi hemen gönderir (model cevap verirken ekranı görmüş olsun), sonra izlemeye başlar."""
        if self.active:
            return
        self.rect = None
        self._started = self.clock()
        self._last_sig = None
        await self._tick(force=True)
        self._task = asyncio.create_task(self._loop())

    async def refresh(self) -> None:
        """Değişmemiş görünse de şimdiki ekranı gönderir (kullanıcı konuşmaya başladı: cevap güncel kareye dayansın)."""
        if self.active:
            try:
                await self._tick(force=True)
            except Exception as exc:
                log.warning("Ekran tazelenemedi: %s", exc)

    async def stop(self, reason: str = "stopped") -> None:
        task, self._task = self._task, None
        if task is None:
            return
        if task is not asyncio.current_task():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        if self.on_stop:
            await self.on_stop(reason)

    async def _loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.interval)
                if self.clock() - self._started >= self.max_seconds:
                    asyncio.create_task(self.stop("timeout"))
                    return
                await self._tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # ekran yakalanamıyor (kilit ekranı, UAC): izleme durur
            log.warning("Ekran izleme durdu: %s", exc)
            asyncio.create_task(self.stop("error"))

    async def _tick(self, force: bool = False) -> None:
        frame = await asyncio.to_thread(self.grab)
        jpeg, sig = frame[0], frame[1]
        if len(frame) > 2 and frame[2] != self.rect:
            # Kullanıcı başka ekrandaki pencereye geçti: yeni ekran izlenir, ışıma da oraya taşınır
            self.rect = frame[2]
            force = True
            if self.on_rect:
                self.on_rect(self.rect)
        now = self.clock()
        if not force and not changed(self._last_sig, sig) and now - self._last_sent < self.keepalive:
            return
        self._last_sig = sig
        self._last_sent = now
        self.last_jpeg = jpeg
        await self.send_frame(jpeg)
        self.frames_sent += 1
