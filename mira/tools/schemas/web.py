"""Araç tanımları: Web: arama, sayfa okuma, adres açma, tarayıcı ajanı."""

from __future__ import annotations

from typing import Any

SCHEMAS: list[dict[str, Any]] = [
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
]
