"""Araç tanımları: Hafıza, notlar, hatırlatıcılar ve beceriler."""

from __future__ import annotations

from typing import Any

SCHEMAS: list[dict[str, Any]] = [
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
]
