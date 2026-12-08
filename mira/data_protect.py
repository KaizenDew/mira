"""Veri klasörünü Windows'un dosya şifrelemesiyle (EFS) korur: hafıza, sohbet geçmişi, günlükler.

Anahtarlar ve jetonlar zaten DPAPI ile şifreli (mira.secret_store). Hafıza veritabanı ise tam metin
aramasını (FTS5) kullanıyor; satır satır şifrelemek aramayı bozar, arama dizini de metni ayrıca
tuttuğu için bir şey kazandırmaz. EFS dosyanın tamamını diskte şifreler ve bu Windows kullanıcısına
şeffaf açar: SQLite, arama ve yedekleme hiçbir şey fark etmez. Dosya başka bir bilgisayara ya da
kullanıcıya kopyalanırsa okunamaz.

- Yalnızca NTFS ve Windows Pro/Enterprise/Education'da çalışır; Home sürümünde ya da hata olursa
  bir kez not düşülür, Mira olduğu gibi çalışmaya devam eder.
- Yedekler (proje içindeki backups/ ya da BACKUP_DIR) bu klasörün dışında ve şifrelenmez: yeni
  bilgisayarda açılabilmeleri gerekir.
- Büyük ses modelleri (vosk-*) ve tarayıcı profili gibi alt klasörlere dokunulmaz; klasörün kendisi
  işaretlendiği için buraya sonradan yazılan yeni dosyalar kendiliğinden şifreli oluşur.
- MIRA_ENCRYPT_DATA=0 ile kapanır.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger("mira.data_protect")

FILE_ATTRIBUTE_ENCRYPTED = 0x4000
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF
# Bu alt klasörlerdeki dosyalar da şifrelenir (kişisel bilgi içerirler)
SUBDIRS = ("logs",)


def enabled() -> bool:
    return os.getenv("MIRA_ENCRYPT_DATA", "1").strip().lower() not in {"0", "false", "no", "off", "hayir", "hayır"}


def _api():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.GetFileAttributesW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetFileAttributesW.restype = wintypes.DWORD
    advapi32.EncryptFileW.argtypes = [wintypes.LPCWSTR]
    advapi32.EncryptFileW.restype = wintypes.BOOL
    return ctypes, kernel32, advapi32


def is_encrypted(path: Path) -> bool:
    if sys.platform != "win32":
        return False
    _, kernel32, _ = _api()
    attrs = kernel32.GetFileAttributesW(str(path))
    return attrs != INVALID_FILE_ATTRIBUTES and bool(attrs & FILE_ATTRIBUTE_ENCRYPTED)


def _encrypt(path: Path) -> int:
    """0: şifrelendi ya da zaten şifreli; değilse Windows hata kodu."""
    ctypes, _, advapi32 = _api()
    if is_encrypted(path):
        return 0
    if advapi32.EncryptFileW(str(path)):
        return 0
    return ctypes.get_last_error() or -1


def _targets(data_dir: Path) -> list[Path]:
    items: list[Path] = [data_dir]
    items += [p for p in data_dir.iterdir() if p.is_file()]
    for name in SUBDIRS:
        sub = data_dir / name
        if sub.is_dir():
            items.append(sub)
            items += [p for p in sub.iterdir() if p.is_file()]
    return items


def protect_data_dir(data_dir: Path) -> dict[str, int]:
    """Açılışta bir kez, veritabanı açılmadan önce çağrılır. Dönüş: {"encrypted": n, "failed": n}."""
    result = {"encrypted": 0, "failed": 0}
    if sys.platform != "win32" or not enabled() or not data_dir.is_dir():
        return result
    try:
        targets = _targets(data_dir)
    except OSError:
        return result
    errors: dict[int, int] = {}
    for path in targets:
        try:
            was = is_encrypted(path)
            code = _encrypt(path)
        except OSError:
            code = -1
            was = False
        if code == 0:
            result["encrypted"] += 0 if was else 1
        else:
            result["failed"] += 1
            errors[code] = errors.get(code, 0) + 1
    if result["encrypted"]:
        log.info("Veri klasöründe %d dosya Windows dosya şifrelemesiyle (EFS) korundu.", result["encrypted"])
    if result["failed"]:
        # 5: erişim yok / dosya açık, 50: desteklenmiyor (Home sürümü ya da NTFS olmayan disk)
        unsupported = errors.get(50, 0) + errors.get(6006, 0)
        if unsupported:
            log.warning(
                "Bu Windows ya da disk dosya şifrelemesini (EFS) desteklemiyor; hafıza ve sohbet geçmişi şifresiz kalıyor."
            )
        else:
            log.warning(
                "Veri klasöründe %d dosya şifrelenemedi (hata kodları: %s); bir sonraki açılışta yeniden denenecek.",
                result["failed"],
                ", ".join(str(c) for c in sorted(errors)),
            )
    return result
