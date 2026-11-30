"""Örnek eklenti: "mc aç" deyince Minecraft'ı açar, mümkünse en son oynadığın dünyaya girer.

Kullanmak için bu dosyayı bir üst klasöre (eklentiler/) kopyala ve Ayarlar → Eklentiler → Yeniden yükle'ye bas.

Hangi Minecraft'ı kullandığına göre davranır:
- Prism Launcher (Java): oyunu açar ve doğrudan en son oynanan dünyaya girer (Prism Launcher 8 ve sonrası).
- Resmi Minecraft Launcher (Java): başlatıcıyı açar. Resmi başlatıcı dışarıdan "şu dünyaya gir" komutu
  almadığı için dünyayı oyunda sen seçersin; Mira en son oynadığın dünyanın adını söyler.
- Bedrock (Microsoft Store / Xbox): oyunu açar; dünyaya girmeyi sen seçersin.

Başka bir yere kuruluysa aşağıdaki yolları kendine göre değiştir.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from mira.eklenti import arac

APPDATA = Path(os.environ.get("APPDATA", ""))
LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", ""))

PRISM_EXE = [LOCALAPPDATA / "Programs" / "PrismLauncher" / "prismlauncher.exe", Path("C:/Program Files/PrismLauncher/prismlauncher.exe")]
PRISM_INSTANCES = APPDATA / "PrismLauncher" / "instances"
JAVA_SAVES = APPDATA / ".minecraft" / "saves"
# Yeni resmi başlatıcı (Microsoft Store/Xbox uygulaması) ve eski kurulumlu başlatıcı
OFFICIAL_LAUNCHER_APP = "shell:AppsFolder\\Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft"
OFFICIAL_LAUNCHER_EXE = [Path("C:/Program Files (x86)/Minecraft Launcher/MinecraftLauncher.exe")]
OFFICIAL_LAUNCHER_DIR = LOCALAPPDATA / "Packages" / "Microsoft.4297127D64EC6_8wekyb3d8bbwe"
BEDROCK_DIR = LOCALAPPDATA / "Packages" / "Microsoft.MinecraftUWP_8wekyb3d8bbwe"


def _worlds(saves: Path) -> list[tuple[float, str]]:
    """(son oynama zamanı, dünya klasörünün adı); level.dat'ın değişme zamanı son oynamayı gösterir."""
    out = []
    if saves.is_dir():
        for w in saves.iterdir():
            level = w / "level.dat"
            if level.is_file():
                out.append((level.stat().st_mtime, w.name))
    return out


def _prism_worlds() -> list[tuple[float, str, str]]:
    """(zaman, dünya, Prism örneği) — her örneğin kendi saves klasörü vardır."""
    out = []
    if PRISM_INSTANCES.is_dir():
        for inst in PRISM_INSTANCES.iterdir():
            for game_dir in (inst / ".minecraft", inst / "minecraft"):
                out += [(t, w, inst.name) for t, w in _worlds(game_dir / "saves")]
    return out


def _first(paths: list[Path]) -> Path | None:
    return next((p for p in paths if p.is_file()), None)


def _start(args: list[str]) -> None:
    subprocess.Popen(args, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0), close_fds=True)


@arac(
    "Minecraft'ı (mc) açar ve mümkünse en son oynanan dünyaya doğrudan girer. Kullanıcı 'mc aç', "
    "'Minecraft'a gir', 'oyuna devam' gibi şeyler dediğinde kullan. Belirli bir dünya istenirse adını ver.",
    onay=False,
    parametreler={"dunya": "Girilecek dünyanın adı; boş bırakılırsa en son oynanan dünya."},
)
def minecraft_ac(dunya: str = "") -> dict:
    prism = _first(PRISM_EXE)
    if prism:
        worlds = sorted(_prism_worlds(), reverse=True)
        if dunya:
            worlds = [w for w in worlds if w[1].lower() == dunya.lower()] or worlds
        if worlds:
            _, world, instance = worlds[0]
            _start([str(prism), "--launch", instance, "--world", world])
            return {"ok": True, "message": f"Minecraft açılıyor, '{world}' dünyasına giriliyor ({instance})."}
        _start([str(prism)])
        return {"ok": True, "message": "Prism Launcher açıldı; kayıtlı bir dünya bulunamadı."}

    java_worlds = sorted(_worlds(JAVA_SAVES), reverse=True)
    last = java_worlds[0][1] if java_worlds else ""
    exe = _first(OFFICIAL_LAUNCHER_EXE)
    if exe or OFFICIAL_LAUNCHER_DIR.is_dir():
        if exe:
            _start([str(exe)])
        else:
            _start(["explorer.exe", OFFICIAL_LAUNCHER_APP])
        note = f" En son '{last}' dünyasında oynadın; oyunda Tek Oyunculu'dan onu seç." if last else ""
        return {"ok": True, "message": "Minecraft başlatıcısı açıldı. Resmi başlatıcı doğrudan dünyaya giremiyor." + note}

    if BEDROCK_DIR.is_dir():
        _start(["explorer.exe", "minecraft:"])
        return {"ok": True, "message": "Minecraft (Bedrock) açılıyor; dünyayı oyunda sen seç."}

    return {"ok": False, "error": "Bu bilgisayarda Minecraft bulunamadı (Prism Launcher, resmi başlatıcı ya da Bedrock)."}


@arac("Minecraft dünyalarını en son oynanandan başlayarak listeler.", onay=False, salt_okuma=True)
def minecraft_dunyalari() -> dict:
    worlds = [(t, w, i) for t, w, i in _prism_worlds()] + [(t, w, "resmi başlatıcı") for t, w in _worlds(JAVA_SAVES)]
    worlds.sort(reverse=True)
    return {"ok": True, "worlds": [{"name": w, "where": i} for _, w, i in worlds[:20]], "count": len(worlds)}
