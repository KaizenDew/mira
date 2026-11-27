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
    app.add_middleware(RemoteAccessMiddleware, access_key=key)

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
