from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from mira import brain, persona
from mira.memory import MemoryStore


@pytest.fixture
def persona_dir(tmp_path, monkeypatch):
    folder = tmp_path / "kisilikler"
    folder.mkdir()
    monkeypatch.setattr(persona, "PERSONA_DIR", folder)
    monkeypatch.setattr(persona, "_cache", {})
    monkeypatch.setattr(persona, "_warned", set())
    (folder / "deneme.toml").write_text(
        'time_aware = true\nprompt = """\nKişiliğin: deneme.\n"""\nlive_tone = "SES TONU: neşeli."\n',
        encoding="utf-8",
    )
    return folder


def test_persona_file_is_loaded(persona_dir):
    p = persona.load("Deneme")
    assert p.prompt == "Kişiliğin: deneme.\n"
    assert p.live_tone == "\nSES TONU: neşeli."
    assert p.time_aware is True


def test_normal_missing_or_bad_persona_adds_nothing(persona_dir):
    (persona_dir / "bozuk.toml").write_text("prompt = ", encoding="utf-8")
    for name in ("", "normal", "yok", "bozuk", "../deneme"):
        assert persona.load(name) == persona.NONE


def test_persona_file_change_is_picked_up(persona_dir):
    import os

    assert "deneme" in persona.load("deneme").prompt
    path = persona_dir / "deneme.toml"
    path.write_text('prompt = "Yeni hal."\n', encoding="utf-8")
    st = path.stat()
    os.utime(path, (st.st_atime, st.st_mtime + 5))
    assert persona.load("deneme").prompt == "Yeni hal.\n"


def test_gap_note_only_for_time_aware_persona(persona_dir, tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    b = SimpleNamespace(settings=SimpleNamespace(persona="deneme"), memory=mem)
    gap = brain.MiraBrain._gap_note
    assert "ilk" in gap(b)
    with mem._connect() as conn:
        old = (datetime.now() - timedelta(days=2)).isoformat(timespec="seconds")
        conn.execute("INSERT INTO messages (role, content, created_at) VALUES ('user', 'selam', ?)", (old,))
    assert "2 gün" in gap(b)
    mem.add_message("user", "naber")  # az önce yazılan mesaj sayılmaz, yine 2 gün
    assert "2 gün" in gap(b)
    b.settings.persona = "normal"
    assert gap(b) == ""


def test_gap_note_keeps_mood_mid_conversation(persona_dir, tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    b = SimpleNamespace(settings=SimpleNamespace(persona="deneme"), memory=mem)
    with mem._connect() as conn:
        recent = (datetime.now() - timedelta(minutes=10)).isoformat(timespec="seconds")
        conn.execute("INSERT INTO messages (role, content, created_at) VALUES ('assistant', 'küstüm', ?)", (recent,))
    assert "ruh halini" in brain.MiraBrain._gap_note(b)
