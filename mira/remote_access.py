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

Tarayıcıdan evin dışından giriş (Cloudflare Access): Cloudflare, girişi geçen her isteğe imzalı
bir jeton (`Cf-Access-Jwt-Assertion`) ekler. CF_ACCESS_TEAM_DOMAIN ve CF_ACCESS_AUD tanımlıysa
imzası, uygulama etiketi (aud), yayıncısı ve süresi doğrulanan jeton da erişim anahtarı yerine geçer.
Jeton taklit edilemez: imza Cloudflare'in yayımladığı açık anahtarlarla doğrulanır.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
from typing import Any

log = logging.getLogger(__name__)
ACCESS_JWT_HEADER = b"cf-access-jwt-assertion"

from mira.security import LOOPBACK_HOSTS

MIN_KEY_LENGTH = 24
# "testclient" / "testserver": Starlette TestClient'ın varsayılan değerleri
_LOCAL_CLIENTS = {"127.0.0.1", "::1", "testclient"}
_LOCAL_HOSTS = LOOPBACK_HOSTS | {"testserver"}
# Cloudflare Tunnel (cloudflared) bilgisayarın kendisinden bağlanır; cf-* başlıkları isteğin
# internetten geldiğini gösterir. Host'u yerel yazılmış bir tünel isteği de bu yüzden anahtar ister.
_PROXY_HEADERS = (b"x-forwarded-for", b"x-forwarded-host", b"forwarded", b"cf-connecting-ip", b"cf-ray", b"cdn-loop")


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


class AccessVerifier:
    """Cloudflare Access jetonunu doğrular (RS256, aud, iss, süre)."""

    def __init__(self, team_domain: str, aud: str, jwks_client: Any = None) -> None:
        team = team_domain.strip().lower().removeprefix("https://").rstrip("/")
        self.issuer = f"https://{team}"
        self.aud = aud.strip()
        if jwks_client is None:
            import jwt

            jwks_client = jwt.PyJWKClient(f"{self.issuer}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600)
        self._jwks = jwks_client

    @classmethod
    def from_env(cls) -> "AccessVerifier | None":
        team, aud = os.getenv("CF_ACCESS_TEAM_DOMAIN", "").strip(), os.getenv("CF_ACCESS_AUD", "").strip()
        return cls(team, aud) if team and aud else None

    def verify(self, token: str) -> dict[str, Any] | None:
        import jwt

        try:
            signing_key = self._jwks.get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self.aud,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "aud", "iss"]},
            )
        except Exception as e:  # imza, süre, aud, ağ: hepsi "giriş yok" demek
            log.info("Cloudflare Access jetonu reddedildi: %s", e.__class__.__name__)
            return None


class RemoteAccessMiddleware:
    """Saf ASGI ara katmanı: HTTP ile birlikte WebSocket bağlantılarını da denetler."""

    # Oturumu olmayan tarayıcının da açabilmesi gereken tek yer: giriş sayfası
    PUBLIC_PATHS = {"/login"}

    def __init__(
        self,
        app: Any,
        access_key: str | None = None,
        verifier: AccessVerifier | None | bool = True,
        web_login: Any = None,
    ) -> None:
        self.app = app
        self.access_key = (os.getenv("MIRA_ACCESS_KEY", "") if access_key is None else access_key).strip()
        self.web_login = web_login  # mira.web_login.WebLogin: tarayıcı oturum çerezi
        # True: ortamdan oku; None/False: Cloudflare Access girişi kapalı
        self.verifier = AccessVerifier.from_env() if verifier is True else (verifier or None)

    async def _has_access_login(self, scope: dict[str, Any]) -> bool:
        if self.verifier is None:
            return False
        token = dict(scope.get("headers") or []).get(ACCESS_JWT_HEADER, b"").decode("latin-1").strip()
        if not token:
            return False
        # İlk istekte açık anahtarlar indirilir; olay döngüsünü bekletme
        return await asyncio.to_thread(self.verifier.verify, token) is not None

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if (
            scope["type"] not in {"http", "websocket"}
            or is_local_request(scope)
            or has_valid_key(scope, self.access_key)
            or (self.web_login is not None and self.web_login.valid_request(scope))
            or (scope["type"] == "http" and scope.get("path") in self.PUBLIC_PATHS)
            or await self._has_access_login(scope)
        ):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        headers = dict(scope.get("headers") or [])
        if scope.get("method") == "GET" and b"text/html" in headers.get(b"accept", b""):
            # Tarayıcıdan açılan sayfa: JSON hatası yerine giriş sayfası
            await send({"type": "http.response.start", "status": 303, "headers": [(b"location", b"/login"), (b"content-length", b"0")]})
            await send({"type": "http.response.body", "body": b""})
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
