"""Telefondan gelen istekler: kullanıcı bilgisayarın başında olmayabilir.

Kural: kullanıcı açıkça bilgisayarı söylemedikçe ("bilgisayarda aç", "PC'de çal") bilgisayarda
hiçbir şey açılmaz, çalınmaz ya da gösterilmez.
- Şarkı, video ve linkler telefonda açılır (sunucu telefona `phone_open` olayı gönderir).
- Uygulama açma isteği telefona gider (`phone_open_app`).
- Bilgisayarda fiziksel iş yapan araçlar (pencere, klavye, ses, güç...) çalıştırılmaz; model kullanıcıya sorar.
- Bilgi okuyan araçlar (takvim, mail, hava, sağlık, dosya arama...) normal çalışır; yalnızca anlatılır.
"""

from __future__ import annotations

import re
from typing import Any

CLIENT_PHONE = "phone"

# "bilgisayarda", "PC'de", "laptopta", "masaüstünde", "ekranımda", "evdeki bilgisayar"
_PC_RE = re.compile(
    r"(?<!\w)(?:bilgisayar|pc|laptop|dizüstü|masaüstü|ekranım|ekranı|ekrandaki|ekranda|ekrana|monitör)\w*",
    re.IGNORECASE,
)

# Telefondan istendiğinde bilgisayarda çalıştırılmayan araçlar (fiziksel olarak bilgisayarda bir şey yapar)
PC_PHYSICAL_TOOLS = frozenset(
    {
        "close_app",
        "set_volume",
        "set_app_volume",
        "set_brightness",
        "power_action",
        "run_powershell",
        "launch_profile",
        "focus_window",
        "manage_window",
        "close_window",
        "split_screen",
        "minimize_all_windows",
        "send_hotkey",
        "ghost_type_r",
        "media_control",
        "analyze_screen",
        "set_clipboard",
    }
)

# Telefona yönlendirilen araçlar
PHONE_OPEN_TOOLS = frozenset({"open_url", "open_app", "play_music"})
SPOTIFY_PLAY_TOOLS = frozenset(
    {"spotify_play", "spotify_play_my_playlist", "spotify_play_nth", "spotify_play_liked", "spotify_queue", "spotify_control"}
)


def _turkish_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def is_phone(client: str | None) -> bool:
    return (client or "").strip().lower() == CLIENT_PHONE


def wants_pc(user_text: str) -> bool:
    """Kullanıcı bu istekte bilgisayarı açıkça söyledi mi?"""
    return bool(_PC_RE.search(_turkish_lower(user_text or "")))


def stay_on_phone(client: str | None, user_text: str) -> bool:
    return is_phone(client) and not wants_pc(user_text)


def skipped_on_pc(tool: str) -> dict[str, Any]:
    return {
        "ok": False,
        "skipped": True,
        "reason": "phone_request",
        "note": (
            f"Kullanıcı telefondan konuşuyor ve bilgisayarın başında olmayabilir; `{tool}` bilgisayarda "
            "çalıştırılmadı. Bilgisayarda yapılmasını isteyip istemediğini kısaca sor ('Bilgisayarda mı yapayım?')."
        ),
    }


PROMPT = (
    "\nŞU ANKİ İSTEK TELEFONDAN GELİYOR (ÇOK ÖNEMLİ):\n"
    "- Kullanıcı bilgisayarın başında olmayabilir, dışarıda olabilir. Kullanıcı açıkça 'bilgisayarda', 'PC'de' "
    "demedikçe bilgisayarda hiçbir şey açma, çalma ya da gösterme.\n"
    "- Şarkı, video, link ve uygulama isteklerinde her zamanki araçları çağır (spotify_play, play_music, open_url, open_app); "
    "sistem bunları kendiliğinden TELEFONDA açar. Cevabında 'telefonunda açtım' de, 'bilgisayarda' deme.\n"
    "- Takvim, mail, görev, hava, sağlık ve benzeri bilgileri yalnızca sesli anlat; bilgisayarda sekme açma.\n"
    "- Bir araç `reason: phone_request` dönerse o işi bilgisayarda yapmadın demektir: kullanıcıya bilgisayarda yapmamı ister misin diye sor.\n"
)
