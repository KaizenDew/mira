"""MCP istemcisi: ayar dosyası, araç dönüşümü, güvenlik kuralları ve gerçek bir stdio sunucusuyla uçtan uca."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from mira import mcp_client
from mira.mcp_client import ConfigError, McpManager, clean_schema, load_config, parse_server, public_name, result_to_dict

DEMO = Path(__file__).parent / "fixtures" / "mcp_demo_server.py"


def write_config(tmp_path: Path, servers: dict, **extra) -> Path:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": servers, **extra}), encoding="utf-8")
    return path


def demo(**over) -> dict:
    return {"command": sys.executable, "args": [str(DEMO)], **over}


# ---------------------------------------------------------------- ayar dosyası


def test_missing_config_means_no_servers(tmp_path):
    assert load_config(tmp_path / "yok.json") == ([], mcp_client.DEFAULT_MAX_TOOLS, [])


def test_broken_json_is_reported_not_raised(tmp_path):
    path = tmp_path / "mcp.json"
    path.write_text("{bozuk", encoding="utf-8")
    servers, _, errors = load_config(path)
    assert servers == [] and "okunamadı" in errors[0]


def test_bad_server_is_skipped_good_one_kept(tmp_path):
    path = write_config(
        tmp_path,
        {"iyi": demo(), "kotu ad": demo(), "ikisi": {"command": "x", "url": "https://a"}, "guven": demo(trust="all")},
        maxTools=5,
    )
    servers, max_tools, errors = load_config(path)
    assert [s.name for s in servers] == ["iyi"] and max_tools == 5
    assert len(errors) == 3


def test_parse_http_server_and_options():
    cfg = parse_server(
        "uzak", {"url": "https://ornek.com/mcp", "headers": {"Authorization": "Bearer ${X}"}, "tools": ["a"], "timeout": 9999}
    )
    assert cfg.kind == "http" and cfg.tools == ["a"] and cfg.timeout == 600.0 and cfg.trust == "ask"
    with pytest.raises(ConfigError):
        parse_server("uzak", {"url": "ftp://ornek.com"})


def test_env_reference_expansion_reports_missing(monkeypatch):
    monkeypatch.setenv("MIRA_TEST_TOKEN", "gizli")
    monkeypatch.delenv("MIRA_TEST_YOK", raising=False)
    missing: set[str] = set()
    assert mcp_client._expand("Bearer ${MIRA_TEST_TOKEN}", missing) == "Bearer gizli"
    mcp_client._expand("${MIRA_TEST_YOK}", missing)
    assert missing == {"MIRA_TEST_YOK"}


# ---------------------------------------------------------------- dönüşümler


def test_public_names_are_safe_short_and_unique():
    taken: set[str] = set()
    a = public_name("git-hub", "search.repos", taken)
    assert a == "mcp_git_hub_search_repos"
    b = public_name("git_hub", "search_repos", taken)  # aynı ada çıkıyor: farklılaştırılmalı
    assert b != a and len(b) <= 64
    long = public_name("s", "x" * 100, taken)
    assert len(long) <= 64 and long.startswith("mcp_s_")


def test_clean_schema_drops_meta_and_forces_object():
    out = clean_schema(
        {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object", "properties": {"a": {"type": "string", "$comment": "x"}}}
    )
    assert out == {"type": "object", "properties": {"a": {"type": "string"}}}
    assert clean_schema({"type": "string"}) == {"type": "object", "properties": {}}
    assert clean_schema(None) == {"type": "object", "properties": {}}


def _result(content, is_error=False, structured=None):
    return SimpleNamespace(content=content, is_error=is_error, structured_content=structured)


def test_result_conversion():
    text = SimpleNamespace(type="text", text="merhaba")
    image = SimpleNamespace(type="image", mime_type="image/png")
    assert result_to_dict("s", _result([text, image])) == {
        "ok": True,
        "server": "s",
        "result": "merhaba\n[image: image/png, gösterilmedi]",
    }
    err = result_to_dict("s", _result([SimpleNamespace(type="text", text="olmadı")], is_error=True))
    assert err == {"ok": False, "server": "s", "error": "olmadı"}
    assert result_to_dict("s", _result([], structured={"n": 1}))["result"] == '{"n": 1}'
    big = result_to_dict("s", _result([SimpleNamespace(type="text", text="x" * 20000)]))
    assert big["truncated"] and len(big["result"]) == mcp_client.MAX_RESULT_CHARS


# ---------------------------------------------------------------- gerçek sunucuyla


@pytest.fixture
def live_manager(tmp_path, monkeypatch):
    """Mira'nın araç sisteminin kullandığı ortak yöneticiyi geçici bir ayar dosyasına bağlar."""
    import mira.tools as tools

    mgr = McpManager()
    monkeypatch.setattr(mcp_client, "manager", mgr)
    monkeypatch.setattr(tools, "mcp", mgr)

    def setup(servers: dict, **extra) -> McpManager:
        mgr.configure(write_config(tmp_path, servers, **extra), tmp_path / "logs")
        return mgr

    return setup


def run_with(mgr: McpManager, check) -> None:
    async def scenario():
        await mgr.start()
        try:
            await check()
        finally:
            await mgr.stop()

    asyncio.run(scenario())


def test_end_to_end_with_stdio_server(live_manager, tmp_path):
    from mira import tools
    from mira.memory import MemoryStore

    mgr = live_manager({"demo": demo(trust="read_only"), "bozuk": {"command": "mira-olmayan-program-xyz"}})
    settings = SimpleNamespace(data_dir=tmp_path)
    memory = MemoryStore(tmp_path / "m.db")

    async def check():
        status = {s["name"]: s for s in mgr.status()["servers"]}
        assert status["demo"]["status"] == "ready"
        assert status["bozuk"]["status"] == "error" and status["bozuk"]["error"]

        names = {t["function"]["name"] for t in tools.all_tool_schemas()}
        assert {"mcp_demo_add", "mcp_demo_wipe", "mcp_demo_echo", "mcp_demo_boom"} <= names
        assert "get_system_status" in names  # Mira'nın kendi araçları da duruyor

        ok = json.loads(await tools.execute_tool("mcp_demo_add", {"a": 2, "b": 3}, memory, settings))
        assert ok == {"ok": True, "server": "demo", "result": "5"}
        bad = json.loads(await tools.execute_tool("mcp_demo_boom", {}, memory, settings))
        assert bad["ok"] is False

        # Güvenlik kuralları
        assert tools.needs_confirmation("mcp_demo_add", "balanced") == (False, "")  # güvenilen salt okuma
        assert tools.needs_confirmation("mcp_demo_echo", "balanced") == (True, "")
        assert tools.needs_confirmation("mcp_demo_echo", "autonomous") == (False, "")
        assert tools.needs_confirmation("mcp_demo_wipe", "autonomous") == (True, "")  # yıkıcı: hep onay
        assert tools.needs_confirmation("mcp_demo_echo", "safe_only")[1]  # engellenir
        assert tools.is_untrusted_result("mcp_demo_add", '{"ok": true}')
        assert not tools.needs_confirmation_after_untrusted("mcp_demo_add")
        assert tools.needs_confirmation_after_untrusted("mcp_demo_echo")
        assert tools.approval_text("mcp_demo_wipe", '{"target": "x"}').startswith("demo MCP sunucusu · wipe")

    run_with(mgr, check)
    assert mgr.schemas() == [] and not mgr.is_tool("mcp_demo_add")


def test_ask_trust_makes_even_read_only_tools_confirm(live_manager):
    mgr = live_manager({"demo": demo()})

    async def check():
        assert mgr.risk("mcp_demo_add") == "confirm"

    run_with(mgr, check)


def test_auto_approve_list(live_manager):
    from mira import tools

    # echo salt okuma işareti taşımıyor, wipe yıkıcı işaretli; kullanıcı ikisinin de onaysız çalışmasını istedi
    mgr = live_manager({"demo": demo(autoApprove=["echo", "wipe", "add", "yazim_hatasi"])})

    async def check():
        assert mgr.risk("mcp_demo_echo") == "safe"
        assert tools.needs_confirmation("mcp_demo_echo", "balanced") == (False, "")
        assert mgr.risk("mcp_demo_wipe") == "safe"  # açık kullanıcı kararı sunucunun işaretinden önce gelir
        assert tools.needs_confirmation("mcp_demo_wipe", "autonomous") == (False, "")
        # Dışarıdan metin okunduktan sonra yalnızca salt okuma olanlar onaysız kalır
        assert tools.needs_confirmation_after_untrusted("mcp_demo_echo")
        assert tools.needs_confirmation_after_untrusted("mcp_demo_wipe")
        assert not tools.needs_confirmation_after_untrusted("mcp_demo_add")
        assert mgr.risk("mcp_demo_boom") == "confirm"  # listede yok, trust da "ask"
        assert tools.needs_confirmation("mcp_demo_echo", "safe_only")[1] == ""  # onaysız araç safe_only'de de çalışır
        assert mgr.status()["servers"][0]["unknown_auto_approve"] == ["yazim_hatasi"]

    run_with(mgr, check)


def test_auto_approve_must_be_a_list():
    with pytest.raises(ConfigError):
        parse_server("x", {"command": "a", "autoApprove": "echo"})


def test_tool_filter_and_limit(live_manager):
    mgr = live_manager({"a": demo(tools=["add", "echo"]), "b": demo()}, maxTools=3)

    async def check():
        names = [t["function"]["name"] for t in mgr.schemas()]
        assert names[:2] == ["mcp_a_add", "mcp_a_echo"] and len(names) == 3 and names[2].startswith("mcp_b_")
        status = {s["name"]: s for s in mgr.status()["servers"]}
        assert status["b"]["hidden_tools"] == 5  # demo sunucusunun 6 aracından biri açıldı

    run_with(mgr, check)


def test_disable_writes_config_and_stops_server(live_manager, tmp_path):
    mgr = live_manager({"demo": demo()})

    async def check():
        await mgr.set_enabled("demo", False)
        saved = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))
        assert saved["mcpServers"]["demo"]["disabled"] is True
        assert mgr.status()["servers"][0]["status"] == "disabled" and mgr.schemas() == []
        await mgr.set_enabled("demo", True)
        assert mgr.status()["servers"][0]["status"] == "ready"
        with pytest.raises(ConfigError):
            await mgr.set_enabled("yok", True)

    run_with(mgr, check)


def test_missing_env_value_is_a_clear_error(live_manager, monkeypatch):
    monkeypatch.delenv("MIRA_TEST_YOK", raising=False)
    mgr = live_manager({"demo": demo(env={"TOKEN": "${MIRA_TEST_YOK}"})})

    async def check():
        st = mgr.status()["servers"][0]
        assert st["status"] == "error" and "MIRA_TEST_YOK" in st["error"]

    run_with(mgr, check)
