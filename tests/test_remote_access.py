import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from mira.remote_access import RemoteAccessMiddleware

KEY = "k" * 32
REMOTE_HOST = {"host": "pc.example.ts.net"}
AUTH = {"authorization": f"Bearer {KEY}"}


def _client(key: str = KEY, **kwargs) -> TestClient:
    app = FastAPI()
    app.add_middleware(RemoteAccessMiddleware, access_key=key, verifier=None)  # .env'deki Cloudflare ayarı karışmasın

    @app.get("/ping")
    async def ping():
        return {"ok": True}

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept()
        await ws.send_json({"ok": True})
        await ws.close()

    return TestClient(app, **kwargs)


def test_local_request_needs_no_key():
    assert _client().get("/ping").status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        REMOTE_HOST,
        {**REMOTE_HOST, "authorization": "Bearer yanlis"},
        {"x-forwarded-for": "100.64.0.2"},  # vekil üzerinden gelen, Host'u yerel görünen istek
        {"cf-connecting-ip": "203.0.113.7"},  # Cloudflare Tunnel, Host'u yerel yazılmış
        {"cf-ray": "8a1b2c3d4e5f-IST"},
    ],
)
def test_remote_request_without_key_is_rejected(headers):
    assert _client().get("/ping", headers=headers).status_code == 401


def test_spoofed_local_host_from_another_machine_is_rejected():
    client = _client(client=("192.168.1.50", 50000))
    assert client.get("/ping", headers={"host": "127.0.0.1:8765"}).status_code == 401


def test_remote_request_with_key_is_accepted():
    assert _client().get("/ping", headers={**REMOTE_HOST, **AUTH}).status_code == 200


@pytest.mark.parametrize("key", ["", "kisa"])
def test_remote_access_is_off_without_a_long_enough_key(key):
    headers = {**REMOTE_HOST, "authorization": f"Bearer {key}"}
    assert _client(key).get("/ping", headers=headers).status_code == 401


def test_websocket_requires_key_when_remote():
    with pytest.raises(WebSocketDisconnect):
        with _client().websocket_connect("/ws", headers=REMOTE_HOST) as ws:
            ws.receive_json()
    with _client().websocket_connect("/ws", headers={**REMOTE_HOST, **AUTH}) as ws:
        assert ws.receive_json() == {"ok": True}


# ---- Cloudflare Access (tarayıcıdan evin dışından giriş) ----
import time

import jwt as pyjwt
from cryptography.hazmat.primitives.asymmetric import rsa

from mira.remote_access import AccessVerifier

TEAM = "ornek.cloudflareaccess.com"
AUD = "a" * 64
_RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER_RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _FakeJwks:
    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": _RSA.public_key()})()


def _token(key=_RSA, **claims) -> str:
    now = int(time.time())
    body = {"aud": [AUD], "iss": f"https://{TEAM}", "iat": now, "exp": now + 600, "email": "ben@example.com"}
    body.update(claims)
    return pyjwt.encode(body, key, algorithm="RS256", headers={"kid": "1"})


def _access_client() -> TestClient:
    app = FastAPI()
    app.add_middleware(RemoteAccessMiddleware, access_key=KEY, verifier=AccessVerifier(TEAM, AUD, jwks_client=_FakeJwks()))

    @app.get("/ping")
    async def ping():
        return {"ok": True}

    return TestClient(app)


def test_valid_access_login_is_accepted_without_key():
    headers = {**REMOTE_HOST, "cf-access-jwt-assertion": _token()}
    assert _access_client().get("/ping", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "token",
    [
        _token(key=_OTHER_RSA),  # başkasının imzası
        _token(aud=["baska-uygulama"]),
        _token(iss="https://saldirgan.cloudflareaccess.com"),
        _token(exp=int(time.time()) - 60),  # süresi dolmuş
        "bozuk.jeton.metni",
    ],
)
def test_forged_or_stale_access_login_is_rejected(token):
    headers = {**REMOTE_HOST, "cf-access-jwt-assertion": token}
    assert _access_client().get("/ping", headers=headers).status_code == 401


def test_access_login_is_ignored_when_not_configured():
    headers = {**REMOTE_HOST, "cf-access-jwt-assertion": _token()}
    assert _client().get("/ping", headers=headers).status_code == 401
