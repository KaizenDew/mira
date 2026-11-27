"""Masaüstü mini HUD — Mira dinlerken / konuşurken ekranın üstünde beliren kapsül.

Gerçek saydamlıklı (per-pixel alpha) bir Win32 katmanlı penceresidir: yumuşak gölge,
cam gövde, yaşayan bir küre ve renkli ışıma Pillow ile kenar yumuşatmalı çizilir.
Her zaman en üstte durur, odağı çalmaz, görev çubuğunda görünmez, sürüklenebilir.

Durumu sunucudaki /api/hud uç noktasından okur (tarayıcıdaki Mira arayüzü bildirir);
düğmeler /api/hud/command üzerinden arayüze geri iletilir.

Çalıştırma:  .venv\\Scripts\\pythonw.exe -m mira.desktop_hud
"""

from __future__ import annotations

import ctypes
import json
import math
import sys
import threading
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from mira.config import PROJECT_ROOT, load_settings

POLL_SECONDS = 0.07  # Mira dinlerken/konuşurken
IDLE_POLL_SECONDS = 0.4  # boştayken: saniyede 14 istek işlemciyi boşuna yoruyordu
FRAME_MS = 30
LINGER_SECONDS = 1.4
POS_FILE = PROJECT_ROOT / "data" / "hud_position.json"
FONTS = Path(r"C:\Windows\Fonts")

# ---------------------------------------------------------------- renkler
INK = (241, 232, 220)
INK_2 = (201, 189, 174)
MUTED = (141, 130, 116)
CORE = (255, 246, 232)
PHASE_COLOR = {
    "idle": (201, 141, 92),
    "listening": (242, 182, 90),
    "thinking": (165, 148, 255),
    "writing": (227, 160, 207),
    "working": (111, 195, 214),
    "speaking": (255, 138, 101),
}
PHASE_LABEL = {
    "idle": "HAZIR",
    "listening": "DİNLİYOR",
    "thinking": "DÜŞÜNÜYOR",
    "writing": "YAZIYOR",
    "working": "ÇALIŞIYOR",
    "speaking": "KONUŞUYOR",
}
PHASE_ENERGY = {"idle": 0.1, "listening": 0.45, "thinking": 0.35, "writing": 0.3, "working": 0.4, "speaking": 0.55}
ACTIVE = {"thinking", "writing", "working", "speaking"}

# ---------------------------------------------------------------- geometri (mantıksal px)
PAD = 34            # gölge payı
CAP_W, CAP_H = 468, 88
W, H = CAP_W + PAD * 2, CAP_H + PAD * 2 + 8
ORB_BOX = 112       # kürenin çizildiği kare
TEXT_X = 104        # kapsül içindeki metin başlangıcı
BTN_R = 15


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _mix(c1, c2, t):
    return tuple(int(_lerp(a, b, t)) for a, b in zip(c1, c2))


def _paint(size, color, draw_fn) -> Image.Image:
    """Bir maske çizip tek renge boyar: saydam zeminde koyu kenar (fringe) oluşmaz."""
    m = Image.new("L", size, 0)
    draw_fn(ImageDraw.Draw(m))
    layer = Image.new("RGBA", size, tuple(color[:3]) + (0,))
    layer.putalpha(m)
    return layer


def _soft(v: int) -> int:
    """Radyal degradeyi merkezde 255, kenarda 0 olacak şekilde yumuşak söndürür."""
    x = max(0.0, 1.0 - v / 179.0)  # radial_gradient kenarın ortasında ~179 verir
    return int(255 * x * x)


def _bmp_only(text: str) -> str:
    return "".join(ch for ch in text if ord(ch) < 0x10000 and not (0x2600 <= ord(ch) <= 0x27BF)).strip()


def _font(names: list[str], size: float) -> ImageFont.FreeTypeFont:
    for name in names:
        p = FONTS / name
        if p.exists():
            try:
                return ImageFont.truetype(str(p), max(1, int(round(size))))
            except OSError:
                continue
    return ImageFont.load_default(size)


def _var_font(size: float, weight: int) -> ImageFont.FreeTypeFont:
    """Segoe UI Variable'ı istenen kalınlıkta açar; yoksa klasik Segoe UI."""
    p = FONTS / "SegUIVar.ttf"
    if p.exists():
        try:
            f = ImageFont.truetype(str(p), max(1, int(round(size))))
            axes = f.get_variation_axes()
            vals = []
            for ax in axes:
                tag = ax.get("name", b"")
                tag = tag.decode() if isinstance(tag, bytes) else str(tag)
                if tag.lower().startswith("w"):
                    vals.append(weight)
                elif tag.lower().startswith("o"):  # optik boyut
                    vals.append(min(max(size * 0.75, ax["minimum"]), ax["maximum"]))
                else:
                    vals.append(ax.get("default", ax["minimum"]))
            f.set_variation_by_axes(vals)
            return f
        except Exception:
            pass
    return _font(["seguisb.ttf" if weight >= 550 else "segoeui.ttf"], size)


# ================================================================ Win32
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
user32.CreateWindowExW.restype = wintypes.HWND
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                       ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                       wintypes.COLORREF, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, wintypes.LPVOID]
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
user32.LoadCursorW.restype = wintypes.HANDLE
user32.SetCursor.argtypes = [wintypes.HANDLE]
user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wintypes.HWND, wintypes.LPVOID]
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wintypes.UINT]
for _fn in ("ShowWindow", "DestroyWindow", "SetForegroundWindow"):
    getattr(user32, _fn).argtypes = [wintypes.HWND] + ([ctypes.c_int] if _fn == "ShowWindow" else [])
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
try:
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
except AttributeError:  # çok eski Windows
    pass
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HANDLE
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x8, 0x80, 0x08000000
WS_EX_TRANSPARENT = 0x20  # fare tıklamaları alttaki pencereye geçer
WDA_EXCLUDEFROMCAPTURE = 0x11  # Windows 10 2004+: pencere ekran görüntülerinde görünmez
WM_DESTROY, WM_TIMER, WM_NCHITTEST, WM_LBUTTONUP, WM_MOUSEACTIVATE = 0x0002, 0x0113, 0x0084, 0x0202, 0x0021
WM_NCRBUTTONUP, WM_NCLBUTTONDBLCLK, WM_EXITSIZEMOVE, WM_SETCURSOR, WM_RBUTTONUP = 0x00A5, 0x00A3, 0x0232, 0x0020, 0x0205
HTCLIENT, HTCAPTION, HTTRANSPARENT = 1, 2, -1
MA_NOACTIVATE = 3
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
IDC_HAND, IDC_ARROW = 32649, 32512


def _signed16(v: int) -> int:
    return ctypes.c_short(v & 0xFFFF).value


# ================================================================ durum
class StatePoller(threading.Thread):
    def __init__(self, base_url: str) -> None:
        super().__init__(daemon=True)
        self.url = f"{base_url}/api/hud"
        self.state: dict = {}
        self.online = False

    def run(self) -> None:
        while True:
            try:
                with urllib.request.urlopen(self.url, timeout=1.5) as resp:
                    self.state = json.loads(resp.read().decode("utf-8"))
                    self.online = True
            except Exception:
                self.online = False
                time.sleep(1.0)
            busy = self.online and self.state.get("phase", "idle") != "idle"
            time.sleep(POLL_SECONDS if busy else IDLE_POLL_SECONDS)


# ================================================================ çizim
class Painter:
    """Sabit katmanları bir kez hazırlar, her karede yalnızca canlı kısımları çizer."""

    SS = 3  # küre için süper örnekleme

    def __init__(self, scale: float) -> None:
        self.s = s = scale
        self.w, self.h = int(W * s), int(H * s)
        self.cap = (int(PAD * s), int(PAD * s), int((PAD + CAP_W) * s), int((PAD + CAP_H) * s))
        x0, y0, x1, y1 = self.cap
        self.cap_h = y1 - y0
        self.radius = self.cap_h // 2
        self.orb_c = (x0 + self.radius, y0 + self.radius)
        self.text_x = x0 + int(TEXT_X * s)
        self.btns = {
            "close": (x1 - int(30 * s), self.orb_c[1]),
            "main": (x1 - int(66 * s), self.orb_c[1]),
        }
        self.text_right = self.btns["main"][0] - int(BTN_R * s) - int(16 * s)

        self.f_label = _var_font(10.5 * s, 650)
        self.f_text = _var_font(14.5 * s, 400)
        self.f_heard = _font(["seguisli.ttf", "segoeuii.ttf"], 14.5 * s)
        self.f_icon = _font(["SegoeIcons.ttf", "segmdl2.ttf"], 13 * s)

        self.base = self._build_base()
        self.cap_mask = self._capsule_mask()
        self.glow_mask = self._glow_mask()
        self.border_mask = self._border_mask()
        self.halo = self._halo()
        self._tint_cache: dict = {}
        self._text_cache: dict = {}
        self._btn_cache: dict = {}
        self._grad_cache: dict = {}

    # ---------- sabit katmanlar
    def _capsule_mask(self, inset: int = 0) -> Image.Image:
        m = Image.new("L", (self.w * 2, self.h * 2), 0)
        x0, y0, x1, y1 = (v * 2 for v in self.cap)
        ImageDraw.Draw(m).rounded_rectangle(
            (x0 + inset * 2, y0 + inset * 2, x1 - inset * 2, y1 - inset * 2), radius=self.radius * 2 - inset * 2, fill=255
        )
        return m.resize((self.w, self.h), Image.LANCZOS)

    def _build_base(self) -> Image.Image:
        s = self.s
        img = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        cap = self._capsule_mask()

        # İki katmanlı yumuşak gölge
        for off, blur, alpha in ((int(9 * s), 11 * s, 150), (int(2 * s), 3.5 * s, 100)):
            sh = Image.new("L", (self.w, self.h), 0)
            sh.paste(cap, (0, off))
            sh = sh.filter(ImageFilter.GaussianBlur(blur)).point(lambda v, a=alpha: 0 if v < 4 else v * a // 255)
            layer = Image.new("RGBA", (self.w, self.h), (6, 4, 2, 0))
            layer.putalpha(sh)
            img.alpha_composite(layer)

        # Cam gövde: dikey koyu degrade
        x0, y0, x1, y1 = self.cap
        body = Image.new("RGBA", (self.w, self.h))
        grad = Image.linear_gradient("L").resize((1, 256))
        top, bottom = (33, 28, 23), (17, 14, 11)
        col = Image.new("RGB", (1, 256))
        col.putdata([_mix(top, bottom, (i / 255) ** 1.2) for i in range(256)])
        col = col.resize((self.w, y1 - y0))
        body.paste(col, (0, y0))
        body.putalpha(cap.point(lambda v: v * 242 // 255))
        img.alpha_composite(body)
        del grad

        # Üst kenarda ince ışık çizgisi + nötr çerçeve
        rim = ImageChops.subtract(self._capsule_mask(0), self._capsule_mask(1))
        top_fade = Image.linear_gradient("L").rotate(180).resize((self.w, self.h))
        hi = ImageChops.multiply(rim, top_fade.point(lambda v: min(255, int(v * 1.6))))
        layer = Image.new("RGBA", (self.w, self.h), (255, 240, 220, 0))
        layer.putalpha(hi.point(lambda v: v * 60 // 255))
        img.alpha_composite(layer)
        layer = Image.new("RGBA", (self.w, self.h), (90, 78, 64, 0))
        layer.putalpha(rim.point(lambda v: v * 120 // 255))
        img.alpha_composite(layer)
        return img

    def _glow_mask(self) -> Image.Image:
        """Kürenin arkasından kapsülün içine yayılan renkli ışık (kapsülle kırpılmış)."""
        g = Image.radial_gradient("L").point(_soft)
        size = int(self.cap_h * 3.2)
        g = g.resize((size, size), Image.BICUBIC).filter(ImageFilter.GaussianBlur(size * 0.04))
        m = Image.new("L", (self.w, self.h), 0)
        m.paste(g, (self.orb_c[0] - size // 2, self.orb_c[1] - size // 2))
        return ImageChops.multiply(m, self._capsule_mask(1))

    def _border_mask(self) -> Image.Image:
        rim = ImageChops.subtract(self._capsule_mask(0), self._capsule_mask(1))
        # Çerçeve rengi küreye yakın tarafta güçlü, sağa doğru söner
        fade = Image.linear_gradient("L").rotate(-90).resize((self.w, self.h))
        return ImageChops.multiply(rim, fade.point(lambda v: min(255, int(v * 1.4))))

    def _halo(self) -> Image.Image:
        size = int(ORB_BOX * self.s)
        g = Image.radial_gradient("L").resize((size, size)).point(_soft)
        return g.filter(ImageFilter.GaussianBlur(size * 0.06))

    # ---------- renkli katmanlar
    def tint_layer(self, tint, energy: float) -> Image.Image:
        key = (tint, round(energy * 24))
        hit = self._tint_cache.get(key)
        if hit is None:
            e = key[1] / 24
            layer = Image.new("RGBA", (self.w, self.h), tint + (0,))
            a = ImageChops.add(
                self.glow_mask.point(lambda v: int(v * (0.10 + 0.32 * e))),
                self.border_mask.point(lambda v: int(v * (0.35 + 0.5 * e))),
            )
            layer.putalpha(a)
            if len(self._tint_cache) > 80:
                self._tint_cache.clear()
            self._tint_cache[key] = hit = layer
        return hit

    def _gradient(self, tint, size: int) -> Image.Image:
        """Küre gölgelemesi: sol üstte parlak çekirdek, ortada faz rengi, kenarda koyulaşan ton."""
        key = (tint, size)
        hit = self._grad_cache.get(key)
        if hit is None:
            r = Image.radial_gradient("L").resize((size * 2, size * 2))
            ox, oy = int(size * 0.64), int(size * 0.6)
            r = r.crop((ox, oy, ox + size, oy + size))
            core = _mix(CORE, tint, 0.12)
            mid = tint
            rim = _mix(tint, (24, 12, 6), 0.55)
            stops = []
            for v in range(256):
                d = v / 179.0 / 0.62  # 1.0 ≈ kürenin karşı kenarı
                if d < 0.18:
                    c = core
                elif d < 0.62:
                    c = _mix(core, mid, ((d - 0.18) / 0.44) ** 0.8)
                else:
                    c = _mix(mid, rim, min(1.0, (d - 0.62) / 0.6))
                stops.append(c)
            chans = [r.point([c[i] for c in stops]) for i in range(3)]
            hit = Image.merge("RGB", chans).convert("RGBA")
            if len(self._grad_cache) > 40:
                self._grad_cache.clear()
            self._grad_cache[key] = hit
        return hit

    def orb(self, tint, phase: str, level: float, t: float, pop: float) -> Image.Image:
        """Web arayüzündeki küreyle aynı ruhta: nefes alan, kenarı dalgalanan organik bir kütle."""
        s, SS = self.s, self.SS
        size = int(ORB_BOX * s)
        big = size * SS
        c = big / 2
        base = big * 0.215 * (0.86 + 0.14 * pop)
        thinking = phase in ("thinking", "working", "writing")

        out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        halo = Image.new("RGBA", (size, size), tint + (0,))
        halo.putalpha(self.halo.point(lambda v: int(v * (0.28 + 0.5 * level))))
        out.alpha_composite(halo)

        # Dinlerken dışa yayılan halkalar
        if phase == "listening":
            rings = Image.new("L", (big, big), 0)
            d = ImageDraw.Draw(rings)
            for k in range(2):
                p = ((t * 0.55) + k * 0.5) % 1.0
                rr = base * (1.12 + p * 0.95)
                a = int(150 * (1 - p) ** 1.6)
                d.ellipse((c - rr, c - rr, c + rr, c + rr), outline=a, width=int(2.2 * s * SS))
            ring = Image.new("RGBA", (size, size), tint + (0,))
            ring.putalpha(rings.reduce(SS))
            out.alpha_composite(ring)

        grad = self._gradient(tint, size)
        for layer in range(3):
            amp = base * (0.028 + level * 0.15) * (1 - layer * 0.3)
            r0 = base * (1 - layer * 0.15)
            pts = []
            for i in range(84):
                a = i / 84 * math.tau
                wob = (math.sin(a * 3 + t * (1.3 + layer * 0.4)) * 0.6
                       + math.sin(a * 5 - t * (0.9 + layer * 0.3)) * 0.4
                       + (math.sin(a * 8 + t * 4) * 0.28 if thinking else 0))
                r = r0 + wob * amp
                pts.append((c + math.cos(a) * r, c + math.sin(a) * r))
            m = Image.new("L", (big, big), 0)
            ImageDraw.Draw(m).polygon(pts, fill=255 if layer == 0 else 70)
            piece = grad.copy()
            piece.putalpha(m.reduce(SS))
            out.alpha_composite(piece)

        # Parlak çekirdek lekesi
        spec = Image.new("L", (big, big), 0)
        sx, sy, sr = c - base * 0.32, c - base * 0.36, base * 0.28
        ImageDraw.Draw(spec).ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=130)
        spec = spec.reduce(SS).filter(ImageFilter.GaussianBlur(3 * s))
        hl = Image.new("RGBA", (size, size), (255, 252, 245, 0))
        hl.putalpha(spec)
        out.alpha_composite(hl)
        return out

    # ---------- metin
    def _wrap(self, text: str, font, width: int, max_lines: int = 2) -> list[str]:
        words = text.split()
        lines: list[str] = []
        cur = ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if font.getlength(trial) <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) > max_lines:
            lines = lines[-max_lines:]
            if not lines[0].startswith("…"):
                lines[0] = "…" + lines[0]
        return lines

    def text_layer(self, text: str, italic: bool, color) -> Image.Image:
        key = (text, italic, color)
        hit = self._text_cache.get(key)
        if hit is not None:
            return hit
        s = self.s
        font = self.f_heard if italic else self.f_text
        width = self.text_right - self.text_x
        lines = self._wrap(text, font, width)
        lh = int(20 * s)

        def draw(d: ImageDraw.ImageDraw) -> None:
            y = 0 if len(lines) > 1 else int(lh * 0.45)
            for ln in lines:
                d.text((0, y), ln, font=font, fill=255)
                y += lh

        img = _paint((width + int(8 * s), int(48 * s)), color, draw)
        if len(self._text_cache) > 30:
            self._text_cache.clear()
        self._text_cache[key] = img
        return img

    def draw_label(self, frame: Image.Image, name: str, label: str, tint, t: float, level: float, phase: str) -> None:
        s = self.s
        track = 1.3 * s
        region = (int(300 * s), int(20 * s))
        ox, oy = self.text_x, self.cap[1] + int(15 * s)
        y = int(2 * s)
        cy = y + self.f_label.size * 0.62
        name_w = sum(self.f_label.getlength(ch) + track for ch in name.upper())
        label_w = sum(self.f_label.getlength(ch) + track for ch in label)

        def spaced(txt: str, x0: float):
            def draw(d: ImageDraw.ImageDraw) -> None:
                x = x0
                for ch in txt:
                    d.text((x, y), ch, font=self.f_label, fill=255)
                    x += self.f_label.getlength(ch) + track
            return draw

        def eq(d: ImageDraw.ImageDraw) -> None:
            x = name_w + 5 * s + label_w + 8 * s
            bw, gap = 2.4 * s, 2.2 * s
            for i in range(4):
                if phase == "speaking":
                    v = 0.25 + min(1.0, level * 1.6) * (0.55 + 0.45 * math.sin(t * 7 + i * 1.7))
                elif phase == "listening":
                    v = 0.35 + 0.3 * math.sin(t * 3 + i * 0.9)
                else:
                    v = 0.3 + 0.25 * max(0.0, math.sin(t * 4 - i * 0.8))
                hgt = max(2 * s, v * 10 * s)
                d.rounded_rectangle((x, cy - hgt / 2, x + bw, cy + hgt / 2), radius=bw / 2, fill=230)
                x += bw + gap

        layer = _paint(region, tint, spaced(name.upper(), 0))
        layer.alpha_composite(_paint(region, MUTED, spaced(label, name_w + 5 * s)))
        layer.alpha_composite(_paint(region, tint, eq))
        frame.alpha_composite(layer, (ox, oy))

    def button(self, kind: str, glyph: str, hover: bool) -> Image.Image:
        key = (kind, glyph, hover)
        hit = self._btn_cache.get(key)
        if hit is None:
            s, SS = self.s, 4
            size = int(BTN_R * 2 * s) + 2
            big = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
            ImageDraw.Draw(big).ellipse((0, 0, size * SS - 1, size * SS - 1),
                                        fill=(255, 240, 220, 34 if hover else 14))
            hit = big.resize((size, size), Image.LANCZOS)
            hit.alpha_composite(_paint((size, size), INK if hover else INK_2, lambda d: d.text(
                (size / 2, size / 2 + 0.5 * s), glyph, font=self.f_icon, anchor="mm", fill=255)))
            self._btn_cache[key] = hit
        return hit


# ================================================================ ekran ışıması
GLOW_PALETTE = (  # kenar boyunca akan renkler (Mira'nın sıcak tonları + soğuk vurgu)
    (96, 150, 255),
    (150, 110, 255),
    (225, 110, 220),
    (255, 140, 120),
    (255, 190, 110),
    (110, 205, 255),
)
GLOW_THICKNESS = 64  # mantıksal px: ışımanın kenardan içeri uzandığı en fazla mesafe
GLOW_FPS_MS = 100  # 10 kare/sn: yavaş akan renk için yeterli, işlemciyi yormaz
GLOW_FLOW_SECONDS = 14.0  # renklerin ekranı bir kez dolaşma süresi
GLOW_RECOLOR_SECONDS = 0.25  # renkler 4 kez/sn yeniden çizilir; arada yalnızca parlaklık değişir (neredeyse bedava)


def glow_mask(width: int, height: int, scale: float = 1.0) -> Image.Image:
    """Kenarlarda yumuşak, köşeleri yuvarlak ışıma; ortası tamamen saydam (bir kez çizilir)."""
    s = max(0.75, scale)
    radius = int(22 * s)
    halo = Image.new("L", (width, height), 0)
    ImageDraw.Draw(halo).rounded_rectangle((0, 0, width - 1, height - 1), radius=radius, outline=255, width=int(14 * s))
    halo = halo.filter(ImageFilter.GaussianBlur(14 * s))
    halo = halo.point(lambda v: min(255, int(v * 1.9)))
    core = Image.new("L", (width, height), 0)
    inset = int(2 * s)
    ImageDraw.Draw(core).rounded_rectangle(
        (inset, inset, width - 1 - inset, height - 1 - inset), radius=max(1, radius - inset), outline=230, width=max(2, int(2.5 * s))
    )
    core = core.filter(ImageFilter.GaussianBlur(1.2 * s))
    return ImageChops.lighter(halo, core)


def perimeter_strip(length: int) -> Image.Image:
    """Paletin yumuşak geçişli, kendini tekrarlayan 1 piksel yüksekliğinde şeridi (iki tur, kaydırmak için)."""
    n = len(GLOW_PALETTE)
    line = Image.new("RGB", (length * 2, 1))
    px = line.load()
    for x in range(length * 2):
        f = (x % length) / length * n
        i = int(f) % n
        t = f - int(f)
        t = t * t * (3 - 2 * t)  # yumuşak geçiş
        a, b = GLOW_PALETTE[i], GLOW_PALETTE[(i + 1) % n]
        r, g, bl = (int(a[k] + (b[k] - a[k]) * t) for k in range(3))
        px[x, 0] = (bl, g, r)  # Windows BGRA bekler: kanallar baştan ters saklanır, her karede çevrilmez
    return line


class _Strip:
    """Ekran kenarındaki tek bir ince, tıklanamayan, ekran görüntüsüne girmeyen katmanlı pencere."""

    def __init__(self, hinst, x: int, y: int, w: int, h: int, mask: Image.Image) -> None:
        self.x, self.y, self.w, self.h = x, y, w, h
        self.mask = mask
        self.hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT,
            "MiraScreenGlow", "Mira ekranı görüyor", WS_POPUP, x, y, w, h, None, None, hinst, None,
        )
        try:
            user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE)
        except Exception:
            pass
        self.screen_dc = user32.GetDC(None)
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth, bmi.biHeight = w, -h
        bmi.biPlanes, bmi.biBitCount = 1, 32
        self.bits = ctypes.c_void_p()
        self.dib = gdi32.CreateDIBSection(self.mem_dc, ctypes.byref(bmi), 0, ctypes.byref(self.bits), None, 0)
        gdi32.SelectObject(self.mem_dc, self.dib)

    def destroy(self) -> None:
        user32.DestroyWindow(self.hwnd)
        gdi32.DeleteDC(self.mem_dc)
        gdi32.DeleteObject(self.dib)
        user32.ReleaseDC(None, self.screen_dc)

    def paint(self, color: Image.Image, alpha: int) -> None:
        layer = color.convert("RGBA")  # renkler zaten BGR sırasında (bkz. perimeter_strip)
        layer.putalpha(self.mask)
        data = layer.convert("RGBa").tobytes()  # önceden çarpılmış alfa
        ctypes.memmove(self.bits, data, len(data))
        size = wintypes.SIZE(self.w, self.h)
        src = wintypes.POINT(0, 0)
        blend = BLENDFUNCTION(0, 0, max(0, min(255, alpha)), 1)
        user32.UpdateLayeredWindow(self.hwnd, self.screen_dc, None, ctypes.byref(size), self.mem_dc, ctypes.byref(src), 0, ctypes.byref(blend), 2)

    def set_alpha(self, alpha: int) -> None:
        """Görüntü aynı, yalnızca genel saydamlık: kaynak DC'siz çağrı neredeyse hiç iş yapmaz."""
        blend = BLENDFUNCTION(0, 0, max(0, min(255, alpha)), 1)
        user32.UpdateLayeredWindow(self.hwnd, None, None, None, None, None, 0, ctypes.byref(blend), 2)

    def show(self, on: bool) -> None:
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE if on else SW_HIDE)
        if on:
            user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


class ScreenGlow:
    """Mira ekranı canlı izlerken birincil ekranın kenarlarında akan, renkli, yumuşak ışıma.

    Dört ince kenar penceresinden oluşur (tam ekran pencereye göre çok daha az piksel güncellenir),
    tıklamaları geçirir ve ekran görüntülerine girmez (Gemini çerçeveyi görmez). Yalnızca izleme
    sırasında çalışır.
    """

    def __init__(self, scale: float, hinst) -> None:
        self.scale = scale
        self.hinst = hinst
        self.visible = False
        self.alpha = 0.0
        self.t = 0.0
        self.last = 0.0
        self.last_color = -1.0
        self.rect: tuple[int, int, int, int] | None = None
        self.strips: list[_Strip] = []
        self._wndproc = WNDPROC(lambda h, m, w, l: user32.DefWindowProcW(h, m, w, l))
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = "MiraScreenGlow"
        user32.RegisterClassExW(ctypes.byref(wc))

    @property
    def hwnd(self):
        return self.strips[0].hwnd if self.strips else None

    def _create(self, rect: tuple[int, int, int, int] | None) -> None:
        """Işımayı izlenen ekranın (rect) kenarlarına kurar; rect yoksa ana ekran."""
        for s in self.strips:
            s.destroy()
        if rect:
            X, Y, W, H = (int(v) for v in rect)
        else:
            X, Y, W, H = 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        self.rect = (X, Y, W, H) if rect else None
        T = max(24, int(GLOW_THICKNESS * self.scale))
        self.W, self.H, self.T = W, H, T
        mask = glow_mask(W, H, self.scale)
        boxes = {  # (x, y, w, h): üst ve alt tam genişlik, yanlar aradaki yükseklik
            "top": (0, 0, W, T),
            "bottom": (0, H - T, W, T),
            "left": (0, T, T, H - 2 * T),
            "right": (W - T, T, T, H - 2 * T),
        }
        self.strips = []
        for name, (x, y, w, h) in boxes.items():
            strip = _Strip(self.hinst, X + x, Y + y, w, h, mask.crop((x, y, x + w, y + h)))
            strip.name = name
            self.strips.append(strip)
        self.perimeter = 2 * W + 2 * H
        self.line = perimeter_strip(self.perimeter)

    def _colors(self, strip: "_Strip", offset: int) -> Image.Image:
        # Renk, kenar boyunca saat yönünde ilerleyen konuma göre seçilir: üst -> sağ -> alt -> sol
        W, H, T = self.W, self.H, self.T
        start = {"top": 0, "right": W + T, "bottom": W + H, "left": 2 * W + H + T}[strip.name]
        length = strip.w if strip.name in ("top", "bottom") else strip.h
        seg = self.line.crop((offset + start, 0, offset + start + length, 1))
        if strip.name in ("bottom", "left"):
            seg = seg.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if strip.name in ("left", "right"):
            seg = seg.transpose(Image.Transpose.ROTATE_270).resize((strip.w, strip.h), Image.Resampling.NEAREST)
        else:
            seg = seg.resize((strip.w, strip.h), Image.Resampling.NEAREST)
        return seg

    def update(self, on: bool, now: float, rect=None) -> None:
        if not on and not self.visible:
            return
        if now - self.last < GLOW_FPS_MS / 1000:
            return
        dt = min(0.3, now - self.last) if self.last else GLOW_FPS_MS / 1000
        self.last = now
        rect = tuple(int(v) for v in rect) if rect else None
        if on and (not self.strips or rect != self.rect):
            # İlk açılış ya da izlenen ekran değişti (çoklu ekran): ışıma o ekrana taşınır
            self._create(rect)
            self.visible = False
        self.t += dt
        target = 1.0 if on else 0.0
        self.alpha += (target - self.alpha) * (0.25 if on else 0.3)
        if not on and self.alpha < 0.03:
            self.alpha = 0.0
            self.visible = False
            for s in self.strips:
                s.show(False)
            return
        breathe = 0.8 + 0.2 * (0.5 + 0.5 * math.sin(self.t * 2.0))
        alpha = int(255 * self.alpha * breathe)
        if now - self.last_color >= GLOW_RECOLOR_SECONDS or not self.visible:
            self.last_color = now
            offset = int((self.t / GLOW_FLOW_SECONDS % 1.0) * self.perimeter)
            for s in self.strips:
                s.paint(self._colors(s, offset), alpha)
        else:
            for s in self.strips:
                s.set_alpha(alpha)
        if on and not self.visible:
            self.visible = True
            for s in self.strips:
                s.show(True)


# ================================================================ pencere
class DesktopHud:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self.poller = StatePoller(base_url)
        self.poller.start()

        dpi = 96
        try:
            dpi = user32.GetDpiForSystem()
        except Exception:
            pass
        self.p = Painter(dpi / 96.0)

        self.t = 0.0
        self.alpha = 0.0
        self.visible = False
        self.last_active = 0.0
        self.dismissed = False  # ✕ ile bu seferlik gizlendi; Mira boşa düşünce yeniden açılır
        self.phase = "idle"
        self.tint = PHASE_COLOR["idle"]
        self.energy = 0.1
        self.level = 0.0
        self.pop = 0.0
        self.text = ""
        self.prev_text_img = None
        self.text_img = None
        self.text_fade = 1.0
        self.hover = None
        self.state: dict = {}

        self._wndproc = WNDPROC(self._proc)
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = "MiraDesktopHud"
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        user32.RegisterClassExW(ctypes.byref(wc))

        x, y = self._load_position()
        self.hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            "MiraDesktopHud", "Mira HUD", WS_POPUP, x, y, self.p.w, self.p.h, None, None, hinst, None,
        )

        self.screen_dc = user32.GetDC(None)
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth, bmi.biHeight = self.p.w, -self.p.h
        bmi.biPlanes, bmi.biBitCount = 1, 32
        self.bits = ctypes.c_void_p()
        self.dib = gdi32.CreateDIBSection(self.mem_dc, ctypes.byref(bmi), 0, ctypes.byref(self.bits), None, 0)
        gdi32.SelectObject(self.mem_dc, self.dib)

        user32.SetTimer(self.hwnd, 1, FRAME_MS, None)
        self.glow = ScreenGlow(self.p.s, hinst)

    # ---------- konum
    def _screen(self) -> tuple[int, int]:
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)

    def _default_position(self) -> tuple[int, int]:
        sw, _ = self._screen()
        return (sw - self.p.w) // 2, int(2 * self.p.s)

    def _on_a_monitor(self, x: int, y: int) -> bool:
        """Kaydedilen konum bağlı ekranlardan birinde mi? (Çoklu ekran: sol/üst ekranlar eksi koordinatlıdır;
        o ekran çıkarıldıysa HUD görünmez bir yerde kalmasın.)"""
        try:
            pt = wintypes.POINT(x + self.p.w // 2, y + 10)
            return bool(user32.MonitorFromPoint(pt, 0))  # MONITOR_DEFAULTTONULL
        except Exception:
            sw, sh = self._screen()
            return -self.p.w // 2 < x < sw - 60 and -20 < y < sh - 60

    def _load_position(self) -> tuple[int, int]:
        try:
            data = json.loads(POS_FILE.read_text(encoding="utf-8"))
            x, y = int(data["x"]), int(data["y"])
            if self._on_a_monitor(x, y):
                return x, y
        except Exception:
            pass
        return self._default_position()

    def _save_position(self) -> None:
        r = wintypes.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        try:
            POS_FILE.parent.mkdir(parents=True, exist_ok=True)
            POS_FILE.write_text(json.dumps({"x": r.left, "y": r.top}), encoding="utf-8")
        except Exception:
            pass

    def _reset_position(self) -> None:
        x, y = self._default_position()
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, x, y, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)
        self._save_position()

    # ---------- isabet testi
    def _hit(self, cx: int, cy: int) -> str | None:
        r = BTN_R * self.p.s
        for name, (bx, by) in self.p.btns.items():
            if (cx - bx) ** 2 + (cy - by) ** 2 <= r * r:
                return name
        x0, y0, x1, y1 = self.p.cap
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            return "body"
        return None

    def _client_from_screen(self, sx: int, sy: int) -> tuple[int, int]:
        r = wintypes.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        return sx - r.left, sy - r.top

    # ---------- komutlar
    def _command(self, action: str) -> None:
        def go() -> None:
            try:
                req = urllib.request.Request(f"{self.base_url}/api/hud/command/{action}", data=b"", method="POST")
                urllib.request.urlopen(req, timeout=2).close()
            except Exception:
                pass

        threading.Thread(target=go, daemon=True).start()

    def _menu(self, sx: int, sy: int) -> None:
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, 0, 1, "Ortaya al")
        user32.AppendMenuW(menu, 0, 2, "HUD'u kapat")
        user32.SetForegroundWindow(self.hwnd)
        cmd = user32.TrackPopupMenu(menu, 0x0100 | 0x0080, sx, sy, 0, self.hwnd, None)  # RETURNCMD|NONOTIFY
        user32.DestroyMenu(menu)
        if cmd == 1:
            self._reset_position()
        elif cmd == 2:
            user32.DestroyWindow(self.hwnd)

    # ---------- pencere işlemcisi
    def _proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TIMER:
                self._tick()
                return 0
            if msg == WM_NCHITTEST:
                cx, cy = self._client_from_screen(_signed16(lparam), _signed16(lparam >> 16))
                hit = self._hit(cx, cy)
                if hit in ("main", "close"):
                    return HTCLIENT
                return HTCAPTION if hit == "body" else HTTRANSPARENT
            if msg == WM_SETCURSOR:
                user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(IDC_HAND if self.hover else IDC_ARROW)))
                return 1
            if msg == WM_MOUSEACTIVATE:
                return MA_NOACTIVATE
            if msg == WM_LBUTTONUP:
                hit = self._hit(_signed16(lparam), _signed16(lparam >> 16))
                if hit == "main":
                    self._command("hush" if self.phase == "speaking" else "mic")
                elif hit == "close":
                    # Süreci kapatma: yoksa HUD Mira yeniden başlatılana dek bir daha görünmez
                    self.dismissed = True
                    self.last_active = 0.0
                return 0
            if msg in (WM_NCRBUTTONUP, WM_RBUTTONUP):
                pt = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                self._menu(pt.x, pt.y)
                return 0
            if msg == WM_NCLBUTTONDBLCLK:
                return 0
            if msg == WM_EXITSIZEMOVE:
                self._save_position()
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            pass
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    # ---------- döngü
    def _should_show(self, st: dict) -> bool:
        if not self.poller.online or not st.get("clients"):
            return False
        if st.get("screen"):
            return True  # ekran izlenirken kapsül hep görünür: kullanıcı bilsin
        phase = st.get("phase", "idle")
        if phase in ACTIVE:
            return True
        if phase == "listening":
            return not st.get("wake") or bool(st.get("text"))
        return False

    def _tick(self) -> None:
        st = self.poller.state
        now = time.time()
        try:
            self.glow.update(bool(self.poller.online and st.get("screen")), now, st.get("screen_rect"))
        except Exception:
            pass  # ışıma çizilemese de kapsül çalışsın
        show = self._should_show(st)
        if self.dismissed and not show:
            self.dismissed = False  # gizlenen konuşma bitti: sonraki alkış / çağrıda yine görünsün
        if show and not self.dismissed:
            self.last_active = now
            self.state = st
        want = now - self.last_active < LINGER_SECONDS and not self.dismissed

        if want and not self.visible:
            self.visible = True
            self.pop = 0.0
            self._render()
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        target = 1.0 if want else 0.0
        self.alpha += (target - self.alpha) * (0.22 if want else 0.16)
        if abs(target - self.alpha) < 0.015:
            self.alpha = target
        if self.visible:
            self._render()
        if not want and self.visible and self.alpha == 0.0:
            self.visible = False
            user32.ShowWindow(self.hwnd, SW_HIDE)

    def _render(self) -> None:
        p, st = self.p, self.state
        self.t += 0.045
        phase = st.get("phase", "idle")
        if not self._should_show(st) and phase == "idle":
            phase = self.phase  # sönerken son görünüm kalsın
        self.phase = phase

        tint_target = PHASE_COLOR.get(phase, PHASE_COLOR["idle"])
        self.tint = _mix(self.tint, tint_target, 0.18)
        raw_level = float(st.get("level") or 0.0) if phase == "speaking" else 0.0
        self.level += (raw_level - self.level) * (0.45 if raw_level > self.level else 0.15)
        target_energy = max(PHASE_ENERGY.get(phase, 0.1), self.level * 1.2)
        self.energy += (target_energy - self.energy) * 0.12
        self.pop += (1.0 - self.pop) * 0.12

        # Metin (değişince yumuşak geçiş)
        name = st.get("assistant_name") or "Mira"
        heard = phase == "listening" and bool(st.get("text"))
        text = _bmp_only(st.get("text") or "")
        if phase == "listening" and not text:
            text = "Seni dinliyorum…"
        elif phase in ("thinking", "working") and not text:
            text = "Bir saniye, üzerinde çalışıyorum…" if phase == "working" else "Düşünüyorum…"
        color = INK if phase in ("speaking", "listening") and (heard or phase == "speaking") else INK_2
        if text != self.text or self.text_img is None:
            self.prev_text_img = self.text_img
            self.text_img = p.text_layer(text, heard, color)
            self.text = text
            self.text_fade = 0.0 if self.prev_text_img is not None else 1.0
        self.text_fade = min(1.0, self.text_fade + 0.2)

        # Fare üzerinde mi?
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        cx, cy = self._client_from_screen(pt.x, pt.y)
        hit = self._hit(cx, cy)
        self.hover = hit if hit in ("main", "close") else None

        frame = p.base.copy()
        frame.alpha_composite(p.tint_layer(self.tint, self.energy))
        orb = p.orb(self.tint, phase, min(1.0, self.energy), self.t, self.pop)
        frame.alpha_composite(orb, (p.orb_c[0] - orb.width // 2, p.orb_c[1] - orb.height // 2))

        label = PHASE_LABEL.get(phase, "") + (" · EKRAN" if st.get("screen") else "")
        p.draw_label(frame, name, label, self.tint, self.t, self.level, phase)
        ty = p.cap[1] + int(38 * p.s)
        if self.prev_text_img is not None and self.text_fade < 1.0:
            old = self.prev_text_img.copy()
            old.putalpha(old.getchannel("A").point(lambda v: int(v * (1 - self.text_fade))))
            frame.alpha_composite(old, (p.text_x, ty))
            new = self.text_img.copy()
            new.putalpha(new.getchannel("A").point(lambda v: int(v * self.text_fade)))
            frame.alpha_composite(new, (p.text_x, ty))
        else:
            frame.alpha_composite(self.text_img, (p.text_x, ty))

        glyph = "\ue74f" if phase == "speaking" else "\ue720"  # sustur / mikrofon
        for name_, g in (("main", glyph), ("close", "\ue711")):
            b = p.button(name_, g, self.hover == name_)
            bx, by = p.btns[name_]
            frame.alpha_composite(b, (int(bx - b.width / 2), int(by - b.height / 2)))

        self._push(frame)

    def _push(self, frame: Image.Image) -> None:
        r, g, b, a = frame.convert("RGBa").split()
        data = Image.merge("RGBA", (b, g, r, a)).tobytes()
        ctypes.memmove(self.bits, data, len(data))
        size = wintypes.SIZE(self.p.w, self.p.h)
        src = wintypes.POINT(0, 0)
        blend = BLENDFUNCTION(0, 0, int(255 * self.alpha), 1)
        user32.UpdateLayeredWindow(self.hwnd, self.screen_dc, None, ctypes.byref(size), self.mem_dc,
                                   ctypes.byref(src), 0, ctypes.byref(blend), 2)

    def run(self) -> None:
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


_MUTEX = None


def _single_instance() -> bool:
    global _MUTEX
    _MUTEX = kernel32.CreateMutexW(None, False, "Local\\MiraDesktopHUD")
    return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def main() -> None:
    if sys.platform != "win32":
        print("Masaüstü HUD yalnızca Windows'ta çalışır.")
        return
    if not _single_instance():
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    cfg = load_settings()
    host = "127.0.0.1" if cfg.host in {"0.0.0.0", "::"} else cfg.host
    DesktopHud(f"http://{host}:{cfg.port}").run()


if __name__ == "__main__":
    main()
