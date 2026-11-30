"""Telefon uygulaması güncellemesi: son APK'nın bilgisi ve indirme ucu."""

from __future__ import annotations

import hashlib
import json

from fastapi.testclient import TestClient

from mira import app_update
from mira.server import create_app
from tests.test_mira import _make_settings


def _write_build(folder, code=12345, name="1.8", data=b"APK-ICERIGI"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "app-release.apk").write_bytes(data)
    meta = {"applicationId": "com.mira.assistant", "elements": [{"versionCode": code, "versionName": name, "outputFile": "app-release.apk"}]}
    (folder / "output-metadata.json").write_text(json.dumps(meta), encoding="utf-8")


def test_latest_reads_version_and_hash(tmp_path):
    _write_build(tmp_path)
    info = app_update.latest(tmp_path)
    assert info["available"] and info["version_code"] == 12345 and info["version_name"] == "1.8"
    assert info["package"] == "com.mira.assistant"
    assert info["sha256"] == hashlib.sha256(b"APK-ICERIGI").hexdigest()
    assert info["size"] == len(b"APK-ICERIGI")


def test_latest_without_a_build(tmp_path):
    assert app_update.latest(tmp_path) == {"available": False}
    (tmp_path / "app-release.apk").write_bytes(b"x")
    (tmp_path / "output-metadata.json").write_text("bozuk", encoding="utf-8")
    assert app_update.latest(tmp_path) == {"available": False}


def test_endpoints_serve_the_apk(tmp_path, monkeypatch):
    build = tmp_path / "apk"
    _write_build(build)
    monkeypatch.setenv("MIRA_APK_DIR", str(build))
    with TestClient(create_app(settings=_make_settings(tmp_path))) as client:
        info = client.get("/api/app/latest").json()
        assert info["version_code"] == 12345
        res = client.get("/api/app/apk")
        assert res.status_code == 200 and res.content == b"APK-ICERIGI"
        assert res.headers["content-type"] == "application/vnd.android.package-archive"


def test_apk_missing_is_404(tmp_path, monkeypatch):
    monkeypatch.setenv("MIRA_APK_DIR", str(tmp_path / "yok"))
    with TestClient(create_app(settings=_make_settings(tmp_path))) as client:
        assert client.get("/api/app/latest").json() == {"available": False}
        assert client.get("/api/app/apk").status_code == 404
