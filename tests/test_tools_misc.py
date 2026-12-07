"""Daha önce testi olmayan araçlar: web, kişisel (hatırlatma/özet), otomasyon, medya ve masaüstü HUD yardımcıları.

Hiçbiri gerçek bir uygulama açmaz, tuşa basmaz ya da internete çıkmaz.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from mira.memory import MemoryStore
from mira.tools import automation, media, personal, web
from tests.test_mira import _make_settings


# ---------------- web ----------------
def test_build_url_variants():
    assert web.build_url("https://ornek.com/a?b=1") == "https://ornek.com/a?b=1"
    assert web.build_url("hava durumu & ankara") == "https://www.google.com/search?q=hava+durumu+%26+ankara"
    assert web.build_url("lofi", "YouTube") == "https://www.youtube.com/results?search_query=lofi"
    assert web.build_url("https://x.com", "youtube").startswith("https://www.youtube.com/results")


def test_open_url_rejects_empty_target():
    assert web.open_url("   ")["ok"] is False


@pytest.mark.parametrize("url", ["", "ftp://x", "file:///C:/Windows/win.ini", "javascript:alert(1)", "ornek.com"])
def test_fetch_webpage_only_accepts_http(url):
    assert asyncio.run(web.fetch_webpage(url))["ok"] is False


def test_fetch_webpage_strips_scripts_and_limits_size(monkeypatch):
    page = "<html><head><title> Başlık </title><script>gizli()</script></head><body><nav>menü</nav><p>" + "metin " * 2000 + "</p></body></html>"

    class _Resp:
        text = page

        def raise_for_status(self):
            return None

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, headers=None):
            return _Resp()

    monkeypatch.setattr(web.httpx, "AsyncClient", _Client)
    res = asyncio.run(web.fetch_webpage("https://ornek.com"))
    assert res["ok"] and res["title"] == "Başlık"
    assert "gizli" not in res["content"] and "menü" not in res["content"]
    assert len(res["content"]) == 5000


def test_web_search_validates_and_clamps(monkeypatch):
    seen: list[int] = []

    def fake_ddg(query, max_results):
        seen.append(max_results)
        return [{"title": "t", "url": "u", "snippet": "s"}]

    monkeypatch.setattr(web, "_ddg_search", fake_ddg)
    assert asyncio.run(web.web_search("  "))["ok"] is False
    assert asyncio.run(web.web_search("mira", 50))["ok"] is True
    asyncio.run(web.web_search("mira", 0))
    assert seen == [8, 1]


def test_web_search_reports_failures(monkeypatch):
    def broken(query, max_results):
        raise RuntimeError("ağ yok")

    monkeypatch.setattr(web, "_ddg_search", broken)
    res = asyncio.run(web.web_search("mira"))
    assert res["ok"] is False and "ağ yok" in res["error"]


# ---------------- kişisel ----------------
def test_reminder_in_minutes(tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    res = personal.add_reminder_smart(mem, "çay", in_minutes=10)
    at = datetime.fromisoformat(res["reminder"]["remind_at"])
    assert timedelta(minutes=9) < at - datetime.now() <= timedelta(minutes=10)
    # 0 ya da negatif dakika en az 1 dakikaya yuvarlanır
    soon = datetime.fromisoformat(personal.add_reminder_smart(mem, "x", in_minutes=-5)["reminder"]["remind_at"])
    assert soon > datetime.now()


def test_reminder_at_local_time_and_errors(tmp_path):
    mem = MemoryStore(tmp_path / "m.db")
    assert personal.add_reminder_smart(mem, "x", remind_at="2026-11-25T14:30")["reminder"]["remind_at"] == "2026-11-25T14:30:00"
    assert personal.add_reminder_smart(mem, "x", remind_at="yarın")["ok"] is False
    assert personal.add_reminder_smart(mem, "x")["ok"] is False


def test_reminder_with_timezone_is_stored_as_local_time(tmp_path):
    """Hatırlatmalar yerel saatle karşılaştırılır; '...Z' gibi saat dilimli değer yerel saate çevrilmeli."""
    mem = MemoryStore(tmp_path / "m.db")
    utc = datetime(2026, 11, 25, 11, 30, tzinfo=UTC)
    stored = personal.add_reminder_smart(mem, "x", remind_at="2026-11-25T11:30:00Z")["reminder"]["remind_at"]
    assert stored == utc.astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
    assert "+" not in stored and "Z" not in stored


def test_weather_city_is_url_encoded(monkeypatch):
    urls: list[str] = []

    class _Resp:
        status_code = 200
        text = " Güneşli +12°C \n"

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            urls.append(url)
            return _Resp()

    monkeypatch.setattr(personal.httpx, "AsyncClient", _Client)
    assert asyncio.run(personal.get_weather("İstanbul")) == "Güneşli +12°C"
    asyncio.run(personal.get_weather("New York?format=x&y"))
    # Şehir adındaki ? ve & sorgu parametrelerini bozmaz
    assert urls[1].count("?") == 1 and "New%20York%3Fformat%3Dx%26y" in urls[1]


def test_weather_failure_is_soft(monkeypatch):
    class _Client:
        def __init__(self, *a, **k):
            raise RuntimeError("ağ yok")

    monkeypatch.setattr(personal.httpx, "AsyncClient", _Client)
    assert asyncio.run(personal.get_weather("Ankara")) == "Hava durumu şu an alınamadı"


def test_morning_briefing_without_google(tmp_path, monkeypatch):
    cfg = _make_settings(tmp_path)
    mem = MemoryStore(cfg.db_path)
    mem.add_note("Liste", "süt")
    mem.add_reminder("Toplantı", "2999-01-01T09:00:00")

    async def weather(city):
        return f"{city}: güneşli"

    monkeypatch.setattr(personal, "get_weather", weather)
    monkeypatch.setattr(personal.google, "is_connected", lambda s: False)
    res = asyncio.run(personal.morning_briefing(mem, cfg, " Ankara "))
    assert res["ok"] and res["city"] == "Ankara" and res["weather"] == "Ankara: güneşli"
    assert [r["text"] for r in res["pending_reminders"]] == ["Toplantı"]
    assert "today_events" not in res and "unread_mail" not in res


def test_morning_briefing_keeps_going_when_google_fails(tmp_path, monkeypatch):
    cfg = _make_settings(tmp_path)

    async def weather(city):
        return "?"

    async def cal(**k):
        return {"ok": False, "error": "Google bağlı değil"}

    async def tasks(**k):
        return {"ok": True, "tasks": [{"title": "t"}]}

    async def mail(*a, **k):
        return {"ok": True, "mails": [{"from": "a", "subject": "b", "snippet": "uzun metin"}]}

    monkeypatch.setattr(personal, "get_weather", weather)
    monkeypatch.setattr(personal.google, "is_connected", lambda s: True)
    monkeypatch.setattr(personal.google, "calendar_list_events", cal)
    monkeypatch.setattr(personal.google, "tasks_list", tasks)
    monkeypatch.setattr(personal.google, "gmail_search", mail)
    res = asyncio.run(personal.morning_briefing(MemoryStore(cfg.db_path), cfg))
    assert res["google_error"] == "Google bağlı değil"
    assert res["google_tasks"] == [{"title": "t"}]
    assert res["unread_mail"] == [{"from": "a", "subject": "b"}]  # mail gövdesi özete girmez


# ---------------- sistem durumu ----------------
def test_cpu_zero_reading_is_resampled(monkeypatch):
    """Sunucu açıldıktan sonraki ilk beklemesiz ölçüm 0.0 dönüyordu; Mira 'yüzde sıfır' diyordu."""
    from mira.tools import system

    calls: list = []

    def fake_cpu(interval=None):
        calls.append(interval)
        return 0.0 if interval is None else 23.5

    monkeypatch.setattr(system.psutil, "cpu_percent", fake_cpu)
    assert system._read_cpu_percent() == 23.5
    assert calls == [None, 0.2]
    monkeypatch.setattr(system.psutil, "cpu_percent", lambda interval=None: 41.0)
    assert system._read_cpu_percent() == 41.0  # normal ölçümde beklenmez


# ---------------- otomasyon ----------------
def test_cmd_result_messages():
    assert automation._cmd_result("sfc", 0, b"tamam", b"") == {"ok": True, "action": "sfc", "output": "tamam"}
    admin = automation._cmd_result("sfc", 5, b"", "Yönetici olarak çalıştırın".encode())
    assert admin["needs_admin"] is True and admin["ok"] is False
    plain = automation._cmd_result("dns", 1, b"", b"")
    assert plain["ok"] is False and "kod 1" in plain["error"]
    assert len(automation._cmd_result("x", 0, b"a" * 5000, b"")["output"]) == 800


def test_dir_size_counts_files_and_respects_limit(tmp_path: Path):
    for i in range(5):
        (tmp_path / f"f{i}.bin").write_bytes(b"x" * 1024 * 1024)
    assert automation._dir_size_mb(tmp_path) == 5.0
    assert automation._dir_size_mb(tmp_path, max_files=2) <= 2.0
    assert automation._dir_size_mb(tmp_path / "yok") == 0.0


def test_unknown_repair_action_is_rejected():
    res = asyncio.run(automation.system_repair("format_c"))
    assert res["ok"] is False


# ---------------- medya ----------------
def test_media_control_rejects_unknown_action():
    assert media.media_control("patlat")["ok"] is False


def test_send_hotkey_requires_keys():
    assert media.send_hotkey(" + ")["ok"] is False


# ---------------- masaüstü HUD ----------------
@pytest.mark.skipif(sys.platform != "win32", reason="HUD yalnızca Windows'ta çalışır")
def test_screen_glow_is_only_at_the_edges():
    """Ekran izlenirken kenarlarda ışıma: ortası tamamen saydam kalmalı (ekrandaki işe engel olmasın)."""
    from mira import desktop_hud as hud

    mask = hud.glow_mask(800, 480)
    assert mask.size == (800, 480)
    assert mask.getpixel((3, 240)) > 180 and mask.getpixel((400, 3)) > 180  # kenarlar parlak
    assert mask.getpixel((30, 240)) < mask.getpixel((6, 240))  # içeri doğru yumuşakça söner
    assert mask.getpixel((400, 240)) == 0 and mask.getpixel((120, 120)) == 0  # orta saydam
    assert mask.getpixel((0, 0)) < mask.getpixel((3, 240))  # köşeler yuvarlak

    line = hud.perimeter_strip(600)
    assert line.size == (1200, 1)
    assert line.getpixel((10, 0)) == line.getpixel((610, 0))  # ikinci tur aynısı: kaydırınca dikiş yok
    colors = {line.getpixel((x, 0)) for x in range(0, 600, 50)}
    assert len(colors) > 5  # renkler kenar boyunca akıyor


@pytest.mark.skipif(sys.platform != "win32", reason="HUD yalnızca Windows'ta çalışır")
def test_desktop_hud_text_and_math_helpers():
    from mira import desktop_hud as hud

    assert hud._bmp_only(" Merhaba 😀 ☀ dünya ") == "Merhaba   dünya"
    assert hud._signed16(0xFFFF) == -1 and hud._signed16(5) == 5
    assert hud._lerp(0, 10, 0.25) == 2.5
    assert hud._soft(0) == 255 and hud._soft(179) == 0 and hud._soft(500) == 0
    assert set(hud.PHASE_LABEL) == set(hud.PHASE_COLOR) == set(hud.PHASE_ENERGY)


def test_desktop_hud_keeps_its_place_on_any_monitor():
    """Sol/üst ekrandaki (eksi koordinatlı) konum korunur; çıkarılmış ekrandaki konum geçersiz sayılır."""
    from types import SimpleNamespace

    from mira import desktop_hud as hud

    fake = SimpleNamespace(p=SimpleNamespace(w=300, h=80))
    assert hud.DesktopHud._on_a_monitor(fake, 100, 10) is True  # ana ekran
    assert hud.DesktopHud._on_a_monitor(fake, -99999, 10) is False  # artık bağlı olmayan ekran


def test_search_text_falls_through_empty_backends(monkeypatch):
    import sys
    import types

    from mira.tools import web

    tried = []

    class FakeDDGS:
        def text(self, query, region, backend, max_results):
            tried.append(backend)
            if backend in {"google", "bing"}:
                raise RuntimeError("No results found.")
            return [{"title": "T", "href": "https://x.example", "body": "b"}]

    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FakeDDGS))
    assert web.search_text("q", 3)[0]["href"] == "https://x.example"
    assert tried == ["google", "bing", "yandex"]


def test_search_text_empty_when_every_backend_is_empty(monkeypatch):
    import sys
    import types

    from mira.tools import web

    class FakeDDGS:
        def text(self, *a, **k):
            raise RuntimeError("No results found.")

    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FakeDDGS))
    assert web.search_text("q") == []


def test_decode_console_reads_oem_turkish_output(monkeypatch):
    from mira.tools import _proc

    # Türkçe Windows'un OEM kod sayfası; CI makinesi İngilizce (cp437) olduğu için sabitlenir
    monkeypatch.setattr(_proc, "_oem_codepage", lambda: "cp857")

    raw = "İstenen işlem için yükseltme gerekiyor.".encode("cp857")
    assert _proc.decode_console(raw) == "İstenen işlem için yükseltme gerekiyor."
    assert _proc.decode_console("çalışıyor".encode()) == "çalışıyor"
    assert _proc.decode_console(b"") == ""


def test_system_repair_recognises_turkish_admin_error(monkeypatch):
    import asyncio

    from mira.tools import _proc, automation

    async def fake_run(args, timeout, input_bytes=None):
        return 1, "İstenen işlem için yükseltme gerekiyor.".encode("cp857"), b""

    monkeypatch.setattr(_proc, "run", fake_run)
    monkeypatch.setattr(_proc, "_oem_codepage", lambda: "cp857")
    res = asyncio.run(automation.system_repair("flush_dns"))
    assert res["ok"] is False and res.get("needs_admin") is True
    assert "İstenen işlem" in res["output"]
