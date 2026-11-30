"""Araç tanımları: Dosyalar, yedek ve site oluşturma."""

from __future__ import annotations

from typing import Any

SCHEMAS: list[dict[str, Any]] = [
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
]
