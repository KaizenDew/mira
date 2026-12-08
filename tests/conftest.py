from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _backups_stay_in_tmp(tmp_path, monkeypatch):
    """Testler gerçek yedek klasörüne (OneDrive) asla yazmasın."""
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.delenv("BACKUP_INCLUDE_SECRETS", raising=False)
    monkeypatch.delenv("BACKUP_KEEP", raising=False)
    monkeypatch.setenv("BACKUP_MODE", "local")


@pytest.fixture(autouse=True)
def _no_user_plugins_or_mcp(tmp_path, monkeypatch):
    """Testler kullanıcının kendi eklentilerini (eklentiler/*.py) ve MCP sunucularını (data/mcp.json) yüklemesin."""
    monkeypatch.setenv("EKLENTI_DIR", str(tmp_path / "eklentiler-yok"))
    monkeypatch.setenv("MCP_CONFIG", str(tmp_path / "mcp-yok.json"))


@pytest.fixture(autouse=True)
def _fresh_model_health():
    """Bir testte "dinlenmeye" alınan model sonraki testin sağlayıcı sırasını değiştirmesin."""
    from mira import model_health

    model_health.reset()
    yield
    model_health.reset()


@pytest.fixture(autouse=True)
def _no_real_live_reader(monkeypatch):
    """Ses yedeği testleri gerçek Gemini Live'a bağlanmasın (ağ yavaşsa test başına 30 sn bekliyordu).
    Live okuyucuyu deneyen testler speak_wav'ı kendisi değiştirir."""
    from mira import live_tts

    async def _offline(*_a, **_k):
        raise ConnectionError("testte ağ yok")

    monkeypatch.setattr(live_tts, "speak_wav", _offline)


@pytest.fixture(autouse=True)
def _no_real_update_check(monkeypatch):
    """Testler GitHub'a sürüm sormasın. Güncelleme testleri _fetch'i kendisi değiştirir."""
    from mira import pc_update

    def _offline():
        raise ConnectionError("testte ağ yok")

    monkeypatch.setattr(pc_update, "_fetch", _offline)
    monkeypatch.delenv("MIRA_UPDATE_CHECK", raising=False)
    pc_update.reset()
    yield
    pc_update.reset()
