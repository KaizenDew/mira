"""Araç tanımları: Telefon ve cihazlar arası devir."""

from __future__ import annotations

from typing import Any

from mira.phone_control import ACTIONS as PHONE_ACTIONS
from mira.phone_control import SETTINGS_PAGES as PHONE_SETTINGS_PAGES

SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "phone_control",
            "description": (
                "KULLANICININ TELEFONUNU kontrol eder (telefondaki Mira uygulaması üzerinden), Google Asistan gibi: "
                "medya sesi (oku/aç/kıs/ayarla/kapat), zil (sessiz/titreşim/normal), Rahatsız Etmeyin, telefonda çalan müziği "
                "oynat/duraklat/sonraki/önceki, ekran parlaklığı (ya da otomatik parlaklık), ekranın kapanma süresi, fener, şarj, telefonun genel durumu (status), telefonu bul "
                "(yüksek sesle çalar), Wi-Fi/Bluetooth/mobil veri/konum/uçak modu gibi ayar ekranlarını aç (Android uygulamaların "
                "bunları kendisinin açıp kapatmasına izin vermez; panel açılır, kullanıcı dokunur), kamera (fotoğraf/selfie/video), "
                "alarm, zamanlayıcı, alarmları göster/kapat/ertele, birini ara, son arayanı geri ara, SMS ya da WhatsApp mesajı "
                "hazırla (mesaj yazılı açılır, GÖNDER'e kullanıcı basar), yol tarifi, telefonda uygulama aç. "
                "İstek telefondan geliyorsa ve cihaz söylenmediyse 'sesi kıs', 'feneri aç', 'müziği durdur' da telefon içindir. "
                "Sonuç `phone_said` alanındaki metindir; telefona ulaşılamazsa yapıldı deme."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": list(PHONE_ACTIONS),
                        "description": (
                            "volume_up/volume_down: birkaç kademe; mute: medya sesini kapat; status: şarj, ses, zil, ağ; "
                            "call_back: son arayanı ara; find_phone: telefon yüksek sesle çalar."
                        ),
                    },
                    "value": {
                        "type": "string",
                        "description": (
                            "volume_set/brightness_set: 0-100 (ör. '40'); timer: saniye; screen_timeout: saniye (15-1800, ör. 10 dakika = '600'); alarm: 'SS:DD' (24 saat, ör. '07:30'); "
                            f"open_settings: {'/'.join(PHONE_SETTINGS_PAGES)}; call: kişi adı ya da numara; "
                            "sms/whatsapp: 'kişi|mesaj' (ör. 'Annem|Yoldayım, 10 dakikaya oradayım'); navigate: yer; open_app: uygulama adı."
                        ),
                    },
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "handoff",
            "description": "Cihazlar arası devir: o anki işi diğer cihaza aktarır. 'Bunu telefona aktar', 'telefonda devam edeyim', 'bilgisayardan devam', 'müziği telefona geçir', 'bu sayfayı telefonda aç'. Hedef verilmezse isteğin geldiği cihazın tersi seçilir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "enum": [
                            "phone",
                            "pc"
                        ],
                        "description": "Aktarılacak cihaz"
                    },
                    "what": {
                        "type": "string",
                        "enum": [
                            "auto",
                            "page",
                            "music",
                            "conversation"
                        ],
                        "description": "Ne aktarılsın (varsayılan auto: çalan müzik + son açılan sayfa + sohbet)"
                    },
                    "url": {
                        "type": "string",
                        "description": "Belirli bir sayfa aktarılacaksa adresi"
                    }
                },
                "required": []
            }
        }
    },
]
