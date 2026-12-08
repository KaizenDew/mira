"""Arayüz dosyalarının telefona sıkıştırılmış ve önbelleklenebilir gitmesi; APK'nın olduğu gibi kalması."""

from __future__ import annotations

from fastapi.testclient import TestClient

from mira import app_update
from mira import server as server_mod
from mira.server import create_app
from tests.test_mira import _make_settings

BIG_JS = "console.log('mira');\n" * 2000


def _client(tmp_path, monkeypatch) -> TestClient:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>" + "<p>Mira</p>" * 600 + "</html>", encoding="utf-8")
    (dist / "assets" / "index-AbC123.js").write_bytes(BIG_JS.encode())
    monkeypatch.setattr(server_mod, "WEB_DIST_DIR", dist)
    return TestClient(create_app(settings=_make_settings(tmp_path)))


def test_hashed_assets_are_compressed_and_cached_for_good(tmp_path, monkeypatch):
    r = _client(tmp_path, monkeypatch).get("/assets/index-AbC123.js", headers={"accept-encoding": "gzip"})
    assert r.status_code == 200 and r.text == BIG_JS
    assert r.headers["content-encoding"] == "gzip"
    assert int(r.headers["content-length"]) < len(BIG_JS) / 10
    assert "immutable" in r.headers["cache-control"]


def test_index_is_compressed_but_always_revalidated(tmp_path, monkeypatch):
    r = _client(tmp_path, monkeypatch).get("/", headers={"accept-encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip" and r.headers["cache-control"] == "no-cache"


def test_apk_download_is_not_recompressed(tmp_path, monkeypatch):
    apk = tmp_path / "Mira.apk"
    apk.write_bytes(b"PK" + b"\0" * 50_000)
    monkeypatch.setattr(app_update, "apk_path", lambda *a, **k: apk)
    r = _client(tmp_path, monkeypatch).get("/api/app/apk", headers={"accept-encoding": "gzip"})
    assert r.status_code == 200 and "content-encoding" not in r.headers
    assert r.headers["content-length"] == str(apk.stat().st_size)


def test_small_api_answers_are_not_compressed(tmp_path, monkeypatch):
    r = _client(tmp_path, monkeypatch).get("/api/config", headers={"accept-encoding": "gzip"})
    assert r.status_code == 200 and "content-encoding" not in r.headers
