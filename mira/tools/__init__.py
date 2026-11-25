from __future__ import annotations

import asyncio
import json
from typing import Any

from mira.config import Settings
from mira.memory import MemoryStore
from mira.tools import automation, files, media, personal, spotify, system, vision, web, windows

# "safe": otomatik çalışır | "confirm": dengeli modda kullanıcı onayı ister
TOOL_RISK: dict[str, str] = {
    "get_system_status": "safe",
    "get_network_info": "safe",
    "open_app": "safe",
    "save_profile": "safe",
    "list_profiles": "safe",
    "launch_profile": "safe",
    "set_volume": "safe",
    "list_audio_apps": "safe",
    "set_app_volume": "safe",
    "set_brightness": "safe",
    "analyze_screen": "safe",
    "web_search": "safe",
    "fetch_webpage": "safe",
    "open_url": "safe",
    "add_note": "safe",
    "list_notes": "safe",
    "add_reminder": "safe",
    "list_reminders": "safe",
    "save_memory": "safe",
    "morning_briefing": "safe",
    "search_files": "safe",
    "inspect_file": "safe",
    "read_file_excerpt": "safe",
    "hash_file": "safe",
    "preview_downloads": "safe",
    "get_clipboard": "safe",
    "set_clipboard": "safe",
    "clipboard_helper": "safe",
    "save_routine": "safe",
    "list_routines": "safe",
    "play_music": "safe",
    "spotify_play": "safe",
    "spotify_now_playing": "safe",
    "spotify_control": "safe",
    "spotify_queue": "safe",
    "spotify_status": "safe",
    "media_control": "safe",
    "list_windows": "safe",
    "focus_window": "safe",
    "manage_window": "safe",
    "split_screen": "safe",
    "minimize_all_windows": "safe",
    "send_hotkey": "safe",
    "diagnose_system": "safe",
    # Riskli / onaylı araçlar
    "close_app": "confirm",
    "close_window": "confirm",
    "delete_profile": "confirm",
    "power_action": "confirm",
    "run_powershell": "confirm",
    "delete_note": "confirm",
    "write_file": "confirm",
    "copy_file": "confirm",
    "move_file": "confirm",
    "cleanup_downloads": "confirm",
    "create_local_backup": "confirm",
    "ghost_type_r": "confirm",
    "system_repair": "confirm",
}

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_system_status",
            "description": "Bilgisayarın anlık CPU, RAM, disk, pil, tarih, saat, çalışma süresi, ağ (IP/Wi-Fi) ve yoğun uygulamalarını döner.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_network_info",
            "description": "Bilgisayarın detaylı ağ bilgilerini (yerel IP, Wi-Fi SSID, ağ arayüzleri, gönderilen/alınan veri MB) döner.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Bilgisayarda bir uygulamayı adıyla açar (ör. chrome, spotify, vscode, hesap makinesi, not defteri, whatsapp, telegram, discord, Başlat Menüsü kısayolları).",
            "parameters": {
                "type": "object",
                "properties": {"app_name": {"type": "string", "description": "Açılacak uygulamanın adı"}},
                "required": ["app_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_profile",
            "description": "Sık kullanılan uygulamaları ve web sitelerini bir çalışma profilinde toplar (ör: 'Kodlama', 'Oyun', 'Toplantı').",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Profil adı"},
                    "apps": {"type": "array", "items": {"type": "string"}, "description": "Açılacak uygulama adları"},
                    "urls": {"type": "array", "items": {"type": "string"}, "description": "Opsiyonel açılacak web adresleri"},
                    "description": {"type": "string", "description": "Opsiyonel profil açıklaması"},
                },
                "required": ["name", "apps"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_profiles",
            "description": "Kayıtlı çalışma profillerini listeler.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "launch_profile",
            "description": "Kayıtlı bir çalışma profilini başlatarak içindeki tüm uygulamaları ve web sitelerini açar.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Başlatılacak profil adı"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_profile",
            "description": "Kayıtlı bir çalışma profilini siler. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_app",
            "description": "Çalışan bir uygulamayı kapatır. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {"app_name": {"type": "string", "description": "Kapatılacak uygulamanın adı"}},
                "required": ["app_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_volume",
            "description": "Bilgisayar ana ses seviyesini (0-100) veya sessize alma durumunu ayarlar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "level": {"type": "integer", "minimum": 0, "maximum": 100, "description": "Ses yüzdesi (0-100)"},
                    "mute": {"type": "boolean", "description": "Sessize almak için true, açmak için false"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_audio_apps",
            "description": "Şu an aktif ses oturumu bulunan uygulamaları ve ses düzeylerini listeler.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_app_volume",
            "description": "Belirli bir uygulamanın (ör. Chrome, Spotify, Discord) ses seviyesini veya sessiz durumunu ayarlar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "Uygulama adı (ör: chrome, spotify, discord)"},
                    "level": {"type": "integer", "minimum": 0, "maximum": 100},
                    "mute": {"type": "boolean"},
                },
                "required": ["app_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_brightness",
            "description": "Ekran parlaklığını 0-100 arasında ayarlar.",
            "parameters": {
                "type": "object",
                "properties": {"level": {"type": "integer", "minimum": 0, "maximum": 100}},
                "required": ["level"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "power_action",
            "description": "Bilgisayarı kilitle, uyut, kapat veya yeniden başlat. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["lock", "sleep", "shutdown", "restart"]},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_powershell",
            "description": "Windows PowerShell komutu çalıştırır. Dosya işlemleri veya ileri sistem sorguları için kullanılır. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string", "description": "Çalıştırılacak PowerShell komutu"}},
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_screen",
            "description": "Bilgisayarın anlık ekran görüntüsünü alıp görsel modelle analiz eder. Kullanıcı 'ekranıma bak', 'bu hata ne' dediğinde kullan.",
            "parameters": {
                "type": "object",
                "properties": {"question": {"type": "string", "description": "Ekranda neye odaklanılacağı"}},
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Arka planda internetten metin/bilgi çeker (tarayıcı açmaz!). Kullanıcının sorusunu yanıtlamak için bilgi toplarken kullan; tarayıcıda/Chrome'da arama açmak için bunu DEĞİL open_url kullan!",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer", "default": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_webpage",
            "description": "Verilen bir web sayfasının metin içeriğini okuyup özetlemek için çeker.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_url",
            "description": "Chrome tarayıcısında GERÇEK yeni sekme açar: web sitesi, Google araması ('Chrome'dan X arat', 'Google'da X ara ve aç') veya YouTube araması için MUTLAKA bunu kullan!",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "URL veya Google/YouTube'da aranacak metin"},
                    "platform": {"type": "string", "enum": ["browser", "youtube"], "default": "browser"},
                },
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_note",
            "description": "Kullanıcı için kalıcı hızlı not kaydeder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["title", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_notes",
            "description": "Kayıtlı notları listeler veya içinde arama yapar.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Opsiyonel arama kelimesi"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_note",
            "description": "Verilen ID'ye sahip notu siler. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {"note_id": {"type": "integer"}},
                "required": ["note_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_reminder",
            "description": "Belirli dakika sonra veya belirli tarih-saatte hatırlatıcı kurar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Hatırlatılacak konu"},
                    "in_minutes": {"type": "integer", "description": "Kaç dakika sonra hatırlatılsın"},
                    "remind_at": {"type": "string", "description": "ISO tarih-saat (ör: 2026-11-25T15:30:00)"},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_reminders",
            "description": "Bekleyen hatırlatıcıları listeler.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_memory",
            "description": "Kullanıcının adını, tercihlerini veya önemli bir bilgisini uzun süreli hafızaya kaydeder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "Kısa anahtar (ör: isim, sehir, favori_muzik)"},
                    "value": {"type": "string", "description": "Değer"},
                },
                "required": ["key", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "morning_briefing",
            "description": "Günaydın özeti: tarih/saat, hava durumu, bekleyen hatırlatmalar ve son notları getirir.",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string", "description": "Opsiyonel şehir adı"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Bilgisayarda dosya arar (masaüstü, belgeler, indirilenler veya belirli bir klasörde).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Dosya adında aranacak kelime veya uzantı (ör: fatura, .pdf)"},
                    "folder": {"type": "string", "description": "Opsiyonel: masaüstü, belgeler, indirilenler veya tam yol"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_file",
            "description": "Bir dosya veya klasörün boyut, değiştirilme tarihi, uzantı ve satır/öğe sayısı gibi ayrıntılarını inceler.",
            "parameters": {
                "type": "object",
                "properties": {"file_path": {"type": "string"}},
                "required": ["file_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file_excerpt",
            "description": "Metin, kod veya PDF dosyasının içeriğini okur ve özetlemek için döner.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Okunacak dosyanın yolu"},
                    "max_chars": {"type": "integer", "default": 6000},
                },
                "required": ["file_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Belirtilen yola metin/kod dosyası yazar. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["file_path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "copy_file",
            "description": "Bir dosya veya klasörü hedef konuma kopyalar. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "destination": {"type": "string"},
                },
                "required": ["source", "destination"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_file",
            "description": "Bir dosya veya klasörü taşır ya da yeniden adlandırır. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "destination": {"type": "string"},
                },
                "required": ["source", "destination"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "hash_file",
            "description": "Bir dosyanın SHA-256, MD5, SHA-1 veya SHA-512 hash değerini hesaplar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "algorithm": {"type": "string", "enum": ["sha256", "md5", "sha1", "sha512"], "default": "sha256"},
                },
                "required": ["file_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "preview_downloads",
            "description": "İndirilenler klasörünü analiz eder (dosya sayısı, toplam MB, kategoriler, eski/geçici dosyalar). Değişiklik yapmaz.",
            "parameters": {
                "type": "object",
                "properties": {"older_than_days": {"type": "integer", "default": 30}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cleanup_downloads",
            "description": "İndirilenler klasörünü türe göre düzenler ('organize') veya eski/geçici dosyaları arşivleyip temizler ('clean_old'). Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "enum": ["organize", "clean_old"]},
                    "older_than_days": {"type": "integer", "default": 30},
                },
                "required": ["mode"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_local_backup",
            "description": "Belirtilen dosya veya klasörün zaman damgalı yerel ZIP yedeğini oluşturur (varsayılan: Belgeler/Mira_Backups). Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source_path": {"type": "string", "description": "Yedeklenecek dosya veya klasör yolu"},
                    "backup_dir": {"type": "string", "description": "Opsiyonel yedek klasörü"},
                    "label": {"type": "string", "description": "Opsiyonel yedek etiketi"},
                },
                "required": ["source_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_clipboard",
            "description": "Windows panosundaki (Ctrl+C ile kopyalanmış) metni okur.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_clipboard",
            "description": "Verilen metni Windows panosuna kopyalar.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clipboard_helper",
            "description": "Gelişmiş pano yardımcısı: oku (get), yaz (set), mevcut panoya ekle (append), temizle (clear) veya pano geçmişini gör (history).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["get", "set", "append", "clear", "history"]},
                    "text": {"type": "string", "description": "set veya append için metin"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_routine",
            "description": "Tek tıkla veya sesle tetiklenebilen özel bir rutin/makro kaydeder (ör: 'Oyun Modu').",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Rutin adı"},
                    "prompt": {"type": "string", "description": "Rutin çalıştırıldığında yapılacak adımlar"},
                },
                "required": ["name", "prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_routines",
            "description": "Kayıtlı özel rutinleri listeler.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "play_music",
            "description": "Spotify veya YouTube'da şarkı/müzik açıp oynatır. YouTube için platform='youtube', Spotify için spotify_play veya platform='spotify'/'spotify_web' kullan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Şarkı, sanatçı veya müzik türü (boş bırakılırsa mevcut şarkıyı oynatır)"},
                    "platform": {"type": "string", "enum": ["spotify", "spotify_web", "youtube"], "default": "spotify"},
                    "browser": {"type": "string", "description": "Opsiyonel tarayıcı: chrome, edge"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_play",
            "description": "Spotify'da belirtilen şarkıyı, sanatçıyı, albümü veya çalma listesini kesin olarak bulup oynatır (API bağlıysa doğrudan API ile, değilse masaüstü/Chrome Spotify'da otomatik başlatır ve doğrular).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Şarkı adı, sanatçı, albüm, çalma listesi veya Spotify linki/URI'si"},
                    "item_type": {"type": "string", "enum": ["track", "artist", "album", "playlist"], "default": "track"},
                    "mode": {"type": "string", "enum": ["desktop", "web", "auto"], "default": "desktop", "description": "Varsayılan 'desktop' (Spotify masaüstü uygulaması — kapalıysa kendisi açar). Yalnızca kullanıcı Chrome/Web isterse 'web' kullan."},
                    "browser": {"type": "string", "description": "Yalnızca mode='web' için tarayıcı (ör: chrome, edge)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_now_playing",
            "description": "Spotify'da şu an hangi şarkının ve sanatçının çaldığını, oynatma durumunu ve süresini söyler.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_control",
            "description": "Spotify oynatmasını kontrol eder: pause (duraklat), resume (devam), next (sonraki), previous (önceki), shuffle, repeat, volume (Spotify ses düzeyi 0-100).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["pause", "resume", "next", "previous", "shuffle", "repeat", "volume"]},
                    "value": {"type": "string", "description": "volume için 0-100, shuffle için true/false, repeat için track/context/off"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_queue",
            "description": "Aranan şarkıyı Spotify çalma sırasına (queue) ekler.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Sıraya eklenecek şarkı ve sanatçı adı"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_status",
            "description": "Spotify bağlantısının (resmi API, masaüstü uygulaması, cihazlar, aktif şarkı) genel durumunu döner.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_control",
            "description": "Çalan müziği veya videoyu oynatır, duraklatır, sonraki veya önceki şarkıya geçer (Spotify, YouTube, VLC hepsinde çalışır).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["play_pause", "next", "previous", "stop"]},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_windows",
            "description": "Bilgisayarda şu an açık olan tüm masaüstü pencerelerini (başlık, uygulama ve durum) listeler.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "focus_window",
            "description": "Açık bir uygulama penceresini öne getirir (ör: 'Spotify', 'Chrome', 'Visual Studio Code').",
            "parameters": {
                "type": "object",
                "properties": {"title_query": {"type": "string"}},
                "required": ["title_query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_window",
            "description": "Bir pencereyi düzenler: odakla (focus), tam ekran büyüt (maximize), küçült (minimize), geri yükle (restore), sola/sağa/köşelere yasla (snap_left, snap_right, snap_top_left, snap_top_right, snap_bottom_left, snap_bottom_right) veya ortala (center).",
            "parameters": {
                "type": "object",
                "properties": {
                    "title_query": {"type": "string", "description": "Pencere başlığı veya uygulama adı"},
                    "action": {
                        "type": "string",
                        "enum": [
                            "focus",
                            "maximize",
                            "minimize",
                            "restore",
                            "snap_left",
                            "snap_right",
                            "snap_top_left",
                            "snap_top_right",
                            "snap_bottom_left",
                            "snap_bottom_right",
                            "center",
                        ],
                    },
                },
                "required": ["title_query", "action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_window",
            "description": "Belirtilen açık pencereyi düzgün şekilde kapatır (WM_CLOSE). Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {"title_query": {"type": "string"}},
                "required": ["title_query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "split_screen",
            "description": "İki açık pencereyi ekranı bölerek sol ve sağ yarıya yan yana yerleştirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "left_window": {"type": "string", "description": "Sol tarafa yerleşecek pencere adı"},
                    "right_window": {"type": "string", "description": "Sağ tarafa yerleşecek pencere adı"},
                },
                "required": ["left_window", "right_window"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "minimize_all_windows",
            "description": "Tüm açık pencereleri küçültüp masaüstünü gösterir.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_hotkey",
            "description": "Aktif pencereye klavye kısayolu gönderir (ör: 'space', 'alt+tab', 'win+d', 'f5', 'f', 'ctrl+t').",
            "parameters": {
                "type": "object",
                "properties": {"keys": {"type": "string"}},
                "required": ["keys"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ghost_type_r",
            "description": "Ghost Type R motoru ile odaktaki (veya belirtilen) pencereye Türkçe karakter destekli gerçek klavye vuruşlarıyla metin yazar. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Yazılacak metin"},
                    "speed": {"type": "string", "enum": ["human", "fast", "instant"], "default": "human"},
                    "press_enter": {"type": "boolean", "default": False},
                    "target_window": {"type": "string", "description": "Opsiyonel: yazmadan önce odaklanılacak pencere adı"},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "diagnose_system",
            "description": "CPU, RAM, disk boşluğu, geçici klasör boyutu ve ağ sağlığını hızlıca tarayıp olası sorunları ve onarım önerilerini raporlar.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "system_repair",
            "description": "Belirli sistem sorunları için onarım yardımcısı çalıştırır: flush_dns, clean_temp, restart_explorer, network_refresh, restart_audio, sfc_verify. Kullanıcı onayı gerektirir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "flush_dns",
                            "clean_temp",
                            "restart_explorer",
                            "network_refresh",
                            "restart_audio",
                            "sfc_verify",
                        ],
                    },
                },
                "required": ["action"],
            },
        },
    },
]


def needs_confirmation(tool_name: str, security_mode: str) -> tuple[bool, str]:
    """(onay_gerekli_mi, tamamen_engelli_mi_mesaji) döner."""
    risk = TOOL_RISK.get(tool_name, "confirm")
    if risk == "safe":
        return False, ""
    if security_mode == "safe_only":
        return False, "Güvenlik modu 'safe_only' olduğu için bu işlem engellendi."
    if security_mode == "autonomous":
        return False, ""
    return True, ""


async def execute_tool(name: str, raw_args: str | dict[str, Any], memory: MemoryStore, settings: Settings) -> str:
    if isinstance(raw_args, str):
        try:
            args = json.loads(raw_args) if raw_args.strip() else {}
        except json.JSONDecodeError:
            args = {}
    else:
        args = raw_args or {}

    try:
        if name == "get_system_status":
            res = await asyncio.to_thread(system.get_system_status)
        elif name == "get_network_info":
            res = await asyncio.to_thread(system.get_network_info)
        elif name == "open_app":
            res = await asyncio.to_thread(system.open_app, args.get("app_name", ""))
        elif name == "save_profile":
            res = {
                "ok": True,
                "profile": memory.save_profile(
                    args.get("name", ""),
                    args.get("apps", []),
                    args.get("urls", []),
                    args.get("description", ""),
                ),
            }
        elif name == "list_profiles":
            res = {"ok": True, "profiles": memory.list_profiles()}
        elif name == "launch_profile":
            res = await asyncio.to_thread(system.launch_work_profile, memory, args.get("name", ""))
        elif name == "delete_profile":
            res = {"ok": memory.delete_profile(args.get("name", "")), "name": args.get("name", "")}
        elif name == "close_app":
            res = await asyncio.to_thread(system.close_app, args.get("app_name", ""))
        elif name == "set_volume":
            res = await asyncio.to_thread(system.set_volume, args.get("level"), args.get("mute"))
        elif name == "list_audio_apps":
            res = await asyncio.to_thread(system.list_audio_apps)
        elif name == "set_app_volume":
            res = await asyncio.to_thread(
                system.set_app_volume,
                args.get("app_name", ""),
                args.get("level"),
                args.get("mute"),
            )
        elif name == "set_brightness":
            res = await asyncio.to_thread(system.set_brightness, args.get("level", 70))
        elif name == "power_action":
            res = await asyncio.to_thread(system.power_action, args.get("action", ""))
        elif name == "run_powershell":
            res = await system.run_powershell(args.get("command", ""))
        elif name == "analyze_screen":
            res = await vision.analyze_screen(args.get("question", ""), settings)
        elif name == "web_search":
            res = await web.web_search(args.get("query", ""), args.get("max_results", 5))
        elif name == "fetch_webpage":
            res = await web.fetch_webpage(args.get("url", ""))
        elif name == "open_url":
            res = await asyncio.to_thread(web.open_url, args.get("target", ""), args.get("platform", "browser"))
        elif name == "add_note":
            res = {"ok": True, "note": memory.add_note(args.get("title", "Not"), args.get("content", ""))}
        elif name == "list_notes":
            res = {"ok": True, "notes": memory.list_notes(args.get("query"))}
        elif name == "delete_note":
            deleted = memory.delete_note(int(args.get("note_id", -1)))
            res = {"ok": deleted, "note_id": args.get("note_id")}
        elif name == "add_reminder":
            res = personal.add_reminder_smart(
                memory,
                text=args.get("text", ""),
                remind_at=args.get("remind_at"),
                in_minutes=args.get("in_minutes"),
            )
        elif name == "list_reminders":
            res = {"ok": True, "reminders": memory.list_reminders(include_done=False)}
        elif name == "save_memory":
            res = {"ok": True, "saved": memory.save_fact(args.get("key", ""), args.get("value", ""))}
        elif name == "morning_briefing":
            res = await personal.morning_briefing(memory, settings, args.get("city"))
        elif name == "search_files":
            res = await asyncio.to_thread(files.search_files, args.get("query", ""), args.get("folder"))
        elif name == "inspect_file":
            res = await asyncio.to_thread(files.inspect_file, args.get("file_path", ""))
        elif name == "read_file_excerpt":
            res = await asyncio.to_thread(files.read_file_excerpt, args.get("file_path", ""), args.get("max_chars", 6000))
        elif name == "write_file":
            res = await asyncio.to_thread(files.write_file_safe, args.get("file_path", ""), args.get("content", ""))
        elif name == "copy_file":
            res = await asyncio.to_thread(files.copy_file_safe, args.get("source", ""), args.get("destination", ""))
        elif name == "move_file":
            res = await asyncio.to_thread(files.move_file_safe, args.get("source", ""), args.get("destination", ""))
        elif name == "hash_file":
            res = await asyncio.to_thread(files.hash_file, args.get("file_path", ""), args.get("algorithm", "sha256"))
        elif name == "preview_downloads":
            res = await asyncio.to_thread(files.cleanup_downloads, "preview", int(args.get("older_than_days", 30)))
        elif name == "cleanup_downloads":
            res = await asyncio.to_thread(
                files.cleanup_downloads,
                args.get("mode", "organize"),
                int(args.get("older_than_days", 30)),
            )
        elif name == "create_local_backup":
            res = await asyncio.to_thread(
                files.create_local_backup,
                args.get("source_path", ""),
                args.get("backup_dir", ""),
                args.get("label", ""),
            )
        elif name == "get_clipboard":
            res = await files.get_clipboard(memory)
        elif name == "set_clipboard":
            res = await files.set_clipboard(args.get("text", ""), memory)
        elif name == "clipboard_helper":
            res = await files.clipboard_helper(args.get("action", "get"), args.get("text", ""), memory)
        elif name == "save_routine":
            res = {"ok": True, "routine": memory.save_routine(args.get("name", ""), args.get("prompt", ""))}
        elif name == "list_routines":
            res = {"ok": True, "routines": memory.list_routines()}
        elif name == "play_music":
            res = await media.play_music(
                args.get("query", ""),
                args.get("platform", "spotify"),
                args.get("browser", ""),
                settings=settings,
            )
        elif name == "spotify_play":
            res = await spotify.spotify_play(
                args.get("query", ""),
                item_type=args.get("item_type", "track"),
                mode=args.get("mode", "desktop"),
                browser=args.get("browser", ""),
                settings=settings,
            )
        elif name == "spotify_now_playing":
            res = await spotify.spotify_now_playing(settings=settings)
        elif name == "spotify_control":
            res = await spotify.spotify_control(args.get("action", "resume"), args.get("value"), settings=settings)
        elif name == "spotify_queue":
            res = await spotify.spotify_queue(args.get("query", ""), settings=settings)
        elif name == "spotify_status":
            res = await spotify.spotify_status(settings=settings)
        elif name == "media_control":
            res = await asyncio.to_thread(media.media_control, args.get("action", "play_pause"))
        elif name == "list_windows":
            res = await asyncio.to_thread(windows.list_windows)
        elif name == "focus_window":
            res = await asyncio.to_thread(windows.manage_window, args.get("title_query", ""), "focus")
        elif name == "manage_window":
            res = await asyncio.to_thread(windows.manage_window, args.get("title_query", ""), args.get("action", "focus"))
        elif name == "close_window":
            res = await asyncio.to_thread(windows.manage_window, args.get("title_query", ""), "close")
        elif name == "split_screen":
            res = await asyncio.to_thread(windows.split_screen, args.get("left_window", ""), args.get("right_window", ""))
        elif name == "minimize_all_windows":
            res = await asyncio.to_thread(windows.minimize_all_windows)
        elif name == "send_hotkey":
            res = await asyncio.to_thread(media.send_hotkey, args.get("keys", ""))
        elif name == "ghost_type_r":
            res = await asyncio.to_thread(
                automation.ghost_type_r,
                args.get("text", ""),
                args.get("speed", "human"),
                bool(args.get("press_enter", False)),
                args.get("target_window", ""),
            )
        elif name == "diagnose_system":
            res = await asyncio.to_thread(automation.diagnose_system)
        elif name == "system_repair":
            res = await automation.system_repair(args.get("action", ""))
        else:
            res = {"ok": False, "error": f"Bilinmeyen araç: {name}"}
    except Exception as exc:
        res = {"ok": False, "error": str(exc)}

    out_str = json.dumps(res, ensure_ascii=False)
    line = f"[Mira Tool] {name}({args}) -> {out_str[:220]}"
    print(line, flush=True)
    try:
        from datetime import datetime

        log_path = settings.data_dir / "tool_calls.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now().isoformat(timespec='seconds')} {line}\n")
    except Exception:
        pass
    return out_str
