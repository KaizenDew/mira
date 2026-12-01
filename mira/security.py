"""Yerel sunucuyu tarayıcı kaynaklı saldırılara karşı korur.

Mira 127.0.0.1 üzerinde dinler ama bu tek başına yeterli değildir: kullanıcının
ziyaret ettiği HERHANGİ bir web sitesi `ws://127.0.0.1:8765/ws` adresine
bağlanabilir (WebSocket'lerde CORS yoktur) ve onay mesajını kendisi göndererek
araç çalıştırabilir. Aynı şekilde gövdesiz POST istekleri CORS ön kontrolüne
takılmadan sunucuya ulaşır. DNS rebinding ile de Host başlığı taklit edilebilir.

Bu modül iki kontrol uygular:
- Host başlığı yalnızca yerel adlar (veya ALLOWED_HOSTS) olabilir.
- Origin başlığı varsa yalnızca Mira HUD'un kendi adresleri (veya ALLOWED_ORIGINS) olabilir.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterable
from urllib.parse import urlsplit

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
# Starlette TestClient'ın varsayılan Host değeri
_TEST_HOSTS = {"testserver"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# Bilgisayarın o anki ağ adresleri (telefon kapısı açıkken mira.lan kaydeder). Açılışta bir kez
# hesaplanan liste yetmez: bilgisayar Wi-Fi bağlanmadan açılır ya da ağ değiştirirse telefonun
# gönderdiği Host (yeni IP) reddediliyordu. Yalnızca bu makinenin kendi adresleri eklenir.
_dynamic_hosts: Callable[[], Iterable[str]] | None = None
_DYNAMIC_TTL = 15.0
_dynamic_cache: tuple[float, frozenset[str]] = (0.0, frozenset())


def register_dynamic_hosts(fn: Callable[[], Iterable[str]] | None) -> None:
    global _dynamic_hosts, _dynamic_cache
    _dynamic_hosts = fn
    _dynamic_cache = (0.0, frozenset())


def _current_dynamic_hosts() -> frozenset[str]:
    global _dynamic_cache
    if _dynamic_hosts is None:
        return frozenset()
    now = time.monotonic()
    if now - _dynamic_cache[0] > _DYNAMIC_TTL:
        try:
            _dynamic_cache = (now, frozenset(h.lower() for h in _dynamic_hosts()))
        except Exception:
            _dynamic_cache = (now, frozenset())
    return _dynamic_cache[1]


def _split_env(name: str) -> set[str]:
    return {v.strip().rstrip("/") for v in os.getenv(name, "").split(",") if v.strip()}


def _strip_port(host: str) -> str:
    host = host.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        return host[: end + 1] if end >= 0 else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


class OriginPolicy:
    def __init__(self, host: str, port: int) -> None:
        self.allowed_hosts = set(LOOPBACK_HOSTS) | _TEST_HOSTS | {h.lower() for h in _split_env("ALLOWED_HOSTS")}
        bind_host = host.strip().lower()
        if bind_host and bind_host not in {"0.0.0.0", "::"}:
            self.allowed_hosts.add(bind_host)

        origins: set[str] = set()
        for h in ("127.0.0.1", "localhost", "[::1]"):
            for p in (port, 5173):  # 5173 = Vite geliştirme sunucusu
                origins.add(f"http://{h}:{p}")
        if bind_host and bind_host not in {"0.0.0.0", "::"} | LOOPBACK_HOSTS:
            origins.add(f"http://{bind_host}:{port}")
        # Evin dışından erişim adresi (Cloudflare Tunnel): arayüz bu adresten açılır.
        # Girişi Cloudflare Access ve mira.remote_access yapar; burası yalnızca adı tanır.
        public = urlsplit(os.getenv("MIRA_PUBLIC_URL", "").strip())
        if public.scheme == "https" and public.hostname:
            self.allowed_hosts.add(public.hostname.lower())
            origins.add(f"https://{public.netloc.lower()}")
        self.allowed_origins = origins | _split_env("ALLOWED_ORIGINS")

    def host_ok(self, host_header: str | None) -> bool:
        if not host_header:
            return False
        host = _strip_port(host_header)
        return host in self.allowed_hosts or host in _current_dynamic_hosts()

    def origin_ok(self, origin: str | None) -> bool:
        # Origin göndermeyen istemciler (curl, Python, tepsi uygulaması) tarayıcı değildir.
        if origin is None or origin == "":
            return True
        if origin == "null":
            return False
        parts = urlsplit(origin)
        normalized = f"{parts.scheme}://{parts.netloc}".lower()
        return normalized in {o.lower() for o in self.allowed_origins}
