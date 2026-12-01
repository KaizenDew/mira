"""Alt süreç çalıştırma yardımcısı.

`asyncio.create_subprocess_exec` Windows'ta SelectorEventLoop ile çalışmaz ve mesajı boş bir
NotImplementedError fırlatır. Mira `uvicorn --reload` ile başlatıldığında (start.ps1) tam olarak bu
döngü kullanılıyordu; PowerShell, pano ve onarım araçları bu yüzden boş bir hatayla düşüyordu.
Burada süreç ayrı bir iş parçacığında `subprocess.run` ile çalışır: her olay döngüsünde çalışır.
"""

from __future__ import annotations

import asyncio
import platform
import subprocess

# PowerShell çıktısını/girdisini UTF-8 yap; yoksa Türkçe karakterler (ğ, ş, ı) bozulur.
PS_UTF8 = (
    "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
    "[Console]::InputEncoding=[System.Text.Encoding]::UTF8; "
    "$OutputEncoding=[System.Text.Encoding]::UTF8; "
)

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if platform.system() == "Windows" else 0


def _oem_codepage() -> str:
    """Konsol programlarının (ipconfig, sfc, cmd) yazdığı kod sayfası; Türkçe Windows'ta cp857."""
    try:
        import ctypes

        return f"cp{ctypes.windll.kernel32.GetOEMCP()}"
    except Exception:
        return "cp857"


def decode_console(data: bytes) -> str:
    """Yerel komut çıktısını çöz: önce UTF-8, olmazsa OEM kod sayfası.

    ipconfig gibi programlar Türkçe Windows'ta cp857 yazar; UTF-8 diye çözülünce "İstenen işlem"
    "�stenen i�lem" olur ve yetki hatası tanınmaz.
    """
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode(_oem_codepage())
    except (UnicodeDecodeError, LookupError):
        return data.decode("utf-8", errors="replace")


async def run(args: list[str], timeout: float, input_bytes: bytes | None = None) -> tuple[int | None, bytes, bytes]:
    """(returncode, stdout, stderr) döner; zaman aşımında returncode None olur."""

    def _do() -> tuple[int | None, bytes, bytes]:
        try:
            r = subprocess.run(
                args,
                input=input_bytes,
                capture_output=True,
                timeout=timeout,
                creationflags=_NO_WINDOW,
            )
            return r.returncode, r.stdout or b"", r.stderr or b""
        except subprocess.TimeoutExpired as exc:
            return None, exc.stdout or b"", exc.stderr or b""

    return await asyncio.to_thread(_do)


def powershell_args(command: str, non_interactive: bool = True) -> list[str]:
    args = ["powershell", "-NoProfile"]
    if non_interactive:
        args.append("-NonInteractive")
    return [*args, "-Command", PS_UTF8 + command]
