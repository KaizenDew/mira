"""Süreç listesi tek sistem çağrısıyla gelir; psutil taraması bazı bilgisayarlarda onlarca saniye sürüyor."""

from __future__ import annotations

import os
import sys

import psutil

from mira.tools import _winproc, system


def test_process_list_contains_this_python():
    me = next(p for p in _winproc.list_processes() if p.pid == os.getpid())
    assert "python" in me.name.lower() and me.rss > 1_000_000
    assert _winproc.is_running(me.name[:5])
    assert not _winproc.is_running("boyle-bir-surec-yok")


def test_status_does_not_walk_processes_one_by_one(monkeypatch):
    if sys.platform == "win32":
        monkeypatch.setattr(psutil, "process_iter", lambda *a, **k: (_ for _ in ()).throw(AssertionError("yavaş tarama")))
    top = system._top_processes()
    assert top and all(set(p) == {"name", "ram_pct"} for p in top)
    assert [p["ram_pct"] for p in top] == sorted((p["ram_pct"] for p in top), reverse=True)
