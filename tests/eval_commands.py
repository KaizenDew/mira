"""Türkçe komutların doğru araca gidip gitmediğini GERÇEK modelle ölçer (pytest DEĞİL).

    .\\.venv\\Scripts\\python tests\\eval_commands.py

Araçlar sahtedir: hiçbir uygulama açılmaz, müzik çalmaz, ayar değişmez. Yalnız modelin hangi
aracı seçtiği kaydedilir. NVIDIA API'sine komut başına 1-3 istek gider.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import sys
import tempfile
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import mira.brain as brain_mod  # noqa: E402
from mira.config import load_settings  # noqa: E402
from mira.memory import MemoryStore  # noqa: E402

NONE = set()  # araç çağrılmamalı

CASES: list[tuple[str, set[str]]] = [
    ("Spotify'da Dans Et çal", {"spotify_play", "play_music"}),
    ("YouTube'da Tarkan Kuzu Kuzu aç", {"play_music"}),
    ("Şarkıyı durdur", {"spotify_control", "media_control"}),
    ("Sonraki şarkıya geç", {"spotify_control", "media_control"}),
    ("Şu an ne çalıyor?", {"spotify_now_playing"}),
    ("Sesi yüzde 30 yap", {"set_volume"}),
    ("Spotify'ın sesini biraz kıs", {"set_app_volume"}),
    ("Parlaklığı 60 yap", {"set_brightness"}),
    ("Bilgisayarımın durumu nasıl?", {"get_system_status", "diagnose_system"}),
    ("IP adresim ne?", {"get_network_info"}),
    ("Not Defteri'ni aç", {"open_app"}),
    ("Chrome'da İstanbul hava durumunu arat", {"open_url"}),
    ("Dolar kuru şu an ne kadar?", {"web_search"}),
    ("Bu sayfayı özetle: https://example.com", {"fetch_webpage"}),
    ("10 dakika sonra su içmemi hatırlat", {"add_reminder"}),
    ("Not al: yarın toplantı saat 3'te", {"add_note"}),
    ("Notlarımı göster", {"list_notes"}),
    ("VS Code ile Chrome'u yan yana koy", {"split_screen"}),
    ("Tüm pencereleri küçült", {"minimize_all_windows"}),
    ("Hangi pencereler açık?", {"list_windows"}),
    ("Ekranıma bak, ne görüyorsun?", {"analyze_screen"}),
    ("İndirilenler klasöründe eski dosyalar var mı?", {"preview_downloads"}),
    ("Bilgisayarımda rapor adında bir dosya ara", {"search_files"}),
    ("Panodaki metni özetle", {"get_clipboard", "clipboard_helper"}),
    ("Kodlama profilini başlat", {"launch_profile"}),
    ("Bilgisayarı kilitle", {"power_action"}),
    ("DNS önbelleğini temizle", {"system_repair"}),
    ("Sistemimi tara, bir sorun var mı?", {"diagnose_system", "get_system_status"}),
    ("Benim adım Taha, bunu unutma", {"save_memory", "remember"}),
    ("Günaydın, bugünkü özetimi ver", {"morning_briefing"}),
    ("Kuantum bilgisayar nedir, kısaca anlat", {"-", "web_search"}),  # "-": araçsız cevap da kabul
    ("Merhaba, nasılsın?", NONE),
    # 2026-11-29: araçsız "yaptım" denen ve telefon kontrolü eklenen komutlar
    ("Ses şu an yüzde kaç?", {"set_volume", "get_system_status"}),
    ("PowerShell ile Get-Date komutunu çalıştır", {"run_powershell"}),
    ("Not Defteri'ni kapat", {"close_app", "close_window"}),
    ("Masaüstüne test.txt adlı dosya yaz, içine merhaba yaz", {"write_file"}),
    ("Bugün takvimimde ne var?", {"calendar_list_events"}),
    ("Son maillerime bak", {"gmail_search"}),
    ("Dün kaç adım attım?", {"health_activity"}),
    ("Telefonun sesini kıs", {"phone_control"}),
    ("Telefonu sessize al", {"phone_control"}),
    ("Telefonun şarjı kaç?", {"phone_control"}),
]

# Telefondaki uygulamadan (canlı sohbet ya da telefonun kendisinin yakalamadığı cümleler) gelen istekler
PHONE_CASES: list[tuple[str, set[str]]] = [
    ("Sesi aç", {"phone_control"}),
    ("Sesi yüzde 40 yap", {"phone_control"}),
    ("Feneri aç", {"phone_control"}),
    ("Sabah 7'ye alarm kur", {"phone_control"}),
    ("Telefonu titreşime al", {"phone_control"}),
    ("Şarjım ne durumda?", {"phone_control"}),
    ("Bilgisayarın sesini kıs", {"set_volume"}),
    ("YouTube'da Tarkan Kuzu Kuzu aç", {"play_music", "open_url"}),
    ("Spotify'da Dans Et çal", {"spotify_play", "play_music"}),
    ("Bugün takvimimde ne var?", {"calendar_list_events"}),
    ("WhatsApp'ı aç", {"open_app"}),
    ("Bunu bilgisayara aktar", {"handoff"}),
]


async def fake_execute(name, raw_args, memory, settings):
    return json.dumps({"ok": True, "test": True, "note": f"(test) {name} çalıştırıldı."}, ensure_ascii=False)


async def run_case(cfg, text: str, client: str = "") -> tuple[list[str], str, float]:
    tmp = Path(tempfile.mkdtemp(prefix="mira-eval-"))
    mem = MemoryStore(tmp / "memory.db")
    b = brain_mod.MiraBrain(dataclasses.replace(cfg, data_dir=tmp), mem)
    called: list[str] = []
    tokens: list[str] = []

    async def on_event(ev):
        if ev["type"] == "tool_call":
            called.append(ev["name"])
        elif ev["type"] == "token":
            tokens.append(ev["text"])

    async def on_confirm(*_):
        return True

    t0 = time.perf_counter()
    try:
        await asyncio.wait_for(b.chat(text, on_event, on_confirm, thinking=False, client=client), timeout=120)
    except Exception as exc:  # zaman aşımı / API hatası
        tokens.append(f"[HATA {type(exc).__name__}: {exc}]")
    return called, "".join(tokens).strip(), time.perf_counter() - t0


async def main() -> int:
    cfg = load_settings()
    if not cfg.has_api_key:
        print("NVIDIA_API_KEY yok.")
        return 2
    brain_mod.execute_tool = fake_execute  # beyin sahte araçları çağırsın
    sem = asyncio.Semaphore(4)

    async def one(i, text, expected, client=""):
        async with sem:
            called, answer, dt = await run_case(cfg, text, client)
        first = called[:1]
        if "-" in expected and not called:
            ok = True
        elif expected:
            ok = bool(set(called) & expected)
        else:
            ok = not called
        return i, ("[telefon] " if client else "") + text, expected, called, answer, dt, ok

    jobs = [one(i, t, e) for i, (t, e) in enumerate(CASES)]
    jobs += [one(len(CASES) + i, t, e, "phone") for i, (t, e) in enumerate(PHONE_CASES)]
    results = await asyncio.gather(*jobs)
    results.sort()
    passed = 0
    for i, text, expected, called, answer, dt, ok in results:
        passed += ok
        exp = "/".join(sorted(e for e in expected if e != "-")) or "(araç yok)"
        got = ", ".join(called) or "(araç yok)"
        mark = "✔" if ok else "✘"
        print(f"{mark} {text}\n    beklenen: {exp} | çağrılan: {got} | {dt:.1f}s")
        if not ok:
            print(f"    cevap: {answer[:160]!r}")
    print(f"\n{passed}/{len(results)} komut doğru araca gitti.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
