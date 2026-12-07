from __future__ import annotations

import logging

from mira import logfile


def test_server_logs_go_to_data_folder_and_setup_is_not_duplicated(tmp_path):
    first = logfile.setup(tmp_path / "a")
    path = logfile.setup(tmp_path / "b")  # ikinci kurulum öncekinin yerine geçer, çift yazmaz
    logging.getLogger("mira.test").warning("deneme kaydı")
    logging.getLogger("uvicorn.error").error("yakalanmamış hata")
    for logger in (logging.getLogger("mira"), logging.getLogger("uvicorn.error")):
        mine = [h for h in logger.handlers if isinstance(h, logfile._MiraFileHandler)]
        assert len(mine) == 1
        mine[0].flush()
    text = path.read_text(encoding="utf-8")
    assert path == tmp_path / "b" / "logs" / "mira.log"
    assert "deneme kaydı" in text and "yakalanmamış hata" in text
    assert not first.exists() or "deneme kaydı" not in first.read_text(encoding="utf-8")
    _detach()


def _detach():
    for logger in (logging.getLogger("mira"), logging.getLogger("uvicorn.error")):
        for h in [h for h in logger.handlers if isinstance(h, logfile._MiraFileHandler)]:
            logger.removeHandler(h)
            h.close()


def test_web_crash_report_lands_in_log_file(tmp_path):
    from fastapi.testclient import TestClient
    from test_mira import _FakeOpenAI, _make_settings

    from mira.brain import MiraBrain
    from mira.memory import MemoryStore
    from mira.server import create_app

    cfg = _make_settings(tmp_path)
    app = create_app(settings=cfg, brain_override=MiraBrain(cfg, MemoryStore(cfg.db_path), client=_FakeOpenAI([])))
    try:
        with TestClient(app) as client:
            r = client.post("/api/client-error", json={"message": "x is undefined", "stack": "at Presence"})
            assert r.json()["ok"]
            assert client.post("/api/client-error", json={"message": "a" * 501}).status_code == 422
        text = (cfg.data_dir / "logs" / "mira.log").read_text(encoding="utf-8")
        assert "Arayüz hatası: x is undefined" in text
    finally:
        _detach()
