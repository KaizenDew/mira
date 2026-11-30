"""Araç şemaları (modelin gördüğü fonksiyon tanımları) ve risk seviyeleri."""

from __future__ import annotations

from typing import Any

from mira.phone_control import ACTIONS as PHONE_ACTIONS
from mira.phone_control import SETTINGS_PAGES as PHONE_SETTINGS_PAGES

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
    "search_conversations": "safe",
    "backup_data": "safe",
    "remember": "safe",
    "recall_memory": "safe",
    "forget_memory": "confirm",
    "browse_and_open": "safe",
    "build_website": "safe",
    "handoff": "safe",
    "phone_control": "safe",
    "watch_screen_start": "safe",
    "watch_screen_stop": "safe",
    "morning_briefing": "safe",
    "gmail_search": "safe",
    "gmail_read": "safe",
    "gmail_labels": "safe",
    "gmail_create_draft": "safe",
    "youtube_search": "safe",
    "youtube_new_videos": "safe",
    "youtube_liked": "safe",
    "youtube_my_playlists": "safe",
    "youtube_playlist_videos": "safe",
    "contacts_search": "safe",
    "drive_search": "safe",
    "health_activity": "safe",
    "health_heart": "safe",
    "health_sleep": "safe",
    "health_weight": "safe",
    "calendar_list_events": "safe",
    "calendar_add_event": "safe",
    "calendar_delete_event": "confirm",
    "calendar_delete_events": "confirm",
    "google_tasks_list": "safe",
    "google_tasks_add": "safe",
    "google_tasks_complete": "safe",
    "google_tasks_delete": "confirm",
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
    "delete_routine": "confirm",
    "play_music": "safe",
    "spotify_play": "safe",
    "spotify_now_playing": "safe",
    "spotify_control": "safe",
    "spotify_queue": "safe",
    "spotify_my_playlists": "safe",
    "spotify_play_my_playlist": "safe",
    "spotify_play_liked": "safe",
    "spotify_create_playlist": "safe",
    "spotify_remove_from_playlist": "confirm",
    "spotify_play_nth": "safe",
    "spotify_like": "safe",
    "spotify_add_to_playlist": "safe",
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
    "gmail_send": "confirm",
    "delete_note": "confirm",
    "forget_conversations": "confirm",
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
            "description": "BİLGİSAYARIN ana ses seviyesini (0-100) ayarlar ya da sessize alır. Hiç argüman verilmezse hiçbir şeyi değiştirmez, yalnızca şu anki ses seviyesini okur: 'ses kaç?', 'ses açık mı?' sorularında argümansız çağır. 'Sesi biraz aç/kıs' denirse önce argümansız okuyup 10-15 puan artır/azalt. Telefonun sesi için phone_control kullan.",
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
            "name": "calendar_list_events",
            "description": "Google Takvim'deki etkinlikleri listeler ('bugün neler var', 'yarınki toplantılarım').",
            "parameters": {
                "type": "object",
                "properties": {
                    "start_date": {
                        "type": "string",
                        "description": "Başlangıç günü YYYY-MM-DD; boşsa bugün"
                    },
                    "days": {
                        "type": "integer",
                        "description": "Kaç günlük (varsayılan 1, hafta için 7)"
                    },
                    "query": {
                        "type": "string",
                        "description": "İsteğe bağlı arama kelimesi"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "calendar_add_event",
            "description": "Google Takvim'e etkinlik ekler. start yalnızca YYYY-MM-DD ise tüm gün etkinliği olur.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Etkinlik başlığı"
                    },
                    "start": {
                        "type": "string",
                        "description": "ISO başlangıç (ör: 2026-11-27T15:00:00) ya da tüm gün için YYYY-MM-DD"
                    },
                    "end": {
                        "type": "string",
                        "description": "İsteğe bağlı ISO bitiş"
                    },
                    "duration_minutes": {
                        "type": "integer",
                        "description": "end yoksa süre (varsayılan 60)"
                    },
                    "location": {
                        "type": "string",
                        "description": "Konum"
                    },
                    "description": {
                        "type": "string",
                        "description": "Açıklama"
                    }
                },
                "required": [
                    "title",
                    "start"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "calendar_delete_event",
            "description": "Google Takvim etkinliğini siler. event_id önce calendar_list_events ile alınır.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event_id": {
                        "type": "string",
                        "description": "Etkinlik kimliği"
                    }
                },
                "required": [
                    "event_id"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "google_tasks_list",
            "description": "Google Görevler'deki tamamlanmamış görevleri listeler.",
            "parameters": {
                "type": "object",
                "properties": {}
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "google_tasks_add",
            "description": "Google Görevler'e görev ekler. Yalnızca GÜN saklanır, saat saklanmaz; belirli saatte uyarı için add_reminder kullan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Görev"
                    },
                    "due_date": {
                        "type": "string",
                        "description": "İsteğe bağlı son gün YYYY-MM-DD"
                    },
                    "notes": {
                        "type": "string",
                        "description": "Not"
                    }
                },
                "required": [
                    "title"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "google_tasks_complete",
            "description": "Google görevini tamamlandı işaretler. task_id önce google_tasks_list ile alınır.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {
                        "type": "string",
                        "description": "Görev kimliği"
                    }
                },
                "required": [
                    "task_id"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "google_tasks_delete",
            "description": "Google görevini siler. task_id önce google_tasks_list ile alınır.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {
                        "type": "string",
                        "description": "Görev kimliği"
                    }
                },
                "required": [
                    "task_id"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_conversations",
            "description": "Eski sohbetlerde (özetler ve mesajlar) arar. 'Geçen hafta ne konuşmuştuk', 'sana X'ten bahsetmiştim', 'daha önce ne demiştin' gibi sorularda kullan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Aranacak anahtar kelimeler (ör. 'tatil otel', 'doktor randevusu')"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "En fazla kaç sonuç (1-20, varsayılan 8)"
                    }
                },
                "required": [
                    "query"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "backup_data",
            "description": "Mira'nın hafızasını (notlar, hatırlatmalar, bilgiler, sohbet geçmişi) hemen yedekler. Mira bunu zaten günde bir kendiliğinden yapar.",
            "parameters": {
                "type": "object",
                "properties": {}
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "forget_conversations",
            "description": "Tüm sohbet geçmişini ve sohbet özetlerini kalıcı olarak siler (notlar, hatırlatmalar ve kayıtlı bilgiler kalır). Yalnızca kullanıcı açıkça 'konuşmalarımızı unut / geçmişi sil' derse.",
            "parameters": {
                "type": "object",
                "properties": {}
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "gmail_search",
            "description": "Gmail'de arar ve en yeni mailleri (gönderen, konu, kısa özet, message_id) listeler.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Gmail arama ifadesi (is:unread, from:ali, subject:fatura, newer_than:2d). Boşsa gelen kutusu."
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "En fazla kaç mail (1-10, varsayılan 5)"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "gmail_read",
            "description": "Tek bir mailin metnini okur (özetlemek için). message_id önce gmail_search ile alınır.",
            "parameters": {
                "type": "object",
                "properties": {
                    "message_id": {
                        "type": "string",
                        "description": "Mail kimliği"
                    }
                },
                "required": [
                    "message_id"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "gmail_create_draft",
            "description": "Gmail'de mail TASLAĞI oluşturur, göndermez. Kullanıcı 'taslak hazırla', 'yaz ama gönderme' derse ya da göndermeyi açıkça istemediyse bunu kullan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {
                        "type": "string",
                        "description": "Alıcı adres(ler)i, virgülle ayrılır. Yanıtta boş bırakılırsa mailin göndereni. Adı bilinip adresi bilinmiyorsa önce contacts_search; adres UYDURMA."
                    },
                    "subject": {
                        "type": "string",
                        "description": "Konu. Yanıtta boş bırakılırsa 'Re: <eski konu>'."
                    },
                    "body": {
                        "type": "string",
                        "description": "Mailin düz metni (kullanıcının adına, onun üslubuyla; imza olarak yalnızca kullanıcının adını bildiğin biçimde kullan)."
                    },
                    "cc": {
                        "type": "string",
                        "description": "İsteğe bağlı bilgi (CC) adresleri, virgülle ayrılır."
                    },
                    "reply_to_message_id": {
                        "type": "string",
                        "description": "Bir maili yanıtlıyorsan onun message_id değeri (gmail_search ile alınır). Yanıt aynı zincire girer."
                    }
                },
                "required": [
                    "body"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "gmail_send",
            "description": "Maili GÖNDERİR ya da bir maili yanıtlar. Yalnızca kullanıcı açıkça 'gönder' / 'yanıtla' dediğinde kullan; her seferinde kullanıcı onayı istenir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {
                        "type": "string",
                        "description": "Alıcı adres(ler)i, virgülle ayrılır. Yanıtta boş bırakılırsa mailin göndereni. Adı bilinip adresi bilinmiyorsa önce contacts_search; adres UYDURMA."
                    },
                    "subject": {
                        "type": "string",
                        "description": "Konu. Yanıtta boş bırakılırsa 'Re: <eski konu>'."
                    },
                    "body": {
                        "type": "string",
                        "description": "Mailin düz metni (kullanıcının adına, onun üslubuyla; imza olarak yalnızca kullanıcının adını bildiğin biçimde kullan)."
                    },
                    "cc": {
                        "type": "string",
                        "description": "İsteğe bağlı bilgi (CC) adresleri, virgülle ayrılır."
                    },
                    "reply_to_message_id": {
                        "type": "string",
                        "description": "Bir maili yanıtlıyorsan onun message_id değeri (gmail_search ile alınır). Yanıt aynı zincire girer."
                    }
                },
                "required": [
                    "body"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "gmail_labels",
            "description": "Gmail etiketlerini ve gelen kutusundaki okunmamış sayısını listeler.",
            "parameters": {
                "type": "object",
                "properties": {}
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "youtube_search",
            "description": "YouTube'da video arar ve LİSTELER (oynatmaz). Doğrudan oynatmak için play_music(platform='youtube').",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Arama metni"
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "En fazla kaç video"
                    }
                },
                "required": [
                    "query"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "youtube_new_videos",
            "description": "Kullanıcının abone olduğu kanallardaki yeni videoları listeler ('aboneliklerimde yeni ne var').",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "description": "Son kaç gün (varsayılan 3)"
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "En fazla kaç video"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "youtube_liked",
            "description": "Kullanıcının YouTube'da beğendiği videoları listeler.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_results": {
                        "type": "integer",
                        "description": "En fazla kaç video"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "youtube_my_playlists",
            "description": "Kullanıcının YouTube oynatma listelerini sıralar.",
            "parameters": {
                "type": "object",
                "properties": {}
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "youtube_playlist_videos",
            "description": "Kullanıcının KENDİ YouTube oynatma listesindeki videoları listeler. Liste yoksa 'yok' der.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Liste adı"
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "En fazla kaç video"
                    }
                },
                "required": [
                    "name"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "contacts_search",
            "description": "Google rehberinde kişi arar ve e-posta/telefon bilgisini döner ('Ali'nin numarası ne').",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Ad, e-posta ya da numaranın bir kısmı"
                    }
                },
                "required": [
                    "query"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "drive_search",
            "description": "Google Drive'da dosyaları ADINA göre arar (içerik okuyamaz). Yerel bilgisayar dosyaları için search_files kullan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Dosya adından kelimeler; boşsa son değişen dosyalar"
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "En fazla kaç dosya (varsayılan 10)"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "health_activity",
            "description": "Google Health'ten günlük adım, mesafe ve toplam kalori ('bugün kaç adım attım'). KİLO içermez; kilo için health_weight, uyku için health_sleep, nabız için health_heart.",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "description": "Bugün dahil kaç gün (1-14, varsayılan 1; dün için 2)"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "health_heart",
            "description": "Google Health'ten günlük ortalama/en düşük/en yüksek ve dinlenik nabız.",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "description": "Kaç gün (1-14, varsayılan 7)"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "health_sleep",
            "description": "Google Health'ten uyku kayıtları: başlangıç, bitiş, uyunan süre, evreler ('dün gece kaç saat uyudum').",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "description": "Son kaç gün (varsayılan 3)"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "health_weight",
            "description": "Google Health'ten vücut ağırlığı ölçümleri ('son kilom kaç', 'kaç kiloyum').",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "description": "Son kaç gün (varsayılan 90)"
                    }
                }
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "calendar_delete_events",
            "description": "Birden çok takvim etkinliğini TEK onayla siler. Kimlikler calendar_list_events sonucundan alınır. Tekrarlayan etkinliğin bütün günlerini silmek için series_id ver.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event_ids": {
                        "type": "array",
                        "items": {
                            "type": "string"
                        },
                        "description": "event_id ya da series_id listesi"
                    }
                },
                "required": [
                    "event_ids"
                ]
            }
        }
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
            "description": (
                "Kullanıcının öğrettiği beceriyi (rutini) kaydeder ya da günceller: 'X dediğimde Y yap'. "
                "Kullanıcı o sözü söylediğinde ya da arayüzden tıkladığında adımlar uygulanır."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Kısa beceri adı (ör: 'Film Modu')"},
                    "prompt": {"type": "string", "description": "Beceri çalışınca yapılacak adımlar, kendi başına anlaşılır bir komut olarak"},
                    "triggers": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Kullanıcının bu beceriyi çalıştırmak için söyleyeceği sözler (ör: ['film modu'])",
                    },
                },
                "required": ["name", "prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_routines",
            "description": "Öğretilen becerileri (rutinleri) listeler.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_routine",
            "description": "Öğretilen bir beceriyi siler ('şunu unut', 'film modu becerisini kaldır').",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Beceri adı ya da tetikleyici sözü"}},
                "required": ["name"],
            },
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
            "name": "spotify_my_playlists",
            "description": "Kullanıcının Spotify hesabındaki KENDİ çalma listelerinin adlarını sıralar.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_play_my_playlist",
            "description": "Kullanıcının KENDİ Spotify çalma listesini adıyla çalar ('benim X listemi çal'). Böyle bir listesi yoksa hiçbir şey çalmaz ve 'yok' der; genel aramaya düşmez.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Çalma listesinin adı"},
                    "shuffle": {"type": "boolean", "description": "Karışık çalsın mı (belirtilmediyse verme)"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_play_nth",
            "description": "Bir listedeki N. şarkıyı açar ('listedeki 2. şarkıyı aç', 'Spor listemin 3. şarkısı'). playlist boşsa şu an çalan liste/albüm kullanılır; doluysa kullanıcının KENDİ listesi.",
            "parameters": {
                "type": "object",
                "properties": {
                    "number": {"type": "integer", "description": "Kaçıncı şarkı (1'den başlar)"},
                    "playlist": {"type": "string", "description": "Liste adı; çalan listeden devam isteniyorsa boş bırak"},
                },
                "required": ["number"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_create_playlist",
            "description": "Spotify'da yeni çalma listesi oluşturur (varsayılan gizli). add_current=true ise çalan şarkıyı da içine ekler. Aynı adda liste varsa oluşturmaz.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Yeni listenin adı"},
                    "add_current": {"type": "boolean", "default": False},
                    "public": {"type": "boolean", "default": False, "description": "Yalnızca kullanıcı 'herkese açık' derse true"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_remove_from_playlist",
            "description": "Şu an çalan (veya adı verilen) şarkıyı kullanıcının KENDİ çalma listesinden çıkarır. Liste yoksa bir şey yapmaz ve 'yok' der.",
            "parameters": {
                "type": "object",
                "properties": {
                    "playlist": {"type": "string", "description": "Şarkının çıkarılacağı listenin adı"},
                    "query": {"type": "string", "description": "Boşsa çalan şarkı; doluysa şarkı ve sanatçı adı"},
                },
                "required": ["playlist"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_play_liked",
            "description": "Kullanıcının Beğenilen Şarkılar'ından çalar ('beğendiklerimi çal').",
            "parameters": {"type": "object", "properties": {"shuffle": {"type": "boolean"}}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_like",
            "description": "Şu an çalan (veya adı verilen) şarkıyı Spotify Beğenilenler'e ekler; remove=true ise beğenmekten çıkarır.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Boşsa çalan şarkı; doluysa şarkı ve sanatçı adı"},
                    "remove": {"type": "boolean", "default": False},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spotify_add_to_playlist",
            "description": "Şu an çalan (veya adı verilen) şarkıyı kullanıcının KENDİ çalma listesine ekler. Liste yoksa eklemez ve 'yok' der.",
            "parameters": {
                "type": "object",
                "properties": {
                    "playlist": {"type": "string", "description": "Hedef çalma listesinin adı"},
                    "query": {"type": "string", "description": "Boşsa çalan şarkı; doluysa şarkı ve sanatçı adı"},
                },
                "required": ["playlist"],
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
    {
        "type": "function",
        "function": {
            "name": "remember",
            "description": "Kullanıcı hakkında kalıcı bir bilgiyi uzun süreli hafızaya kaydeder ('şunu hatırla', 'unutma', kendisi hakkında söylediği önemli bilgi). Şifre, kart, kimlik numarası gibi gizli bilgileri KAYDETME.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "Tek cümlelik anı, üçüncü şahısla (ör. 'Kullanıcının annesinin doğum günü 12 Mart.')"
                    },
                    "category": {
                        "type": "string",
                        "enum": [
                            "kişisel",
                            "tercih",
                            "ilişki",
                            "iş",
                            "sağlık",
                            "hedef",
                            "alışkanlık",
                            "diğer"
                        ]
                    },
                    "importance": {
                        "type": "integer",
                        "description": "1-5; 5 = çok temel (ad, aile), 3 = faydalı ayrıntı"
                    }
                },
                "required": [
                    "text"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "recall_memory",
            "description": "Uzun süreli hafızada (anılar) arar. 'Benim hakkımda ne biliyorsun', 'X'in adı neydi', 'neyi seviyordum' gibi sorularda kullan. Sorgu boşsa en önemli anıları listeler.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Aranacak kelimeler; boş = en önemli anılar"
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "forget_memory",
            "description": "Uzun süreli hafızadan bir anıyı siler (kullanıcı yanlış olduğunu ya da unutmanı söylerse). Önce recall_memory ile id'yi bul.",
            "parameters": {
                "type": "object",
                "properties": {
                    "memory_id": {
                        "type": "integer"
                    }
                },
                "required": [
                    "memory_id"
                ]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "browse_and_open",
            "description": "Mira'nın kendi görünmez tarayıcısıyla internette arar, sayfaları kendisi açıp okur, gerekirse bağlantılara tıklar ve isteği EN İYİ karşılayan sayfayı bulup kullanıcının ekranında açar. 'Bana X bul ve aç', 'en uygun fiyatlı Y'yi bul', 'Z'nin resmi sitesini aç', 'şu konudaki en iyi yazıyı aç' gibi bulma + açma isteklerinde kullan. Yalnızca arama sayfası açılsın istenirse open_url kullan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "goal": {
                        "type": "string",
                        "description": "Kullanıcının ne bulmak istediği, ayrıntılarıyla (ör. '1500 TL altı, gürültü engelleyen kablosuz kulaklık')"
                    },
                    "open": {
                        "type": "boolean",
                        "description": "Bulunan sayfa ekranda açılsın mı (varsayılan true)"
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
            "name": "build_website",
            "description": "Kullanıcı için web sitesi YAPAR (portfolio, kişisel site, landing page, tanıtım sayfası, özgeçmiş sitesi…), Belgeler > Mira Siteler klasörüne kaydeder ve Chrome'da açar. 'Bana X sitesi yap/oluştur/tasarla', 'React ile site yap' isteklerinde MUTLAKA bunu kullan; sayfayı write_file ile kendin yazmaya çalışma. Varsayılan React (kurulum gerektirmez).",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Kısa site adı, klasör adı olur (ör. 'portfolio')"},
                    "brief": {
                        "type": "string",
                        "description": "Sitenin ayrıntılı tarifi: ne sitesi, bölümler, kullanıcının verdiği bilgiler (ad, meslek, projeler), stil/renk istekleri. Kullanıcı ayrıntı vermediyse makul bir yapı öner.",
                    },
                    "framework": {"type": "string", "enum": ["react", "html"], "description": "Varsayılan react"},
                    "open": {"type": "boolean", "description": "Bitince ekranda açılsın mı (varsayılan true)"},
                },
                "required": ["brief"],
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
