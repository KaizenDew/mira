"""Araç tanımları: Müzik ve video: Spotify, YouTube, medya tuşları."""

from __future__ import annotations

from typing import Any

SCHEMAS: list[dict[str, Any]] = [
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
                    "query": {"type": "string", "description": (
                        "Şarkı adı, sanatçı, albüm, çalma listesi veya Spotify linki/URI'si. Kullanıcının söylediği adı "
                        "KELİMESİ KELİMESİNE ver: 'bana', 'sen' gibi kelimeleri atma (şarkı adının parçası olabilir: 'Bana Rastla'), "
                        "kendin tahminle düzeltme ya da başka kelime ekleme; yanlış duyulmuş olsa bile araç en yakın şarkıyı kendisi bulur. "
                        "YALNIZCA kullanıcı açıkça 'random', 'rastgele', 'karışık', 'herhangi bir şarkı' derse query='rastgele' ver; "
                        "'rastla', 'rasta' gibi benzer sesli kelimeler bir şarkı adıdır, rastgele DEĞİLDİR."
                    )},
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
            "description": (
                "Spotify oynatmasını kontrol eder: pause (duraklat), resume (devam), next (sonraki), previous (önceki), shuffle, repeat, "
                "volume (Spotify ses düzeyi 0-100). 'Bu şarkıyı döngüye al / tekrar tekrar çalsın' = action='repeat', value='track' "
                "(çalan şarkı değişmez, yeni şarkı açma). 'Listeyi döngüye al' = value='context'. Döngüyle birlikte bir şarkı adı "
                "söylenirse önce o şarkıyı spotify_play ile aç, sonra repeat='track'."
            ),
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
]
