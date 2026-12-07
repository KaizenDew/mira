"""Evin dışından tarayıcı girişi: şifre, oturum çerezi, deneme sınırı ve tünel üzerinden uçtan uca."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_mira import _FakeOpenAI, _make_settings

from mira.brain import MiraBrain
from mira.memory import MemoryStore
from mira.server import create_app
from mira.web_login import COOKIE_NAME, Throttle, WebLogin

PASSWORD = "uzun-ve-gizli-sifre"
PUBLIC = "https://mira.example.com"
# Cloudflare Tunnel'dan gelen istek: Host genel ad, cf-connecting-ip gerçek istemci
TUNNEL = {"host": "mira.example.com", "cf-connecting-ip": "203.0.113.7"}


def test_password_is_stored_as_hash_only(tmp_path: Path):
    login = WebLogin(tmp_path)
    assert not login.enabled and not login.check_password(PASSWORD)
    login.set_password(PASSWORD)
    stored = (tmp_path / "web_login.json").read_text(encoding="utf-8")
    assert PASSWORD not in stored
    assert WebLogin(tmp_path).check_password(PASSWORD)
    assert not WebLogin(tmp_path).check_password(PASSWORD + "x")


def test_short_password_is_refused(tmp_path: Path):
    with pytest.raises(ValueError):
        WebLogin(tmp_path).set_password("kisa")


def test_session_token_cannot_be_forged_or_reused_after_password_change(tmp_path: Path):
    login = WebLogin(tmp_path)
    login.set_password(PASSWORD)
    token = login.issue()
    assert login.valid(token)
    expires, nonce, sig = token.split(".")
    assert not login.valid(f"{int(expires) + 999999}.{nonce}.{sig}")  # süreyi uzatmaya çalışan
    assert not login.valid("bozuk")
    assert not login.valid(token, now=time.time() + 31 * 24 * 3600)  # süresi dolmuş
    login.set_password(PASSWORD + "-yeni")
    assert not login.valid(token)  # şifre değişince eski oturumlar düşer


def test_throttle_per_address_and_total():
    t = Throttle(per_key=2, per_key_window=60, total=3, total_window=60)
    t.failed("a", now=0)
    t.failed("a", now=1)
    assert not t.allowed("a", now=2) and t.allowed("b", now=2)
    t.failed("b", now=3)
    assert not t.allowed("c", now=4)  # toplam sınır
    assert t.allowed("a", now=100)  # pencere geçince açılır


def _app(tmp_path: Path, monkeypatch, password: str | None = PASSWORD):
    monkeypatch.setenv("MIRA_PUBLIC_URL", PUBLIC)
    monkeypatch.setenv("MIRA_ACCESS_KEY", "k" * 32)
    cfg = _make_settings(tmp_path)
    if password:
        WebLogin(cfg.data_dir).set_password(password)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    return TestClient(app, base_url=PUBLIC)


def test_tunnel_request_without_login_is_sent_to_login_page(tmp_path: Path, monkeypatch):
    with _app(tmp_path, monkeypatch) as client:
        page = client.get("/", headers={**TUNNEL, "accept": "text/html"}, follow_redirects=False)
        assert page.status_code == 303 and page.headers["location"] == "/login"
        assert client.get("/api/memory", headers=TUNNEL).status_code == 401
        assert client.get("/login", headers=TUNNEL).status_code == 200


def test_tunnel_login_gives_session_that_opens_api_and_websocket(tmp_path: Path, monkeypatch):
    with _app(tmp_path, monkeypatch) as client:
        r = client.post(
            "/login",
            headers={**TUNNEL, "origin": PUBLIC, "content-type": "application/x-www-form-urlencoded"},
            content=f"password={PASSWORD}",
            follow_redirects=False,
        )
        assert r.status_code == 303
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
        assert client.get("/api/memory", headers=TUNNEL).status_code == 200
        # TestClient çerez kavanozunu WebSocket'e eklemez; tarayıcı ekler. Çerezi açıkça veriyoruz.
        session = f"{COOKIE_NAME}={client.cookies[COOKIE_NAME]}"
        with client.websocket_connect("/ws", headers={**TUNNEL, "origin": PUBLIC, "cookie": session}) as ws:
            ws.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect):  # çerezsiz aynı bağlantı reddedilir
            with client.websocket_connect("/ws", headers={**TUNNEL, "origin": PUBLIC}) as ws:
                ws.receive_json()


def test_wrong_password_is_rejected_and_throttled(tmp_path: Path, monkeypatch):
    with _app(tmp_path, monkeypatch) as client:
        form = {**TUNNEL, "origin": PUBLIC, "content-type": "application/x-www-form-urlencoded"}
        codes = [client.post("/login", headers=form, content="password=yanlis").status_code for _ in range(6)]
        assert codes[:5] == [401] * 5 and codes[5] == 429
        # Doğru şifre de kilit süresince kabul edilmez
        assert client.post("/login", headers=form, content=f"password={PASSWORD}").status_code == 429
        assert COOKIE_NAME not in client.cookies


def test_forged_cookie_does_not_open_websocket(tmp_path: Path, monkeypatch):
    with _app(tmp_path, monkeypatch) as client:
        client.cookies.set(COOKIE_NAME, "9999999999.abc.sahte", domain="mira.example.com")
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers={**TUNNEL, "origin": PUBLIC}) as ws:
                ws.receive_json()


def test_logout_revokes_session_on_server(tmp_path: Path, monkeypatch):
    with _app(tmp_path, monkeypatch) as client:
        form = {**TUNNEL, "origin": PUBLIC, "content-type": "application/x-www-form-urlencoded"}
        client.post("/login", headers=form, content=f"password={PASSWORD}", follow_redirects=False)
        stolen = client.cookies[COOKIE_NAME]
        assert client.get("/api/memory", headers=TUNNEL).status_code == 200
        r = client.post("/logout", headers={**TUNNEL, "origin": PUBLIC}, follow_redirects=False)
        assert r.status_code == 303
        # Kopyalanmış çerez çıkıştan sonra da açmamalı (yeniden başlatma sonrası dahil)
        client.cookies.set(COOKIE_NAME, stolen, domain="mira.example.com")
        assert client.get("/api/memory", headers=TUNNEL).status_code == 401
        assert not WebLogin(client.app.state.web_login.path.parent).valid(stolen)


def test_spoofed_cloudflare_header_counts_only_through_local_tunnel():
    from mira.web_login import client_key

    lan = {"client": ("192.168.1.50", 5000), "headers": [(b"cf-connecting-ip", b"1.2.3.4")]}
    assert client_key(lan) == "192.168.1.50"  # Wi-Fi'deki cihaz başlığı değiştirerek sınırı aşamaz
    tunnel = {"client": ("127.0.0.1", 5000), "headers": [(b"cf-connecting-ip", b"203.0.113.7")]}
    assert client_key(tunnel) == "203.0.113.7"
    assert client_key({"client": ("127.0.0.1", 5000), "headers": []}) == "127.0.0.1"


def test_login_is_closed_until_password_is_set(tmp_path: Path, monkeypatch):
    with _app(tmp_path, monkeypatch, password=None) as client:
        assert client.get("/login", headers=TUNNEL).status_code == 503
        r = client.post(
            "/login",
            headers={**TUNNEL, "origin": PUBLIC, "content-type": "application/x-www-form-urlencoded"},
            content="password=herhangi-bir-sey",
        )
        assert r.status_code == 503
