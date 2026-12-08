"""Veri klasörünün Windows dosya şifrelemesiyle (EFS) korunması."""

from __future__ import annotations

import sqlite3
import sys

import pytest

from mira import data_protect


def _data(tmp_path):
    d = tmp_path / "data"
    (d / "logs").mkdir(parents=True)
    (d / "vosk-tr").mkdir()
    (d / "memory.db").write_bytes(b"x")
    (d / "logs" / "mira.log").write_text("log", encoding="utf-8")
    (d / "vosk-tr" / "model.bin").write_bytes(b"m")
    return d


def test_targets_cover_files_and_logs_but_not_models(tmp_path):
    d = _data(tmp_path)
    names = {p.relative_to(tmp_path).as_posix() for p in data_protect._targets(d)}
    assert {"data", "data/memory.db", "data/logs", "data/logs/mira.log"} <= names
    assert not any("vosk" in n for n in names)


@pytest.mark.skipif(sys.platform != "win32", reason="EFS yalnız Windows'ta")
def test_failures_are_reported_not_raised(tmp_path, monkeypatch):
    d = _data(tmp_path)
    monkeypatch.setattr(data_protect, "is_encrypted", lambda p: False)
    monkeypatch.setattr(data_protect, "_encrypt", lambda p: 50)  # desteklenmiyor (Home sürümü)
    assert data_protect.protect_data_dir(d) == {"encrypted": 0, "failed": 4}


def test_switch_turns_it_off(tmp_path, monkeypatch):
    d = _data(tmp_path)
    monkeypatch.setenv("MIRA_ENCRYPT_DATA", "0")
    monkeypatch.setattr(data_protect, "_encrypt", lambda p: pytest.fail("kapalıyken dokunmamalı"))
    assert data_protect.protect_data_dir(d) == {"encrypted": 0, "failed": 0}


@pytest.mark.skipif(sys.platform != "win32", reason="EFS yalnız Windows'ta")
def test_real_efs_keeps_sqlite_working(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    db = d / "memory.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        c.execute("INSERT INTO t VALUES ('merhaba dünya')")
    res = data_protect.protect_data_dir(d)
    if res["failed"]:
        pytest.skip("Bu makinede EFS desteklenmiyor")
    assert data_protect.is_encrypted(db) and data_protect.is_encrypted(d)
    with sqlite3.connect(db) as c:  # şeffaf: arama aynen çalışır
        assert c.execute("SELECT x FROM t WHERE t MATCH 'merhaba'").fetchone() == ("merhaba dünya",)
    (d / "yeni.txt").write_text("a", encoding="utf-8")
    assert data_protect.is_encrypted(d / "yeni.txt")  # klasöre sonradan yazılan da şifreli
    assert data_protect.protect_data_dir(d) == {"encrypted": 0, "failed": 0}  # ikinci açılışta iş yok
