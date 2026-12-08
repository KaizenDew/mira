"""Anahtarların ve jetonların diskte DPAPI ile şifrelenmesi (mira/secret_store.py).

Yalnızca geçici dosyalar kullanılır; gerçek .env ve data/ klasörüne dokunulmaz.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from mira import providers, secret_store

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI yalnızca Windows'ta")
KEY = "sk-test-0123456789abcdef"


@pytest.fixture(autouse=True)
def _encryption_on(monkeypatch):
    monkeypatch.delenv("MIRA_ENCRYPT_SECRETS", raising=False)
    secret_store._warned.clear()
    yield
    secret_store._warned.clear()


@pytest.fixture
def no_dpapi(monkeypatch):
    def broken(data: bytes, encrypt: bool) -> bytes:
        raise OSError("DPAPI yok")

    monkeypatch.setattr(secret_store, "_dpapi", broken)


@windows_only
def test_roundtrip_and_blob_hides_the_value():
    enc = secret_store.protect(KEY)
    assert secret_store.is_protected(enc) and enc.startswith("dpapi:")
    assert KEY not in enc
    assert secret_store.unprotect(enc) == KEY
    assert secret_store.protect(enc) == enc  # iki kez şifrelenmez
    assert secret_store.unprotect(secret_store.protect("ğüşİöç")) == "ğüşİöç"


def test_plain_values_pass_through():
    assert secret_store.unprotect(KEY) == KEY
    assert secret_store.unprotect("") == ""
    assert not secret_store.is_protected(KEY)
    assert secret_store.protect("") == ""


def test_undecryptable_blob_gives_default_without_crashing(caplog):
    with caplog.at_level(logging.WARNING, logger="mira.secret_store"):
        assert secret_store.unprotect("dpapi:bozuk!!") == ""
        assert secret_store.unprotect("dpapi:QUJD", default="x") == "x"
    assert "çözülemedi" in caplog.text


def test_fallback_when_dpapi_unavailable_keeps_plain_and_warns_once(no_dpapi, caplog):
    with caplog.at_level(logging.WARNING, logger="mira.secret_store"):
        assert secret_store.protect(KEY) == KEY
        assert secret_store.protect(KEY) == KEY
    assert caplog.text.count("şifrelenemedi") == 1
    assert KEY not in caplog.text


def test_secret_names():
    for name in ("NVIDIA_API_KEY", "GEMINI_API_KEY", "ELEVENLABS_API_KEY", "MIRA_ACCESS_KEY", "CLOUDFLARE_TUNNEL_TOKEN",
                 "CF_ACCESS_CLIENT_SECRET", "GOOGLE_CLIENT_SECRET", "GITHUB_PERSONAL_ACCESS_TOKEN"):
        assert secret_store.is_secret_name(name), name
    for name in ("PORT", "NVIDIA_MODEL", "GOOGLE_CLIENT_ID", "CF_ACCESS_CLIENT_ID", "ELEVENLABS_VOICE_ID", "MAX_TOKENS"):
        assert not secret_store.is_secret_name(name), name


@windows_only
def test_env_value_for_file_encrypts_only_real_secrets(monkeypatch):
    assert secret_store.is_protected(secret_store.env_value_for_file("OPENAI_API_KEY", KEY))
    assert secret_store.env_value_for_file("PORT", "8765") == "8765"
    assert secret_store.env_value_for_file("NVIDIA_API_KEY", "") == ""
    assert secret_store.env_value_for_file("NVIDIA_API_KEY", "nvapi-BURAYA_ANAHTARINI_YAZ") == "nvapi-BURAYA_ANAHTARINI_YAZ"
    monkeypatch.setenv("MIRA_ENCRYPT_SECRETS", "0")
    assert secret_store.env_value_for_file("OPENAI_API_KEY", KEY) == KEY


@windows_only
def test_env_loading_decrypts_in_place(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", secret_store.protect(KEY))
    monkeypatch.setenv("PORT", "8765")
    monkeypatch.setenv("XAI_API_KEY", "dpapi:QUJD")  # başka bilgisayardan: boş sayılır
    done = secret_store.decrypt_environ()

    assert os.environ["OPENAI_API_KEY"] == KEY and "OPENAI_API_KEY" in done
    assert os.environ["XAI_API_KEY"] == "" and os.environ["PORT"] == "8765"
    assert providers.api_key("openai") == KEY
    openai = next(p for p in providers.describe()["providers"] if p["id"] == "openai")
    assert openai["key_hint"] == "…" + KEY[-4:]


@windows_only
def test_dotenv_file_with_blob_is_decrypted_like_config(tmp_path, monkeypatch):
    from dotenv import load_dotenv

    env = tmp_path / ".env"
    env.write_text(f"DEEPSEEK_API_KEY={secret_store.protect(KEY)}\n", encoding="utf-8")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    load_dotenv(env, override=False)
    secret_store.decrypt_environ()
    assert providers.api_key("deepseek") == KEY


@windows_only
def test_placeholder_detected_after_decryption(monkeypatch):
    # Biri yer tutucuyu elle şifrelemiş olsa bile çözülmüş değer üzerinde reddedilir; arayüz blob göstermez
    monkeypatch.setenv("GROQ_API_KEY", secret_store.protect("gsk_BURAYA_ANAHTARINI_YAZ"))
    secret_store.decrypt_environ()
    assert providers.api_key("groq") == ""
    groq = next(p for p in providers.describe()["providers"] if p["id"] == "groq")
    assert groq["key_hint"] == "" and not groq["configured"]


ENV_TEXT = """# Yorum satırı
NVIDIA_API_KEY=nvapi-BURAYA_ANAHTARINI_YAZ
OPENAI_API_KEY={key}
# ANTHROPIC_API_KEY=
GEMINI_API_KEY="{key}"
MIRA_ACCESS_KEY={key} # telefon
PORT=8765

TTS_VOICE=tr-TR-EmelNeural
GOOGLE_CLIENT_ID=abc.apps.googleusercontent.com
"""


@windows_only
def test_migration_encrypts_plain_secrets_and_keeps_the_rest(tmp_path):
    env = tmp_path / ".env"
    env.write_text(ENV_TEXT.format(key=KEY), encoding="utf-8")
    changed = secret_store.migrate_env_file(env)
    assert changed == ["OPENAI_API_KEY", "GEMINI_API_KEY", "MIRA_ACCESS_KEY"]
    text = env.read_text(encoding="utf-8")
    assert KEY not in text
    lines = text.splitlines()
    original = ENV_TEXT.format(key=KEY).splitlines()
    assert len(lines) == len(original)
    for old, new in zip(original, lines):
        name = old.split("=")[0]
        if name in changed:
            assert new.startswith(f"{name}=dpapi:")
            assert secret_store.unprotect(new.split("=", 1)[1]) == KEY
        else:
            assert new == old  # yorumlar, boş satır, yer tutucu ve diğer ayarlar aynen
    assert not list(tmp_path.glob(".env.*"))  # düz metin yedek ya da artık dosya bırakılmaz
    assert secret_store.migrate_env_file(env) == []  # ikinci kez bir şey yapmaz


def test_migration_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MIRA_ENCRYPT_SECRETS", "0")
    env = tmp_path / ".env"
    env.write_text(ENV_TEXT.format(key=KEY), encoding="utf-8")
    assert secret_store.migrate_env_file(env) == []
    assert env.read_text(encoding="utf-8") == ENV_TEXT.format(key=KEY)


def test_migration_without_dpapi_leaves_file_untouched(tmp_path, no_dpapi):
    env = tmp_path / ".env"
    env.write_text(ENV_TEXT.format(key=KEY), encoding="utf-8")
    assert secret_store.migrate_env_file(env) == []
    assert env.read_text(encoding="utf-8") == ENV_TEXT.format(key=KEY)


@windows_only
def test_settings_page_writer_encrypts_secret_values(tmp_path, monkeypatch):
    from mira import server

    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    env = tmp_path / ".env"
    env.write_text("# GEMINI_API_KEY=\nPORT=8765\n", encoding="utf-8")
    server._upsert_env_var("GEMINI_API_KEY", KEY)
    server._upsert_env_var("LOCAL_TTS_URL", "http://127.0.0.1:9000")
    text = env.read_text(encoding="utf-8")
    assert KEY not in text and "PORT=8765\n" in text and "LOCAL_TTS_URL=http://127.0.0.1:9000\n" in text
    value = text.splitlines()[0].split("=", 1)[1]
    assert secret_store.unprotect(value) == KEY


@windows_only
def test_wizard_env_file_encrypts_and_reads_back(tmp_path, monkeypatch):
    from mira import kurulum

    env_path = tmp_path / ".env"
    env_path.write_text("OPENAI_API_KEY=\nPORT=8765\n", encoding="utf-8")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env = kurulum.EnvFile(env_path)
    env.set("OPENAI_API_KEY", KEY)

    assert os.environ["OPENAI_API_KEY"] == KEY  # süreç içinde düz değer
    assert KEY not in env_path.read_text(encoding="utf-8")
    assert kurulum.EnvFile(env_path).get("OPENAI_API_KEY") == KEY
    env.set("OPENAI_API_KEY", "sk-YOUR_KEY")  # yer tutucu: get boş döner
    assert kurulum.EnvFile(env_path).get("OPENAI_API_KEY") == ""


def _settings(tmp_path: Path):
    from mira.config import load_settings

    return replace(load_settings(), data_dir=tmp_path / "data", google_client_id="id", google_client_secret="sec")


@windows_only
@pytest.mark.parametrize("module", ["google", "spotify"])
def test_token_file_roundtrip_is_encrypted(tmp_path, module):
    from mira.tools import google, spotify

    mod = {"google": google, "spotify": spotify}[module]
    cfg = _settings(tmp_path)
    token = {"refresh_token": "yenileme-gizli-123", "access_token": "erisim-gizli-456"}
    mod._save_token(cfg, token)
    raw = mod._token_path(cfg).read_text(encoding="utf-8")
    assert raw.startswith("dpapi:") and "gizli" not in raw
    assert mod._load_token(cfg) == token


@pytest.mark.parametrize("module", ["google", "spotify"])
def test_legacy_plain_token_file_is_still_read(tmp_path, module):
    from mira.tools import google, spotify

    mod = {"google": google, "spotify": spotify}[module]
    cfg = _settings(tmp_path)
    token = {"refresh_token": "eski-duz-jeton"}
    path = mod._token_path(cfg)
    path.write_text(json.dumps(token), encoding="utf-8")
    assert mod._load_token(cfg) == token
    if sys.platform == "win32":
        assert path.read_text(encoding="utf-8").startswith("dpapi:")  # okununca şifreli yeniden yazıldı
    assert mod._load_token(cfg) == token


def test_token_from_another_machine_means_not_connected(tmp_path):
    from mira.tools import google

    cfg = _settings(tmp_path)
    google._token_path(cfg).write_text("dpapi:QUJDRA==", encoding="utf-8")
    assert google._load_token(cfg) is None and not google.is_connected(cfg)


def test_token_written_plain_when_dpapi_unavailable(tmp_path, no_dpapi):
    from mira.tools import google

    cfg = _settings(tmp_path)
    google._save_token(cfg, {"refresh_token": "r"})
    assert json.loads(google._token_path(cfg).read_text(encoding="utf-8")) == {"refresh_token": "r"}
    assert google._load_token(cfg) == {"refresh_token": "r"}


@windows_only
def test_backup_with_secrets_contains_decrypted_tokens(tmp_path):
    """Yedek başka bilgisayarda geri yüklenince çalışsın: şifreli jeton yerine çözülmüş hali girer."""
    from mira import backup
    from mira.memory import MemoryStore
    from mira.tools import google

    cfg = _settings(tmp_path)
    MemoryStore(cfg.db_path)
    google._save_token(cfg, {"refresh_token": "gizli"})
    made = backup.create_backup(cfg, folder=tmp_path / "yedek", include_secrets=True)
    assert made["ok"] and "google_token.json" in made["files"]
    with zipfile.ZipFile(made["file"]) as zf:
        assert json.loads(zf.read("google_token.json")) == {"refresh_token": "gizli"}
    plain = backup.create_backup(cfg, folder=tmp_path / "yedek2", include_secrets=False)
    with zipfile.ZipFile(plain["file"]) as zf:
        assert "google_token.json" not in zf.namelist()
