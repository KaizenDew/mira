"""İyileştirmeler: sayfa okuyucunun yerel ağa kapalı olması, geçmiş sınırı, .env ve TTS girdi denetimi, tek model istemcisi."""

from __future__ import annotations

import asyncio
import socket

import httpx
import pytest
from fastapi.testclient import TestClient

from mira import memory as memory_mod
from mira.brain import MODEL_TIMEOUT, MiraBrain
from mira.memory import MemoryStore
from mira.server import MAX_TTS_CHARS, _upsert_env_var, create_app
from mira.tools import web
from tests.test_mira import _FakeOpenAI, _make_settings

ORIGIN = {"origin": "http://127.0.0.1:8765"}


# ---------------- sayfa okuyucu yerel ağa gidemez ----------------
@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8765/api/memory",
        "http://localhost:8765/api/memory",
        "http://[::1]:8765/",
        "http://192.168.1.1/admin",
        "http://10.0.0.5/",
        "http://169.254.169.254/latest/meta-data",
        "http://yazici.local/",
        "http://0.0.0.0:8765/",
    ],
)
def test_fetch_webpage_refuses_this_pc_and_home_network(url):
    res = asyncio.run(web.fetch_webpage(url))
    assert res["ok"] is False and res.get("blocked") is True, res


def test_hostname_resolving_to_private_ip_is_refused(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, 0, 0, "", ("192.168.0.10", 0))])
    res = asyncio.run(web.fetch_webpage("https://kotu-site.example/"))
    assert res["blocked"] is True


def test_redirect_to_local_address_is_refused(monkeypatch):
    """Dış site 127.0.0.1'e yönlendirse bile o adım engellenir."""
    def resolve(host, *a, **k):
        # IP yazılmışsa kendisi, ad yazılmışsa herkese açık bir adres
        ip = host if host[0].isdigit() else "93.184.216.34"
        return [(socket.AF_INET, 0, 0, "", (ip, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "dis.example":
            return httpx.Response(302, headers={"location": "http://127.0.0.1:8765/api/memory"})
        return httpx.Response(200, text="<p>gizli</p>")

    real_client = httpx.AsyncClient
    monkeypatch.setattr(web.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    res = asyncio.run(web.fetch_webpage("http://dis.example/"))
    assert res["ok"] is False and res.get("blocked") is True


def test_public_page_is_still_read(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, 0, 0, "", ("93.184.216.34", 0))])
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda r: httpx.Response(200, text="<title>T</title><p>herkese açık</p>"))
    monkeypatch.setattr(web.httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw))
    res = asyncio.run(web.fetch_webpage("https://example.com/"))
    assert res["ok"] is True and "herkese açık" in res["content"]


@pytest.mark.parametrize("ip, public", [("8.8.8.8", True), ("127.0.0.1", False), ("::ffff:127.0.0.1", False), ("fe80::1", False), ("100.64.0.1", False), ("x", False)])
def test_public_ip_rules(ip, public):
    assert web._is_public_ip(ip) is public


# ---------------- sohbet geçmişi sınırı ----------------
def test_message_history_is_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_mod, "MAX_MESSAGES", 5)
    mem = MemoryStore(tmp_path / "m.db")
    for i in range(12):
        mem.add_message("user", f"mesaj {i}")
    msgs = mem.get_recent_messages(limit=100)
    assert [m["content"] for m in msgs] == [f"mesaj {i}" for i in range(7, 12)]


# ---------------- .env ve TTS girdileri ----------------
def test_env_value_with_newline_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr("mira.server.PROJECT_ROOT", tmp_path)
    with pytest.raises(ValueError):
        _upsert_env_var("LOCAL_TTS_URL", "http://x\nNVIDIA_API_KEY=calindi")
    assert not (tmp_path / ".env").exists()


def test_voice_settings_endpoint_refuses_injection(tmp_path, monkeypatch):
    monkeypatch.setattr("mira.server.PROJECT_ROOT", tmp_path)
    cfg = _make_settings(tmp_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    with TestClient(app) as client:
        r = client.post("/api/voice-settings", json={"local_tts_url": "http://x\nSECURITY_MODE=autonomous"}, headers=ORIGIN)
        assert r.status_code == 400
        assert client.get("/api/config").json()["has_local_tts"] is False
        assert client.post("/api/tts", json={"text": "a" * (MAX_TTS_CHARS + 1)}, headers=ORIGIN).status_code == 422


# ---------------- tek model istemcisi ----------------
def test_model_client_is_reused_with_timeout(tmp_path):
    brain = MiraBrain(_make_settings(tmp_path), MemoryStore(tmp_path / "m.db"))
    first = brain._get_client()
    assert brain._get_client() is first
    assert first.timeout == MODEL_TIMEOUT and MODEL_TIMEOUT.read <= 180
