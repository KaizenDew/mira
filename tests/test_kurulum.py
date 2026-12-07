"""Kolay kurulum sihirbazı: .env düzenleme ve yazılan cevaplarla uçtan uca akış."""

from __future__ import annotations

import os

import pytest

from mira import kurulum

EXAMPLE = """# Yapay zekâ
NVIDIA_API_KEY=nvapi-BURAYA_ANAHTARINI_YAZ
# AI_PROVIDER=nvidia            # açıklama
# ANTHROPIC_API_KEY=
TTS_VOICE=tr-TR-EmelNeural
DEFAULT_CITY=Istanbul
"""

KEY = "sk-ant-gizli-deneme-anahtari-123456"


@pytest.fixture
def env_path(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", dict(os.environ))  # sihirbaz ortama yazar: testten taşmasın
    for k in list(os.environ):
        if k.endswith("_API_KEY") or k.startswith(("AI_", "OLLAMA_", "MIRA_", "LAN_", "BACKUP_", "GOOGLE_", "SPOTIFY_")):
            del os.environ[k]
    (tmp_path / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    monkeypatch.setattr(kurulum, "_startup_link", lambda: None)
    monkeypatch.setattr(kurulum, "_cloud_folders", lambda: [])
    monkeypatch.setattr(kurulum, "_open_url", lambda url: None)
    return tmp_path / ".env"


def _script(monkeypatch, answers: list[str]):
    """Sırayla cevap verir; ekrana kullanıcı yazmış gibi basar (gizli olanlar hariç)."""
    queue = list(answers)

    def typed(prompt: str) -> str:
        if not queue:
            raise AssertionError(f"Beklenmeyen soru: {prompt!r}")
        answer = queue.pop(0)
        print(prompt + answer)
        return answer

    def hidden(prompt: str) -> str:
        print(prompt)
        return queue.pop(0)

    monkeypatch.setattr(kurulum, "_input", typed)
    monkeypatch.setattr(kurulum, "_secret", hidden)
    return queue


def test_env_file_replaces_commented_lines_and_keeps_the_rest(env_path):
    env = kurulum.EnvFile(env_path)  # .env yoksa örnekten kopyalanır
    assert env.get("NVIDIA_API_KEY") == ""  # yer tutucu sayılmaz
    assert env.get("AI_PROVIDER") == ""  # yorum satırı sayılmaz
    env.set("AI_PROVIDER", "anthropic")
    env.set("YENI_AYAR", "1")
    text = env_path.read_text(encoding="utf-8")
    assert "AI_PROVIDER=anthropic\n" in text and "# AI_PROVIDER" not in text
    assert text.count("AI_PROVIDER") == 1 and text.endswith("YENI_AYAR=1\n")
    assert "# Yapay zekâ" in text and "TTS_VOICE=tr-TR-EmelNeural" in text
    with pytest.raises(ValueError):
        env.set("X", "a\nB=2")


def test_full_wizard_saves_answers_and_never_prints_keys(env_path, monkeypatch, capsys):
    monkeypatch.setattr(kurulum, "_test_provider", lambda pid: {"ok": True, "model": "claude-sonnet-5-5"})
    _script(monkeypatch, [
        "",               # hoş geldin: başla
        "3", "", KEY, "",  # Claude, sayfayı aç (Enter = evet), anahtar, yedek ekleme: hayır
        "",               # devam
        "2", "",          # ses: Ahmet, Gemini: hayır
        "",
        "Ankara",         # şehir
        "",
        "",               # Google: hayır
        "",
        "",               # Spotify: atla
        "",
        "e",              # telefon: evet
        "",
        "1",              # yedek: bu bilgisayar
        "",
        "",               # açılışta başlatma: kapalı kalsın
        "",
    ])
    assert kurulum.run(env_path) == 0
    env = kurulum.EnvFile(env_path)
    assert env.get("ANTHROPIC_API_KEY") == KEY and env.get("AI_PROVIDER") == "anthropic"
    assert env.get("TTS_VOICE") == "tr-TR-AhmetNeural" and env.get("DEFAULT_CITY") == "Ankara"
    assert len(env.get("MIRA_ACCESS_KEY")) >= 24 and env.get("LAN_HTTPS_PORT") == "8766"
    assert env.get("BACKUP_MODE") == "local" and env.get("GOOGLE_CLIENT_ID") == ""
    shown = capsys.readouterr().out
    assert KEY not in shown and env.get("MIRA_ACCESS_KEY") not in shown
    assert "Google hesabı (isteğe bağlı): atlandı" in shown and "Yapay zekâ: Anthropic Claude" in shown


def test_failed_key_is_not_saved_unless_user_insists(env_path, monkeypatch, capsys):
    monkeypatch.setattr(kurulum, "_test_provider", lambda pid: {"ok": False, "message": "Anahtar kabul edilmedi."})
    _script(monkeypatch, ["4", "h", "yanlis-anahtar-123", "", ""])  # OpenAI, yanlış anahtar, vazgeç, yedek: hayır
    assert kurulum.run(env_path, only="yapay-zeka") == 0
    assert kurulum.EnvFile(env_path).get("OPENAI_API_KEY") == ""
    assert "Anahtar kabul edilmedi." in capsys.readouterr().out

    _script(monkeypatch, ["4", "h", "yanlis-anahtar-123", "2", ""])  # bu kez "yine de kaydet"
    assert kurulum.run(env_path, only="yapay-zeka") == 0
    assert kurulum.EnvFile(env_path).get("OPENAI_API_KEY") == "yanlis-anahtar-123"


def test_skipping_everything_changes_nothing_important(env_path, monkeypatch):
    before = None
    _script(monkeypatch, [""] + [""] * 30)
    kurulum.EnvFile(env_path)
    before = env_path.read_text(encoding="utf-8")
    monkeypatch.setattr(kurulum, "_test_provider", lambda pid: pytest.fail("denenmemeli"))
    assert kurulum.run(env_path) == 0
    assert env_path.read_text(encoding="utf-8") == before


def test_quitting_at_welcome_and_ctrl_c_are_graceful(env_path, monkeypatch, capsys):
    _script(monkeypatch, ["q"])
    assert kurulum.run(env_path) == 0

    def interrupt(prompt):
        raise KeyboardInterrupt

    monkeypatch.setattr(kurulum, "_input", interrupt)
    assert kurulum.run(env_path, only="sehir") == 1
    assert "yarıda bırakıldı" in capsys.readouterr().out


def test_friendly_provider_errors():
    from mira.providers import explain_error

    assert "kabul edilmedi" in explain_error("openai", 401, "AuthenticationError: invalid api key")
    assert "kotası" in explain_error("gemini", 429, "RateLimitError")
    assert "Ollama'ya ulaşılamadı" in explain_error("ollama", None, "APIConnectionError: Connection error.")
    assert "İnternet" in explain_error("anthropic", None, "APIConnectionError: Connection error.")


def test_standalone_run_offers_to_restart_mira(env_path, monkeypatch, capsys):
    started = []
    monkeypatch.setattr(kurulum, "_mira_running", lambda port=8765: True)
    monkeypatch.setattr(kurulum, "_start_mira", lambda: started.append(1) or True)
    _script(monkeypatch, ["Izmir", ""])  # şehir, yeniden başlat: Enter = evet
    assert kurulum.run(env_path, only="sehir", offer_restart=True) == 0
    assert started == [1] and "yeniden başlatayım" in capsys.readouterr().out
