from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _backups_stay_in_tmp(tmp_path, monkeypatch):
    """Testler gerçek yedek klasörüne (OneDrive) asla yazmasın."""
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.delenv("BACKUP_INCLUDE_SECRETS", raising=False)
    monkeypatch.delenv("BACKUP_KEEP", raising=False)
    monkeypatch.setenv("BACKUP_MODE", "local")
