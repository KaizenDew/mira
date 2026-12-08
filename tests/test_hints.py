"""Yavaş model uyarısı ve bilgisayar uygulamasının güncelleme denetimi."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from mira import model_speed, pc_update
from mira.memory import MemoryStore
from mira.server import create_app
from tests.test_mira import _make_settings


def _rows(n: int, ft_ms: int | None, ok: bool = True) -> list[dict]:
    return [{"ok": ok, "first_token_ms": ft_ms, "duration_ms": (ft_ms or 0) + 500} for _ in range(n)]


# ---- Yavaş model ----

def test_summary_median_and_fail_rate():
    s = model_speed.summarize(_rows(3, 30_000) + _rows(2, 2_000) + _rows(1, None, ok=False))
    assert s["calls"] == 6 and s["fail_rate"] == pytest.approx(0.17)
    assert s["median_first_token_ms"] == 30_000


def test_too_few_samples_is_never_slow():
    assert not model_speed.is_slow(model_speed.summarize(_rows(3, 60_000)))


def test_slow_by_first_token_or_failures():
    assert model_speed.is_slow(model_speed.summarize(_rows(4, 16_000)))
    assert not model_speed.is_slow(model_speed.summarize(_rows(4, 14_000)))
    # 10 çağrının 3'ü hatalı: hızlı olsa da uyarılır
    assert model_speed.is_slow(model_speed.summarize(_rows(7, 1_000) + _rows(3, None, ok=False)))
    assert not model_speed.is_slow(model_speed.summarize(_rows(8, 1_000) + _rows(2, None, ok=False)))


def _store(path, data: dict[str, list[dict]]) -> MemoryStore:
    store = MemoryStore(path / "m.db")
    for model, rows in data.items():
        for r in rows:
            store.record_model_call(model, r["ok"], r["duration_ms"], r["first_token_ms"])
    return store


CANDS = [("nvidia", "NVIDIA NIM (ücretsiz)", "kimi"), ("gemini", "Google Gemini", "flash"), ("groq", "Groq", "llama")]


def test_hint_names_clearly_faster_configured_model(tmp_path):
    store = _store(tmp_path, {"kimi": _rows(5, 32_000), "flash": _rows(4, 3_000), "llama": _rows(4, 1_500)})
    hint = model_speed.slow_model_hint(store, CANDS)
    assert hint["model"] == "kimi" and hint["median_first_token_s"] == 32
    assert hint["faster"]["model"] == "llama" and hint["faster"]["provider"] == "Groq"


def test_hint_without_clear_alternative(tmp_path):
    # flash çok az ölçülmüş, llama da yavaş: öneri yok, uyarı yine var
    store = _store(tmp_path, {"kimi": _rows(5, 32_000), "flash": _rows(2, 1_000), "llama": _rows(4, 20_000)})
    hint = model_speed.slow_model_hint(store, CANDS)
    assert hint is not None and hint["faster"] is None


def test_fast_model_gives_no_hint(tmp_path):
    assert model_speed.slow_model_hint(_store(tmp_path, {"kimi": _rows(6, 4_000)}), CANDS) is None
    assert model_speed.slow_model_hint(_store(tmp_path, {}), []) is None


def test_only_recent_calls_count(tmp_path):
    store = _store(tmp_path, {"kimi": _rows(10, 40_000)})
    for _ in range(10):  # son 10 çağrı hızlı: eskiler hesaba girmez
        store.record_model_call("kimi", True, 1500, 1000)
    assert model_speed.slow_model_hint(store, CANDS) is None
    with store._connect() as conn:
        conn.execute("UPDATE model_stats SET at = '2000-01-01T00:00:00'")
    for _ in range(4):
        store.record_model_call("kimi", True, 1500, 1000)
    store.record_model_call("kimi", True, 50_000, 45_000)
    assert model_speed.slow_model_hint(store, CANDS) is None  # 24 saatten eskiler sayılmaz


# ---- Sürüm karşılaştırma ----

@pytest.mark.parametrize(
    "older,newer",
    [
        ("0.9.0-beta", "0.9.0"),
        ("0.9.0", "0.9.1-beta"),
        ("v0.9.0-beta", "v0.9.0-beta.2"),
        ("0.9.0-beta", "0.10.0"),
        ("0.9.0-alpha", "0.9.0-rc1"),
    ],
)
def test_version_order(older, newer):
    assert pc_update.is_newer(newer, older)
    assert not pc_update.is_newer(older, newer)


def test_same_version_is_not_newer():
    assert not pc_update.is_newer("v0.9.0-beta", "0.9.0-beta")


def test_simple_parser_matches_expected_order():
    p = pc_update._parse_simple
    assert p("0.9.0-beta") < p("0.9.0") < p("0.9.1-beta") < p("1.0")
    assert p("0.9.0-beta") == p("0.9.0.beta")


def test_newest_release_skips_drafts():
    rels = [
        {"tag_name": "v0.9.0-beta", "draft": False},
        {"tag_name": "v1.0.0", "draft": True},
        {"tag_name": "v0.9.1-beta", "draft": False, "prerelease": True},
    ]
    assert pc_update.newest_release(rels)["tag_name"] == "v0.9.1-beta"


# ---- Denetim, önbellek, kapatma ----

RELEASES = [{"tag_name": "v0.9.1", "draft": False, "html_url": "https://github.com/KaizenDew/mira/releases/tag/v0.9.1"}]


def _counting_fetch(monkeypatch, result=RELEASES):
    calls = []

    def fake():
        calls.append(1)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(pc_update, "_fetch", fake)
    return calls


def test_update_found_and_cached_for_12_hours(tmp_path, monkeypatch):
    calls = _counting_fetch(monkeypatch)
    st = pc_update.status(tmp_path, now=1000.0, current="0.9.0-beta")
    assert st["available"] and st["latest"] == "0.9.1" and st["url"].endswith("v0.9.1")
    pc_update.status(tmp_path, now=1000.0 + 3600, current="0.9.0-beta")
    assert len(calls) == 1
    # Yeniden başlatma: bellek boş, dosyadan okunur, yine sorulmaz
    pc_update.reset()
    assert pc_update.status(tmp_path, now=1000.0 + 7200, current="0.9.0-beta")["available"]
    assert len(calls) == 1
    assert json.loads((tmp_path / "update_check.json").read_text(encoding="utf-8"))["latest"]["tag"] == "v0.9.1"
    pc_update.status(tmp_path, now=1000.0 + 13 * 3600, current="0.9.0-beta")
    assert len(calls) == 2


def test_network_failure_is_silent_and_not_retried_at_once(tmp_path, monkeypatch):
    calls = _counting_fetch(monkeypatch, ConnectionError("yok"))
    assert pc_update.status(tmp_path, now=5000.0, current="0.9.0-beta") == {"available": False, "current": "0.9.0-beta"}
    pc_update.status(tmp_path, now=5100.0, current="0.9.0-beta")
    assert len(calls) == 1


def test_failure_keeps_last_known_result(tmp_path, monkeypatch):
    _counting_fetch(monkeypatch)
    pc_update.status(tmp_path, now=0.0, current="0.9.0-beta")
    _counting_fetch(monkeypatch, TimeoutError())
    assert pc_update.status(tmp_path, now=13 * 3600.0, current="0.9.0-beta")["latest"] == "0.9.1"


def test_current_or_older_release_is_not_offered(tmp_path, monkeypatch):
    _counting_fetch(monkeypatch, [{"tag_name": "v0.9.0-beta", "draft": False}])
    assert pc_update.status(tmp_path, now=0.0, current="0.9.0-beta")["available"] is False


def test_env_switch_turns_check_off(tmp_path, monkeypatch):
    calls = _counting_fetch(monkeypatch)
    monkeypatch.setenv("MIRA_UPDATE_CHECK", "0")
    st = pc_update.status(tmp_path, now=0.0)
    assert st["available"] is False and st.get("disabled") and calls == []


def test_conftest_keeps_tests_offline(tmp_path):
    # Autouse fixture _fetch'i ağsız sürümle değiştirir: gerçek GitHub'a gidilmez
    assert pc_update.status(tmp_path)["available"] is False


def test_hints_endpoint(tmp_path, monkeypatch):
    _counting_fetch(monkeypatch)
    client = TestClient(create_app(settings=_make_settings(tmp_path)))
    data = client.get("/api/hints").json()
    assert data["slow_model"] is None
    assert set(data["update"]) >= {"available", "current"}
