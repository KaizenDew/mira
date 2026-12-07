"""Eklenti sistemi: eklentiler/ klasöründeki Python dosyalarından araç yükleme, çalıştırma ve güvenlik kuralları."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

import pytest

from mira import eklenti
from mira.eklenti import EklentiYoneticisi, build_schema

ROOT = Path(__file__).resolve().parents[1]


def write(folder: Path, name: str, code: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(textwrap.dedent(code), encoding="utf-8")
    return path


GOOD = '''
    import asyncio
    from mira.eklenti import arac

    @arac("Selam verir.", onay=False, salt_okuma=True, parametreler={"isim": "Kime"})
    def selam(isim: str, resmi: bool = False) -> str:
        return ("Merhabalar " if resmi else "Selam ") + isim

    @arac("Bir şeyi değiştirir.")
    async def degistir(n: int) -> dict:
        await asyncio.sleep(0)
        return {"yeni": n + 1}

    @arac("Hep bozulur.", onay=False)
    def bozuk() -> str:
        raise RuntimeError("olmadı")

    @arac("Dışarıdan metin getirir.", onay=False, salt_okuma=True, dis_kaynak=True)
    def haber() -> str:
        return "başlık"

    @arac("Yavaş.", onay=False, zaman_asimi=1)
    def yavas() -> None:
        import time
        time.sleep(3)
'''


@pytest.fixture
def plugins(tmp_path, monkeypatch):
    """Araç sisteminin kullandığı ortak yöneticiyi geçici bir klasöre bağlar."""
    import mira.tools as tools

    mgr = EklentiYoneticisi(tmp_path / "eklentiler")
    monkeypatch.setattr(eklenti, "yonetici", mgr)
    monkeypatch.setattr(tools, "eklentiler", mgr)
    return mgr


# ---------------------------------------------------------------- şema


def test_schema_from_type_hints():
    def fn(ad: str, adet: int, oran: float = 0.5, acik: bool = True, etiketler: list[str] | None = None, mod: Literal["a", "b"] = "a"):
        pass

    s = build_schema(fn, {"ad": "Kimin adı"})
    assert s["required"] == ["ad", "adet"]
    p = s["properties"]
    assert p["ad"] == {"type": "string", "description": "Kimin adı"}
    assert p["adet"] == {"type": "integer"}
    assert p["oran"] == {"type": "number", "default": 0.5}
    assert p["acik"] == {"type": "boolean", "default": True}
    assert p["etiketler"] == {"type": "array", "items": {"type": "string"}}
    assert p["mod"] == {"type": "string", "enum": ["a", "b"], "default": "a"}


def test_no_params_means_empty_object():
    assert build_schema(lambda: None, {}) == {"type": "object", "properties": {}}


def test_description_is_required():
    with pytest.raises(ValueError):
        eklenti.arac("  ")


# ---------------------------------------------------------------- yükleme


def test_load_good_bad_and_skipped_files(plugins, tmp_path):
    folder = tmp_path / "eklentiler"
    write(folder, "iyi.py", GOOD)
    write(folder, "sozdizimi.py", "def x(:\n    pass\n")
    write(folder, "bos.py", "x = 1\n")
    write(folder, "_taslak.py", GOOD)  # _ ile başlayan atlanır
    write(folder / "ornekler", "alt.py", GOOD)  # alt klasör atlanır
    plugins.load()

    st = {p["name"]: p for p in plugins.status()["plugins"]}
    assert set(st) == {"iyi", "sozdizimi", "bos"}
    assert st["iyi"]["status"] == "ok" and len(st["iyi"]["tools"]) == 5
    assert st["sozdizimi"]["status"] == "error" and "Yazım hatası (satır 1)" in st["sozdizimi"]["error"]
    assert st["bos"]["status"] == "error" and "@arac" in st["bos"]["error"]
    names = {s["function"]["name"] for s in plugins.schemas()}
    assert names == {"ek_selam", "ek_degistir", "ek_bozuk", "ek_haber", "ek_yavas"}
    desc = next(s["function"]["description"] for s in plugins.schemas() if s["function"]["name"] == "ek_selam")
    assert desc == "[Eklenti: iyi] Selam verir."


def test_import_error_reports_line(plugins, tmp_path):
    write(tmp_path / "eklentiler", "patlak.py", "from mira.eklenti import arac\n\nx = 1 / 0\n")
    plugins.load()
    err = plugins.status()["plugins"][0]["error"]
    assert "ZeroDivisionError" in err and "satır 3" in err


def test_same_name_in_two_files_gets_unique_names(plugins, tmp_path):
    code = 'from mira.eklenti import arac\n\n@arac("x")\ndef ortak() -> str:\n    return "x"\n'
    write(tmp_path / "eklentiler", "a.py", code)
    write(tmp_path / "eklentiler", "b.py", code)
    plugins.load()
    assert sorted(s["function"]["name"] for s in plugins.schemas()) == ["ek_ortak", "ek_ortak_2"]


def test_reload_picks_up_changes(plugins, tmp_path, monkeypatch):
    import sys

    monkeypatch.setattr(sys, "dont_write_bytecode", False)  # .pyc yazılan makinelerde (CI, çoğu kurulum) olur
    folder = tmp_path / "eklentiler"
    write(folder, "s.py", 'from mira.eklenti import arac\n\n@arac("eski")\ndef eski() -> str:\n    return "1"\n')
    plugins.load()
    assert plugins.is_tool("ek_eski")
    mtime = (folder / "s.py").stat().st_mtime_ns
    write(folder, "s.py", 'from mira.eklenti import arac\n\n@arac("yeni")\ndef yeni() -> str:\n    return "2"\n')
    # Aynı boyut ve aynı değişme saati (hızlı makinede olan bu): eski .pyc kullanılmamalı
    os.utime(folder / "s.py", ns=(mtime, mtime))
    plugins.load()
    assert plugins.is_tool("ek_yeni") and not plugins.is_tool("ek_eski")


def test_missing_folder_is_fine(plugins):
    plugins.load()
    assert plugins.schemas() == [] and plugins.status()["folder_exists"] is False


# ---------------------------------------------------------------- çalıştırma ve güvenlik


def test_calls_and_safety_rules(plugins, tmp_path):
    from mira import tools
    from mira.memory import MemoryStore

    write(tmp_path / "eklentiler", "iyi.py", GOOD)
    plugins.load()
    memory = MemoryStore(tmp_path / "m.db")
    settings = SimpleNamespace(data_dir=tmp_path)

    async def scenario():
        run = lambda name, args: tools.execute_tool(name, args, memory, settings)  # noqa: E731
        assert json.loads(await run("ek_selam", {"isim": "Ayşe", "fazla": 1})) == {"ok": True, "result": "Selam Ayşe"}
        assert json.loads(await run("ek_degistir", {"n": 1})) == {"yeni": 2, "ok": True}
        assert json.loads(await run("ek_bozuk", {})) == {"ok": False, "error": "olmadı"}
        assert "Eksik bilgi: isim" in json.loads(await run("ek_selam", {}))["error"]
        started = time.perf_counter()
        slow = json.loads(await run("ek_yavas", {}))
        assert slow["ok"] is False and "1 saniyede" in slow["error"] and time.perf_counter() - started < 2.5

    asyncio.run(scenario())

    assert {t["function"]["name"] for t in tools.all_tool_schemas()} >= {"ek_selam", "get_system_status"}
    assert tools.needs_confirmation("ek_selam", "balanced") == (False, "")
    assert tools.needs_confirmation("ek_degistir", "balanced") == (True, "")  # onay varsayılan
    assert tools.needs_confirmation("ek_degistir", "safe_only")[1]
    assert not tools.needs_confirmation_after_untrusted("ek_selam")  # onaysız ve salt okuma
    assert tools.needs_confirmation_after_untrusted("ek_bozuk")  # onaysız ama salt okuma değil
    assert tools.is_untrusted_result("ek_haber", '{"ok": true}')
    assert not tools.is_untrusted_result("ek_selam", '{"ok": true}')
    assert tools.approval_text("ek_degistir", '{"n": 1}').startswith("iyi eklentisi · degistir")


def test_big_results_are_truncated(plugins, tmp_path):
    write(tmp_path / "eklentiler", "b.py", 'from mira.eklenti import arac\n\n@arac("x", onay=False)\ndef buyuk() -> str:\n    return "x" * 20000\n')
    plugins.load()
    res = asyncio.run(plugins.call("ek_buyuk", {}))
    assert res["truncated"] and len(res["result"]) == eklenti.MAX_RESULT_CHARS


# ---------------------------------------------------------------- örnek Minecraft eklentisi


def _load_minecraft():
    spec = importlib.util.spec_from_file_location("mc_ornek", ROOT / "eklentiler" / "ornekler" / "minecraft.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _world(saves: Path, name: str, age: float) -> None:
    level = saves / name / "level.dat"
    level.parent.mkdir(parents=True)
    level.write_bytes(b"x")
    t = time.time() - age
    os.utime(level, (t, t))


def test_minecraft_prism_joins_latest_world(tmp_path, monkeypatch):
    mc = _load_minecraft()
    exe = tmp_path / "prismlauncher.exe"
    exe.write_bytes(b"")
    inst = tmp_path / "instances"
    _world(inst / "Survival" / ".minecraft" / "saves", "Eski Dunya", 5000)
    _world(inst / "Modlu" / "minecraft" / "saves", "Yeni Dunya", 10)
    started = []
    monkeypatch.setattr(mc, "PRISM_EXE", [exe])
    monkeypatch.setattr(mc, "PRISM_INSTANCES", inst)
    monkeypatch.setattr(mc, "_start", started.append)

    res = mc.minecraft_ac()
    assert res["ok"] and "Yeni Dunya" in res["message"]
    assert started[-1] == [str(exe), "--launch", "Modlu", "--world", "Yeni Dunya"]
    mc.minecraft_ac("eski dunya")
    assert started[-1][-1] == "Eski Dunya"
    assert [w["name"] for w in mc.minecraft_dunyalari()["worlds"]] == ["Yeni Dunya", "Eski Dunya"]


def test_minecraft_official_launcher_names_last_world(tmp_path, monkeypatch):
    mc = _load_minecraft()
    saves = tmp_path / ".minecraft" / "saves"
    _world(saves, "Ada", 10)
    started = []
    monkeypatch.setattr(mc, "PRISM_EXE", [tmp_path / "yok.exe"])
    monkeypatch.setattr(mc, "JAVA_SAVES", saves)
    monkeypatch.setattr(mc, "OFFICIAL_LAUNCHER_DIR", tmp_path)  # kurulu say
    monkeypatch.setattr(mc, "OFFICIAL_LAUNCHER_EXE", [])
    monkeypatch.setattr(mc, "_start", started.append)
    res = mc.minecraft_ac()
    assert res["ok"] and "'Ada'" in res["message"] and started[-1][0] == "explorer.exe"


def test_minecraft_not_installed(tmp_path, monkeypatch):
    mc = _load_minecraft()
    for attr, val in {"PRISM_EXE": [], "OFFICIAL_LAUNCHER_EXE": [], "OFFICIAL_LAUNCHER_DIR": tmp_path / "yok", "BEDROCK_DIR": tmp_path / "yok2", "JAVA_SAVES": tmp_path / "s"}.items():
        monkeypatch.setattr(mc, attr, val)
    monkeypatch.setattr(mc, "_start", lambda a: pytest.fail("bir şey başlatılmamalı"))
    assert mc.minecraft_ac()["ok"] is False


def test_minecraft_example_loads_as_plugin(plugins, tmp_path):
    folder = tmp_path / "eklentiler"
    folder.mkdir()
    (folder / "minecraft.py").write_text((ROOT / "eklentiler" / "ornekler" / "minecraft.py").read_text(encoding="utf-8"), encoding="utf-8")
    plugins.load()
    assert plugins.risk("ek_minecraft_ac") == "safe" and plugins.safe_after_untrusted("ek_minecraft_dunyalari")
    schema = plugins.tool("ek_minecraft_ac").schema
    assert schema["properties"]["dunya"]["type"] == "string" and "required" not in schema
