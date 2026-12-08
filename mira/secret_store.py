"""Gizli bilgileri diskte Windows'un kendi kullanıcı şifrelemesiyle (DPAPI) saklar.

`.env`'deki API anahtarları, erişim anahtarı, tünel jetonu ve Google/Spotify bağlantı jetonları
`dpapi:<base64>` biçiminde yazılır. Bu metni yalnızca aynı bilgisayardaki aynı Windows kullanıcısı
çözebilir: dosya başka bir bilgisayara ya da başka bir kullanıcıya kopyalanırsa işe yaramaz.

- Düz metin değerler (eski `.env` dosyaları, eski jeton dosyaları) olduğu gibi okunur.
- Windows dışında ya da DPAPI çalışmazsa değer düz metin kalır ve bir kez uyarı yazılır: Mira
  hiçbir zaman bu yüzden çökmez, anahtar kaybolmaz.
- `MIRA_ENCRYPT_SECRETS=0` yeni yazılan değerleri şifrelemez ve eski `.env`'i dönüştürmez
  (şifreli değerler yine çözülür).

Günlüğe yalnızca değişken adları yazılır, değerler asla.
"""

from __future__ import annotations

import base64
import logging
import os
import re
import sys
from collections.abc import MutableMapping
from pathlib import Path

log = logging.getLogger("mira.secret_store")

PREFIX = "dpapi:"
_PLACEHOLDER = re.compile(r"BURAYA|YOUR_|xxxx", re.IGNORECASE)
# Gizli sayılan .env değişkenleri: *_API_KEY, *_ACCESS_KEY, *_TOKEN, *_SECRET, *_PASSWORD
_SECRET_NAME = re.compile(r"^[A-Z0-9_]*(API_KEY|ACCESS_KEY|_TOKEN|_SECRET|_PASSWORD)$")
_ENV_LINE = re.compile(r"^(\s*(?:export\s+)?)([A-Za-z_][A-Za-z0-9_]*)(\s*=\s*)(.*)$")

_warned: set[str] = set()


def _warn_once(kind: str, message: str) -> None:
    if kind not in _warned:
        _warned.add(kind)
        log.warning(message)


# ---------------------------------------------------------------- DPAPI (ctypes)

_CRYPTPROTECT_UI_FORBIDDEN = 0x1


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    """CryptProtectData / CryptUnprotectData, CurrentUser kapsamı, ek entropi yok.

    Entropi verilmez ki PowerShell'deki [ProtectedData]::Unprotect(..., $null, CurrentUser) de
    aynı değeri çözebilsin (start.ps1 tünel jetonunu böyle okur). Hata olursa OSError.
    """
    if sys.platform != "win32":
        raise OSError("DPAPI yalnızca Windows'ta var")
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    func = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    blob_p = ctypes.POINTER(DATA_BLOB)
    func.argtypes = [blob_p, ctypes.c_void_p, blob_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, blob_p]
    func.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    if not func(ctypes.byref(blob_in), None, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out)):
        raise OSError(f"DPAPI hata kodu {ctypes.get_last_error()}")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


# ---------------------------------------------------------------- değerler


def encryption_enabled() -> bool:
    return os.getenv("MIRA_ENCRYPT_SECRETS", "1").strip().lower() not in {"0", "false", "no", "hayir", "hayır", "off"}


def is_protected(value: str | None) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def protect(value: str) -> str:
    """Metni `dpapi:<base64>` yapar. Şifrelenemezse metnin kendisini döndürür (bir kez uyarır)."""
    if not value or is_protected(value):
        return value
    try:
        blob = _dpapi(value.encode("utf-8"), encrypt=True)
    except Exception as exc:  # Windows dışı, DPAPI hatası: düz metin kalsın, anahtar kaybolmasın
        _warn_once("protect", f"Gizli bilgiler şifrelenemedi, düz metin saklanıyor ({type(exc).__name__}: {exc})")
        return value
    return PREFIX + base64.b64encode(blob).decode("ascii")


def unprotect(value: str, default: str = "") -> str:
    """`dpapi:` ile başlayan değeri çözer; düz metni olduğu gibi döndürür.

    Çözülemezse (başka bilgisayardan/kullanıcıdan kopyalanmış, bozuk) `default` döner ve bir kez uyarır.
    """
    if not is_protected(value):
        return value
    try:
        raw = base64.b64decode(value[len(PREFIX):].strip(), validate=True)
        return _dpapi(raw, encrypt=False).decode("utf-8")
    except Exception as exc:
        _warn_once(
            "unprotect",
            "Şifreli bir gizli bilgi çözülemedi (başka bir bilgisayardan ya da Windows kullanıcısından kopyalanmış olabilir; "
            f"yeniden girmen gerekir). {type(exc).__name__}",
        )
        return default


def is_secret_name(name: str) -> bool:
    return bool(_SECRET_NAME.match(name.upper()))


def env_value_for_file(name: str, value: str) -> str:
    """.env'e yazılacak değer: gizli değişkense (ve boş/yer tutucu değilse) şifrelenir."""
    if not value or not is_secret_name(name) or not encryption_enabled() or _PLACEHOLDER.search(value):
        return value
    return protect(value)


# ---------------------------------------------------------------- .env


def decrypt_environ(environ: MutableMapping[str, str] | None = None) -> list[str]:
    """Ortamdaki `dpapi:` değerleri yerinde çözer; mevcut tüm okuyucular düz değeri görür.

    Çözülemeyen değer boşaltılır (şifreli metin bir API'ye anahtar diye gitmesin). Çözülen adlar döner.
    """
    env = os.environ if environ is None else environ
    done: list[str] = []
    for name, value in list(env.items()):
        if is_protected(value):
            plain = unprotect(value)
            env[name] = plain
            if plain:
                done.append(name)
            else:
                log.warning("%s çözülemedi; boş sayılıyor", name)
    return done


def parse_env_value(raw: str) -> str:
    """`.env` satırındaki değer kısmı: tırnaklar ve satır sonu yorumu (` #`) atılır."""
    raw = raw.strip()
    if raw[:1] in {'"', "'"}:
        end = raw.find(raw[0], 1)
        if end > 0:
            return raw[1:end]
    return raw.split(" #")[0].strip()


def encrypt_env_lines(lines: list[str]) -> tuple[list[str], list[str]]:
    """Düz metin gizli değerleri şifreli satırlarla değiştirir; diğer satırlar ve sıra aynen kalır."""
    out: list[str] = []
    changed: list[str] = []
    for line in lines:
        m = _ENV_LINE.match(line)
        if m and not line.lstrip().startswith("#") and is_secret_name(m.group(2)):
            value = parse_env_value(m.group(4))
            if value and not is_protected(value) and not _PLACEHOLDER.search(value):
                enc = protect(value)
                if is_protected(enc):
                    out.append(f"{m.group(1)}{m.group(2)}={enc}")
                    changed.append(m.group(2))
                    continue
        out.append(line)
    return out, changed


def write_text_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def migrate_env_file(path: Path) -> list[str]:
    """Eski `.env`'deki düz metin anahtarları şifreli olarak yeniden yazar (atomik; yedek bırakılmaz).

    `MIRA_ENCRYPT_SECRETS=0` ise ya da şifreleme çalışmıyorsa dosyaya dokunulmaz. Şifrelenen adlar döner.
    """
    if not encryption_enabled() or not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8-sig")
        lines, changed = encrypt_env_lines(text.splitlines())
        if changed:
            write_text_atomic(path, "\n".join(lines) + "\n")
            log.info(".env içindeki gizli değerler şifrelendi: %s", ", ".join(changed))
        return changed
    except Exception as exc:
        log.warning(".env şifrelenemedi, olduğu gibi bırakıldı (%s)", type(exc).__name__)
        return []


# ---------------------------------------------------------------- jeton dosyaları


def read_secret_file(path: Path) -> str | None:
    """Jeton dosyasını okur: şifreliyse çözer, eski düz dosyayı olduğu gibi döndürür.

    Dosya yoksa ya da çözülemiyorsa None (bağlantı yokmuş gibi davranılır; yeniden bağlanmak yeter).
    """
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
    except OSError:
        return None
    if is_protected(text):
        plain = unprotect(text, default="")
        return plain or None
    if text and encryption_enabled():
        # Eski düz dosya: bir dahaki yenilemeyi beklemeden şifreli olarak yeniden yaz
        enc = protect(text)
        if is_protected(enc):
            try:
                write_text_atomic(path, enc)
            except OSError:
                pass
    return text


def write_secret_file(path: Path, text: str) -> None:
    """Jeton dosyasını (mümkünse şifreli) atomik yazar."""
    write_text_atomic(path, protect(text) if encryption_enabled() else text)
