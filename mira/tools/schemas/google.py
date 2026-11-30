"""Araç tanımları: Google hesabı: takvim, Gmail, görevler, Drive, kişiler, sağlık, sabah özeti."""

from __future__ import annotations

from typing import Any

SCHEMAS: list[dict[str, Any]] = [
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
            "name": "morning_briefing",
            "description": "Günaydın özeti: tarih/saat, hava durumu, bekleyen hatırlatmalar ve son notları getirir.",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string", "description": "Opsiyonel şehir adı"}},
            },
        },
    },
]
