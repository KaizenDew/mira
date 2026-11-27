"""Bilgisayar dışından (ör. telefon asistanı) gelen bağlantılar için erişim anahtarı.

Host ve Origin kontrolü (mira.security) tarayıcı kaynaklı saldırıları durdurur ama
tarayıcı olmayan bir istemciyi durdurmaz: Origin göndermez, Host başlığını da istediği
gibi yazar. Bu yüzden yerel olmayan her HTTP ve WebSocket isteği
`Authorization: Bearer <MIRA_ACCESS_KEY>` taşımak zorundadır.

Bir istek yalnızca şu üçü birden doğruysa yereldir:
- bağlanan adres bu bilgisayarın kendisi,
- Host başlığı yerel bir ad,
- araya bir vekil sunucu girdiğini gösteren başlık yok (Tailscale Serve bunları ekler).

MIRA_ACCESS_KEY boşsa ya da 24 karakterden kısaysa uzaktan erişim tamamen kapalıdır.
"""

from __future__ import annotations

import hmac
import os
from typing import Any

from mira.security import LOOPBACK_HOSTS

MIN_KEY_LENGTH = 24
# "testclient" / "testserver": Starlette TestClient'ın varsayılan değerleri
_LOCAL_CLIENTS = {"127.0.0.1", "::1", "testclient"}
_LOCAL_HOSTS = LOOPBACK_HOSTS | {"testserver"}
_PROXY_HEADERS = (b"x-forwarded-for", b"x-forwarded-host", b"forwarded")


def _host_name(raw: str) -> str:
    raw = raw.strip().lower()
    if raw.startswith("["):
        return raw[: raw.find("]") + 1]
    return raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw


def is_local_request(scope: dict[str, Any]) -> bool:
    client = scope.get("client")
    headers = dict(scope.get("headers") or [])
    if not client or client[0] not in _LOCAL_CLIENTS:
        return False
    if any(name in headers for name in _PROXY_HEADERS):
        return False
    return _host_name(headers.get(b"host", b"").decode("latin-1")) in _LOCAL_HOSTS


def has_valid_key(scope: dict[str, Any], key: str) -> bool:
    if len(key) < MIN_KEY_LENGTH:
        return False
    sent = dict(scope.get("headers") or []).get(b"authorization", b"")
    scheme, _, token = sent.partition(b" ")
    return scheme.lower() == b"bearer" and hmac.compare_digest(token.strip(), key.encode("utf-8"))


class RemoteAccessMiddleware:
    """Saf ASGI ara katmanı: HTTP ile birlikte WebSocket bağlantılarını da denetler."""

    def __init__(self, app: Any, access_key: str | None = None) -> None:
        self.app = app
        self.access_key = (os.getenv("MIRA_ACCESS_KEY", "") if access_key is None else access_key).strip()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if (
            scope["type"] not in {"http", "websocket"}
            or is_local_request(scope)
            or has_valid_key(scope, self.access_key)
        ):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        body = '{"error": "Erişim anahtarı gerekli"}'.encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [(b"content-type", b"application/json; charset=utf-8"), (b"content-length", str(len(body)).encode())],
            }
        )
        await send({"type": "http.response.body", "body": body})
