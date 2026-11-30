"""Eklentilerin ve MCP'nin kötü durumlarda Mira'yı bozmaması: donan, kapatmaya çalışan, yanlış türde bilgi
alan, bozuk yazılmış eklentiler; çöken, donan ya da yanlış ayarlanmış MCP sunucuları."""

from __future__ import annotations

import asyncio
import json
import sys
import textwrap
import time
from pathlib import Path

import pytest

from mira import eklenti, mcp_client
from mira.eklenti import ArgError, EklentiYoneticisi, safe_name
from mira.mcp_client import McpManager, load_config

DEMO = Path(__file__).parent / "fixtures" / "mcp_demo_server.py"


def write(folder: Path, name: str, code: str | bytes) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    if isinstance(code, bytes):
        path.write_bytes(code)
    else:
        path.write_text(textwrap.dedent(code), encoding="utf-8")


def loaded(tmp_path: Path, files: dict[str, str | bytes]) -> EklentiYoneticisi:
    folder = tmp_path / "eklentiler"
    for name, code in files.items():
        write(folder, name, code)
    mgr = EklentiYoneticisi(folder)
    mgr.load()
    return mgr


def errors(mgr: EklentiYoneticisi) -> dict[str, str]:
    return {p["name"]: p["error"] for p in mgr.status()["plugins"]}


# ---------------------------------------------------------------- yükleme hataları anlaşılır olmalı


def test_load_errors_explain_what_to_do(tmp_path):
    mgr = loaded(
        tmp_path,
        {
            "sozdizimi.py": 'from mira.eklenti import arac\n\n@arac("x")\ndef f():\n    if True\n        return 1\n',
            "paket.py": "import olmayan_paket_xyz\n",
            "ansi.py": 'from mira.eklenti import arac\n# şğı\n@arac("x")\ndef f() -> str:\n    return "\xe7"\n'.encode("cp1254"),
            "parantez.py": "from mira.eklenti import arac\n\n@arac\ndef f():\n    return 1\n",
            "cikis.py": "import sys\nsys.exit(0)\n",
        },
    )
    err = errors(mgr)
    assert err["sozdizimi"] == "Yazım hatası (satır 5): expected ':'"
    assert "pip install olmayan_paket_xyz" in err["paket"]
    assert "UTF-8" in err["ansi"]
    assert '@arac("' in err["parantez"] and "parantez" in err["parantez"]
    assert "sys.exit" in err["cikis"]
    assert mgr.schemas() == []


def test_turkish_names_become_readable():
    assert safe_name("şarkı_çal") == "sarki_cal"
    assert safe_name("Gün Işığı") == "Gun_Isigi"


def test_turkish_function_and_file_names(tmp_path):
    mgr = loaded(tmp_path, {"müzik.py": 'from mira.eklenti import arac\n\n@arac("x", onay=False)\ndef şarkı_çal() -> str:\n    return "çalıyor"\n'})
    assert mgr.is_tool("ek_sarki_cal")
    assert asyncio.run(mgr.call("ek_sarki_cal", {})) == {"ok": True, "result": "çalıyor"}


def test_tool_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(eklenti, "MAX_TOOLS", 2)
    code = "from mira.eklenti import arac\n" + "".join(f'\n@arac("x")\ndef a{i}() -> str:\n    return "x"\n' for i in range(4))
    mgr = loaded(tmp_path, {"cok.py": code})
    assert len(mgr.schemas()) == 2 and "2 araç kapalı" in mgr.status()["notice"]
    assert [t["active"] for t in mgr.status()["plugins"][0]["tools"]] == [True, True, False, False]


def test_reload_calls_kapat_of_old_plugin(tmp_path):
    marker = tmp_path / "kapandi.txt"
    code = f'from mira.eklenti import arac\n\n@arac("x")\ndef f() -> str:\n    return "x"\n\ndef kapat():\n    open({str(marker)!r}, "a").write("1")\n'
    mgr = loaded(tmp_path, {"z.py": code})
    mgr.load()  # yeniden yükleme eskisini kapatır
    assert marker.read_text() == "1"
    mgr.close()
    assert marker.read_text() == "11"


def test_concurrent_loads_do_not_mix(tmp_path):
    files = {f"e{i}.py": f'from mira.eklenti import arac\n\n@arac("x")\ndef f{i}() -> str:\n    return "x"\n' for i in range(5)}
    mgr = loaded(tmp_path, files)

    async def many():
        await asyncio.gather(*(mgr.load_async() for _ in range(4)))

    asyncio.run(many())
    assert sorted(s["function"]["name"] for s in mgr.schemas()) == [f"ek_f{i}" for i in range(5)]


# ---------------------------------------------------------------- çalışırken Mira'yı bozmamalı

BAD = """
import asyncio, sys, time
from mira.eklenti import arac

@arac("donar", onay=False, zaman_asimi=1)
def donar() -> str:
    time.sleep(5)

@arac("async ama kilitler", onay=False, zaman_asimi=1)
async def kilitler() -> str:
    time.sleep(2)
    return "bitti"

@arac("async düzgün", onay=False)
async def duzgun() -> str:
    await asyncio.sleep(0.01)
    return "tamam"

@arac("kapatmaya çalışır", onay=False)
def cikis() -> str:
    sys.exit(1)

@arac("türler", onay=False)
def turler(n: int, oran: float = 1.0, acik: bool = False, liste: list[int] | None = None, mod: str = "a") -> dict:
    return {"n": n, "oran": oran, "acik": acik, "liste": liste, "mod": mod}
"""


def test_sys_exit_is_contained(tmp_path):
    mgr = loaded(tmp_path, {"kotu.py": BAD})
    res = asyncio.run(mgr.call("ek_cikis", {}))
    assert res["ok"] is False and "sys.exit" in res["error"]


def test_blocking_async_plugin_does_not_freeze_mira(tmp_path):
    mgr = loaded(tmp_path, {"kotu.py": BAD})

    async def scenario():
        ticks: list[float] = []

        async def ticker():
            for _ in range(15):
                ticks.append(time.perf_counter())
                await asyncio.sleep(0.05)

        task = asyncio.create_task(ticker())
        await asyncio.sleep(0.07)
        res = await mgr.call("ek_kilitler", {})
        await task
        assert res["ok"] is False and "1 saniyede" in res["error"]
        assert max(b - a for a, b in zip(ticks, ticks[1:])) < 0.5  # Mira'nın döngüsü hiç durmadı
        assert await mgr.call("ek_duzgun", {}) == {"ok": True, "result": "tamam"}

    asyncio.run(scenario())


def test_hung_tool_only_blocks_itself(tmp_path):
    mgr = loaded(tmp_path, {"kotu.py": BAD})

    async def scenario():
        results = await asyncio.gather(*(mgr.call("ek_donar", {}) for _ in range(6)))
        assert all(r["ok"] is False for r in results)
        assert any("meşgul" in r["error"] for r in results)  # araç başına sınır
        assert (await mgr.call("ek_turler", {"n": 1}))["ok"]  # diğer araçlar çalışmaya devam eder
        t = time.perf_counter()
        await asyncio.to_thread(lambda: None)  # Mira'nın ortak iş havuzu dolmadı
        assert time.perf_counter() - t < 1

    asyncio.run(scenario())


def test_argument_conversion(tmp_path):
    mgr = loaded(tmp_path, {"kotu.py": BAD})
    res = asyncio.run(mgr.call("ek_turler", {"n": "3", "oran": "0,5", "acik": "evet", "liste": "1, 2", "mod": 7}))
    assert res == {"n": 3, "oran": 0.5, "acik": True, "liste": [1, 2], "mod": "7", "ok": True}
    assert asyncio.run(mgr.call("ek_turler", {"n": 2.0, "liste": "[4, 5]"}))["liste"] == [4, 5]
    for bad, word in [({"n": "iki"}, "tam sayı"), ({"n": 1.5}, "tam sayı"), ({"n": 1, "acik": "belki"}, "evet/hayır"), ({}, "Eksik bilgi: n"), ({"n": None}, "Eksik")]:
        res = asyncio.run(mgr.call("ek_turler", bad))
        assert res["ok"] is False and word in res["error"], bad


def test_literal_values_are_enforced(tmp_path):
    mgr = loaded(tmp_path, {"l.py": 'from typing import Literal\nfrom mira.eklenti import arac\n\n@arac("x", onay=False)\ndef renk(r: Literal["kırmızı", "mavi"]) -> str:\n    return r\n'})
    assert asyncio.run(mgr.call("ek_renk", {"r": "mavi"}))["result"] == "mavi"
    res = asyncio.run(mgr.call("ek_renk", {"r": "yeşil"}))
    assert res["ok"] is False and "kırmızı, mavi" in res["error"]
    with pytest.raises(ArgError):
        eklenti._coerce("x", "a", {"type": "integer"})


def test_kwargs_plugins_receive_extra_args(tmp_path):
    mgr = loaded(tmp_path, {"k.py": 'from mira.eklenti import arac\n\n@arac("x", onay=False)\ndef her_sey(**kw) -> dict:\n    return {"aldim": kw}\n'})
    assert asyncio.run(mgr.call("ek_her_sey", {"a": 1}))["aldim"] == {"a": 1}


def test_odd_return_values_are_serializable(tmp_path):
    code = 'import datetime\nfrom mira.eklenti import arac\n\n@arac("x", onay=False)\ndef garip() -> dict:\n    return {1: {"a", "b"}, "zaman": datetime.date(2026, 1, 2), "veri": b"xy"}\n'
    mgr = loaded(tmp_path, {"g.py": code})
    res = asyncio.run(mgr.call("ek_garip", {}))
    json.dumps(res, default=str)  # execute_tool bunu yazabilmeli
    assert res["ok"] is True and "1" in res


# ---------------------------------------------------------------- MCP


def mcp_manager(tmp_path: Path, **server) -> McpManager:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": {"demo": {"command": sys.executable, "args": [str(DEMO)], **server}}}), encoding="utf-8")
    return McpManager(path, tmp_path / "logs")


def test_mcp_timeout_is_reported_in_turkish(tmp_path):
    mgr = mcp_manager(tmp_path, timeout=1)

    async def scenario():
        await mgr.start()
        try:
            t = time.perf_counter()
            res = await mgr.call("mcp_demo_slow", {"seconds": 5})
            assert res["ok"] is False and "1 saniyede cevap vermedi" in res["error"] and time.perf_counter() - t < 4
            assert (await mgr.call("mcp_demo_add", {"a": 1, "b": 1}))["result"] == "2"
        finally:
            await mgr.stop()

    asyncio.run(scenario())


def test_mcp_server_crash_recovers(tmp_path):
    mgr = mcp_manager(tmp_path)

    async def scenario():
        await mgr.start()
        try:
            res = await mgr.call("mcp_demo_crash", {})
            assert res["ok"] is False and "yeniden başlatılıyor" in res["error"]
            assert mgr.is_tool("mcp_demo_add")  # yeniden açılırken de listede
            assert await mgr.call("mcp_demo_add", {"a": 2, "b": 2}) == {"ok": True, "server": "demo", "result": "4"}
            assert mgr.status()["servers"][0]["status"] == "ready"
        finally:
            await mgr.stop()

    asyncio.run(scenario())


def test_mcp_crash_loop_gives_up(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_client, "MAX_RESTARTS", 2)
    mgr = mcp_manager(tmp_path)

    async def scenario():
        await mgr.start()
        try:
            for _ in range(3):
                await mgr.call("mcp_demo_crash", {})
                await asyncio.sleep(0)
                await mgr.call("mcp_demo_add", {"a": 1, "b": 1})  # yeniden başlamasını bekler
            res = await mgr.call("mcp_demo_add", {"a": 1, "b": 1})
            st = mgr.status()["servers"][0]
            assert st["status"] == "error" and "üst üste çöktü" in st["error"]
            assert res["ok"] is False
        finally:
            await mgr.stop()

    asyncio.run(scenario())


def test_mcp_repeated_reloads_are_serialized(tmp_path):
    mgr = mcp_manager(tmp_path)

    async def scenario():
        await mgr.start()
        try:
            await asyncio.gather(mgr.reload(), mgr.reload(), mgr.reload())
            assert [s["status"] for s in mgr.status()["servers"]] == ["ready"]
            assert len(mgr.schemas()) == len({s["function"]["name"] for s in mgr.schemas()})
        finally:
            await mgr.stop()

    asyncio.run(scenario())


def test_mcp_config_hints(tmp_path):
    bad = tmp_path / "a.json"
    bad.write_text('{"mcpServers": {"x": {"command": "C:' + chr(92) + 'Users"}}}', encoding="utf-8")
    assert "Windows yollarında" in load_config(bad)[2][0]
    bad.write_text('{"mcpServers": {"x": {"command": "a"},}}', encoding="utf-8")
    assert "Virgül" in load_config(bad)[2][0]
    bom = tmp_path / "b.json"
    bom.write_bytes(b"\xef\xbb\xbf" + json.dumps({"mcpServers": {"x": {"command": "a"}}}).encode())
    assert [s.name for s in load_config(bom)[0]] == ["x"]  # Not Defteri'nin BOM'u sorun değil
