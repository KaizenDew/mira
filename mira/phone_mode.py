"""Telefondan gelen istekler: kullanıcı bilgisayarın başında olmayabilir.

Kural: kullanıcı açıkça bilgisayarı söylemedikçe ("bilgisayarda aç", "PC'de çal") bilgisayarda
hiçbir şey açılmaz, çalınmaz ya da gösterilmez.
- Şarkı, video ve linkler telefonda açılır (sunucu telefona `phone_open` olayı gönderir).
- Takvim sorusunda telefonun takvim uygulaması o tarihte açılır (`phone_open_calendar`); mail, görev,
  YouTube ve sağlık sorularında da ilgili uygulama telefonda açılır (`AUTO_OPEN`).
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


# Telefondan bilgi sorulunca ilgili uygulama telefonda da açılır (takvim ayrıca, tarihiyle açılır).
# "url": telefonda o adresi açan uygulama (YouTube, Gmail...) açılır; "apps": sırayla denenen uygulama adları.
AUTO_OPEN: dict[str, dict[str, Any]] = {
    # Gmail bağlantıyla açılınca bazı sürümlerde çöküyor (Mi 10'da görüldü): simgesine dokunur gibi aç
    "gmail_search": {"key": "gmail", "apps": ["Gmail"]},
    "gmail_read": {"key": "gmail", "apps": ["Gmail"]},
    "google_tasks_list": {"key": "tasks", "apps": ["Tasks", "Görevler", "Google Tasks"]},
    "youtube_new_videos": {"key": "youtube", "url": "https://www.youtube.com/feed/subscriptions"},
    "youtube_liked": {"key": "youtube", "url": "https://www.youtube.com/playlist?list=LL"},
    "youtube_my_playlists": {"key": "youtube", "url": "https://www.youtube.com/feed/playlists"},
    "health_activity": {"key": "health", "apps": ["Fit", "Google Fit", "Health Connect", "Mi Fitness", "Zepp Life"]},
    "health_heart": {"key": "health", "apps": ["Fit", "Google Fit", "Health Connect", "Mi Fitness", "Zepp Life"]},
    "health_sleep": {"key": "health", "apps": ["Fit", "Google Fit", "Health Connect", "Mi Fitness", "Zepp Life"]},
    "health_weight": {"key": "health", "apps": ["Fit", "Google Fit", "Health Connect", "Mi Fitness", "Zepp Life"]},
}


def auto_open_event(tool: str, result_str: str) -> dict[str, Any] | None:
    """Başarılı bilgi aracından sonra telefona gidecek açma olayı (yoksa None)."""
    spec = AUTO_OPEN.get(tool)
    if spec is None or '"ok": true' not in result_str[:60].lower():
        return None
    if "url" in spec:
        return {"type": "phone_open", "url": spec["url"], "quiet": True}
    return {"type": "phone_open_app", "names": spec["apps"], "quiet": True}


def _turkish_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def is_phone(client: str | None) -> bool:
    return (client or "").strip().lower() == CLIENT_PHONE


def wants_pc(user_text: str) -> bool:
    """Kullanıcı bu istekte bilgisayarı açıkça söyledi mi?"""
    return bool(_PC_RE.search(_turkish_lower(user_text or "")))


def stay_on_phone(client: str | None, user_text: str) -> bool:
    return is_phone(client) and not wants_pc(user_text)


def phone_equivalent(tool: str, args: dict[str, Any] | None) -> dict[str, Any] | None:
    """Telefondan cihaz söylenmeden istenen ses/parlaklık/medya: bilgisayar aracı yerine telefonun karşılığı.

    Model "sesi kıs" deyince bazen alışkanlıkla `set_volume` seçiyor; kullanıcı telefondan konuştuğuna
    göre kastettiği telefonun sesidir. phone_control argümanı döner (karşılığı yoksa None).
    """
    args = args or {}
    if tool == "set_volume":
        if args.get("mute") is True:
            return {"action": "mute"}
        if args.get("level") is not None:
            return {"action": "volume_set", "value": str(args["level"])}
        if args.get("change"):
            return {"action": "volume_up" if int(args["change"]) > 0 else "volume_down"}
        if args.get("mute") is False:
            return {"action": "volume_up"}
        return {"action": "volume_get"}
    if tool == "set_brightness" and args.get("level") is not None:
        return {"action": "brightness_set", "value": str(args["level"])}
    if tool == "media_control":
        action = {"play_pause": "media_play_pause", "next": "media_next", "previous": "media_previous", "stop": "media_stop"}
        if str(args.get("action")) in action:
            return {"action": action[str(args.get("action"))]}
    return None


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
    "- Takvim sorulunca `calendar_list_events` çağır: takvim TELEFONDA kendiliğinden açılır, sen yine gün gün anlat. "
    "Mail, görev, YouTube ve sağlık sorularında da ilgili uygulama telefonda kendiliğinden açılır; sen yine anlat. "
    "Drive'dan ya da bir listeden belirli bir şeyi göstermen gerekirse dönen url ile `open_url` çağır; o da telefonda açılır. "
    "Bilgisayarda sekme açma.\n"
    "- Cihaz söylenmeden istenen ses, zil (sessiz/titreşim), fener, şarj, alarm ve zamanlayıcı TELEFONUN içindir: "
    "`phone_control` çağır (set_volume değil). 'Sesi aç' -> phone_control volume_up, 'sesi kapat' -> mute.\n"
    "- Telefonda Google Asistan'ın yaptığı işler de `phone_control` ile yapılır: Rahatsız Etmeyin, parlaklık, Wi-Fi/Bluetooth/"
    "konum ayarı, kamera/selfie, alarmları göster/kapat/ertele, birini ara, SMS/WhatsApp mesajı hazırla, yol tarifi, "
    "'telefonum nerede' (find_phone), telefonun durumu. Spotify dışındaki bir uygulamada çalan müziği durdur/geç için "
    "phone_control media_*. Mesajlarda 'hazırladım, göndermek için dokun' de; 'gönderdim' deme.\n"
    "- Bir araç `reason: phone_request` dönerse o işi bilgisayarda yapmadın demektir: kullanıcıya bilgisayarda yapmamı ister misin diye sor.\n"
)
