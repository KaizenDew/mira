"""Araç tanımları: Bilgisayar: sistem, ses, ekran, pencereler, uygulamalar, pano, PowerShell."""

from __future__ import annotations

from typing import Any

SCHEMAS: list[dict[str, Any]] = [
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
            "description": "BİLGİSAYARIN ana ses seviyesini (0-100) ayarlar ya da sessize alır. 'Sesi aç / yükselt / biraz aç' = TEK çağrıda change=10 "
                "('çok aç' 20); 'sesi kıs / azalt' = change=-10. Kesin yüzde söylenirse level ver. Hiç argüman verilmezse hiçbir şeyi "
                "DEĞİŞTİRMEZ, yalnızca okur ('ses kaç?' soruları için); okuduktan sonra 'yükselttim' deme. Telefonun sesi için phone_control kullan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "level": {"type": "integer", "minimum": 0, "maximum": 100, "description": "Ses yüzdesi (0-100)"},
                    "mute": {"type": "boolean", "description": "Sessize almak için true, açmak için false"},
                    "change": {"type": "integer", "minimum": -100, "maximum": 100, "description": "Mevcut sese göre artış (+) ya da azalış (-), ör. 10 ya da -10"},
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
    {
        "type": "function",
        "function": {
            "name": "watch_screen_start",
            "description": "Ekranı arka planda izlemeye başlar ve söylenmeye değer bir şey görünce (hata, uyarı, beklenen olay) kendiliğinden konuşarak araya girer. YALNIZCA kullanıcı açıkça isterse kullan: 'ekranımı izle', 'kod yazarken hata görürsen söyle', 'indirme bitince haber ver'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "goal": {
                        "type": "string",
                        "description": "Neye dikkat edileceği (ör. 'kodumda hata görürsen söyle')"
                    },
                    "minutes": {
                        "type": "integer",
                        "description": "Kaç dakika izlensin (1-60, varsayılan 20)"
                    }
                },
                "required": [
                    "goal"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "watch_screen_stop",
            "description": "Ekran izlemeyi durdurur ('izlemeyi bırak', 'ekranıma bakma').",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
]
