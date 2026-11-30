"""Telefonu sunucudan kontrol etme: Google Asistan'ın telefonda yaptığı işlerin çoğu.

Telefondaki uygulama bazı komutları kendisi yakalar ("telefonun sesini kıs"), ama canlı sohbette
(Gemini Live), bilgisayardan söylenince ya da cümle kalıba uymayınca istek modele gider. Model bu
durumda `phone_control` aracını çağırır; sunucu bağlı telefona `phone_control` olayı gönderir,
telefon işi yapıp `phone_control_result` ile sonucu bildirir.

Android'in izin vermediği şeyler (Wi-Fi/Bluetooth/mobil veriyi uygulamanın kendisinin açıp
kapatması) için ilgili ayar paneli açılır; kullanıcı tek dokunuşla değiştirir.
SMS ve WhatsApp mesajı hazırlanıp açılır, GÖNDER'e kullanıcı basar. Telefonla arama onay ister.

Telefon uygulaması kapalıysa (ekran kapanınca 30 sn sonra bağlantı kapanır) komut ulaşmaz ve araç
bunu açıkça söyler; "yaptım" denmez.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

SendTo = Callable[[str, dict[str, Any]], Awaitable[int]]

RESULT_TIMEOUT_SECONDS = 10.0

SETTINGS_PAGES = (
    "wifi", "bluetooth", "internet", "mobile_data", "hotspot", "airplane", "location", "nfc",
    "display", "sound", "battery", "notifications", "apps", "storage", "main",
)

# action -> değer türü: None (değer yok), "percent", "seconds", "time", "text", "message", "settings"
ACTIONS: dict[str, str | None] = {
    # Ses
    "volume_get": None,
    "volume_up": None,
    "volume_down": None,
    "volume_set": "percent",
    "mute": None,
    "ringer_silent": None,
    "ringer_vibrate": None,
    "ringer_normal": None,
    "dnd_on": None,
    "dnd_off": None,
    # Medya (telefonda çalan herhangi bir uygulama: Spotify, YouTube Music, podcast...)
    "media_play_pause": None,
    "media_next": None,
    "media_previous": None,
    "media_stop": None,
    # Ekran ve donanım
    "brightness_set": "percent",
    "brightness_auto": None,
    "screen_timeout": "seconds",  # ekranın kapanma süresi
    "torch_on": None,
    "torch_off": None,
    "battery": None,
    "status": None,
    "find_phone": None,
    "open_settings": "settings",
    # Kamera
    "camera_photo": None,
    "camera_selfie": None,
    "camera_video": None,
    # Saat
    "timer": "seconds",
    "alarm": "time",
    "show_alarms": None,
    "show_timers": None,
    "dismiss_alarm": None,
    "snooze_alarm": None,
    # İletişim ve uygulamalar
    "call": "text",  # kişi adı ya da numara
    "call_back": None,
    "sms": "message",  # "kişi|mesaj"
    "whatsapp": "message",  # "kişi|mesaj"
    "navigate": "text",
    "open_app": "text",
}

# Gerçek bir arama başlatır: dengeli modda onay ister
CONFIRM_ACTIONS = frozenset({"call", "call_back"})

_ALARM_RE = re.compile(r"^([01]?\d|2[0-3])[:.]([0-5]\d)$")


def is_risky(args: dict[str, Any] | None) -> bool:
    return str((args or {}).get("action") or "") in CONFIRM_ACTIONS


def validate(args: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """Modelin argümanlarını telefona gidecek komuta çevirir: (komut, hata)."""
    action = str(args.get("action") or "").strip()
    if action not in ACTIONS:
        return None, f"Bilinmeyen telefon komutu: '{action}'."
    kind = ACTIONS[action]
    cmd: dict[str, Any] = {"action": action}
    if kind is None:
        return cmd, ""
    raw = args.get("value")
    text = " ".join(str(raw if raw is not None else "").split())
    if kind == "percent":
        try:
            cmd["value"] = max(0, min(100, int(float(text.rstrip("%")))))
        except ValueError:
            return None, f"{action} için 0-100 arası bir değer gerekli."
    elif kind == "seconds":
        try:
            value = int(float(text))
        except ValueError:
            return None, f"{action} için saniye cinsinden süre gerekli."
        if action == "screen_timeout":
            if not 15 <= value <= 1800:
                return None, "Ekran kapanma süresi 15 saniye ile 30 dakika arasında olmalı."
        elif not 1 <= value <= 86_400:
            return None, "Zamanlayıcı 1 saniye ile 24 saat arasında olmalı."
        cmd["value"] = value
    elif kind == "time":
        m = _ALARM_RE.match(text)
        if not m:
            return None, "alarm için SS:DD biçiminde saat gerekli (ör. 07:30)."
        cmd["value"] = f"{int(m.group(1)):02d}:{m.group(2)}"
    elif kind == "settings":
        if text not in SETTINGS_PAGES:
            return None, f"open_settings için şunlardan biri gerekli: {', '.join(SETTINGS_PAGES)}."
        cmd["value"] = text
    elif kind == "message":
        who, sep, body = text.partition("|")
        if not sep or not who.strip():
            return None, f"{action} için 'kişi|mesaj' biçiminde değer gerekli (ör. 'Annem|Geliyorum')."
        cmd["value"] = f"{who.strip()[:80]}|{body.strip()[:1000]}"
    else:  # text
        if not text:
            return None, f"{action} için bir değer gerekli."
        cmd["value"] = text[:200]
    return cmd, ""


class PhoneControl:
    def __init__(self, send_to: SendTo, timeout: float = RESULT_TIMEOUT_SECONDS) -> None:
        self._send_to = send_to
        self._timeout = timeout
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}

    async def run(self, args: dict[str, Any]) -> dict[str, Any]:
        cmd, error = validate(args)
        if cmd is None:
            return {"ok": False, "error": error}
        cid = uuid.uuid4().hex[:12]
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[cid] = fut
        try:
            delivered = await self._send_to("phone", {"type": "phone_control", "id": cid, **cmd})
            if not delivered:
                return {
                    "ok": False,
                    "error": "Telefon şu an Mira'ya bağlı değil. Telefonda Mira uygulamasını aç, sonra tekrar dene.",
                }
            try:
                reply = await asyncio.wait_for(fut, timeout=self._timeout)
            except TimeoutError:
                return {"ok": False, "error": "Telefon komuta cevap vermedi (uygulama eski sürüm olabilir)."}
        finally:
            self._pending.pop(cid, None)
        return {"ok": bool(reply.get("ok")), "action": cmd["action"], "phone_said": str(reply.get("text") or "")[:300]}

    def resolve(self, data: dict[str, Any]) -> bool:
        """Telefondan gelen `phone_control_result`. Bekleyen komut yoksa yok sayılır."""
        fut = self._pending.get(str(data.get("id") or ""))
        if fut is None or fut.done():
            return False
        fut.set_result({"ok": bool(data.get("ok")), "text": data.get("text")})
        return True
