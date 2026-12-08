"""Telefon asistanı için yerel ağda (aynı Wi-Fi) HTTPS dinleyici.

`python -m mira.lan` iki dinleyiciyi aynı süreçte, aynı uygulamayla çalıştırır:
- http://127.0.0.1:PORT  — bilgisayardaki web arayüzü (eskisi gibi)
- https://0.0.0.0:LAN_HTTPS_PORT — telefon; her istek MIRA_ACCESS_KEY gösterir

Sertifikayı Mira kendisi üretir (data klasöründe durur). Telefon uygulaması ilk
bağlantıda sertifikanın parmak izini gösterir; aşağıda yazdırılan değerle aynıysa
yalnızca bu sertifikaya güvenir. Sertifika IP adresine bağlı değildir: bilgisayarın
adresi değişirse uygulamada yalnızca adres güncellenir.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import socket
import ssl
import subprocess
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import uvicorn
from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

from mira import data_protect, security
from mira.config import load_settings, secure_env_file
from mira.remote_access import MIN_KEY_LENGTH, is_local_request

DEFAULT_LAN_PORT = 8766
_GIT_OPENSSL = (
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "usr" / "bin" / "openssl.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Git" / "usr" / "bin" / "openssl.exe",
)


def _vpn_ips() -> set[str]:
    """VPN'lerin sanal adresleri (Cloudflare WARP 172.16.0.2/32, Tailscale 100.x/32 gibi).

    Bunlar tek adreslik (/32) ağlardır: telefon Wi-Fi'dan bu adrese ulaşamaz.
    """
    try:
        import psutil
    except ImportError:
        return set()
    out: set[str] = set()
    for addrs in psutil.net_if_addrs().values():
        for a in addrs:
            if a.family == socket.AF_INET and a.netmask == "255.255.255.255":
                out.add(a.address)
    return out


def _lan_rank(ip: str) -> tuple[int, str]:
    # Ev ağları çoğunlukla 192.168.x.x; QR koda ilk sıradaki adres yazılır
    order = 0 if ip.startswith("192.168.") else 1 if ip.startswith("10.") else 2
    return order, ip


def lan_ips() -> list[str]:
    ips: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(str(info[4][0]))
    except OSError:
        pass
    try:
        # Paket gönderilmez; yalnızca varsayılan çıkışın adresi öğrenilir.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    vpn = _vpn_ips()
    usable = (ip for ip in ips if not ip.startswith(("127.", "169.254.", "0.")) and ip not in vpn)
    return sorted(usable, key=_lan_rank)


def _openssl() -> str:
    found = shutil.which("openssl")
    if found:
        return found
    for path in _GIT_OPENSSL:
        if path.exists():
            return str(path)
    raise SystemExit("Sertifika üretmek için openssl bulunamadı (Git for Windows ile gelir).")


def ensure_cert(data_dir: Path) -> tuple[Path, Path]:
    cert, key = data_dir / "lan_cert.pem", data_dir / "lan_key.pem"
    if cert.exists() and key.exists():
        return cert, key
    data_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, MSYS_NO_PATHCONV="1", MSYS2_ARG_CONV_EXCL="*")  # "/CN=Mira" yol sanılmasın
    subprocess.run(
        [
            _openssl(), "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
            "-nodes", "-days", "3650", "-subj", "/CN=Mira", "-keyout", str(key), "-out", str(cert),
        ],
        check=True,
        capture_output=True,
        env=env,
    )
    return cert, key


def fingerprint(cert: Path) -> str:
    der = ssl.PEM_cert_to_DER_cert(cert.read_text(encoding="ascii"))
    return hashlib.sha256(der).hexdigest().upper()


def short_fingerprint(fp: str) -> str:
    """Telefonda gösterilenle karşılaştırmak için ilk 16 karakter."""
    return " ".join(fp[i : i + 4] for i in range(0, 16, 4))


class RemoteAccess:
    """Evin dışından erişim: Cloudflare Tunnel adresi.

    Telefon orada da Mira'nın erişim anahtarıyla girer. Önüne Cloudflare Access kurulduysa
    hizmet jetonu (client_id, client_secret) da telefona verilir; kurulmadıysa boş kalır.
    """

    def __init__(self, url: str, client_id: str = "", client_secret: str = "") -> None:
        self.url = url.strip().rstrip("/")
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""

    @classmethod
    def from_env(cls) -> RemoteAccess | None:
        """MIRA_PUBLIC_URL https ile başlamıyorsa uzak erişim kapalıdır."""
        remote = cls(
            os.getenv("MIRA_PUBLIC_URL", ""),
            os.getenv("CF_ACCESS_CLIENT_ID", ""),
            os.getenv("CF_ACCESS_CLIENT_SECRET", ""),
        )
        if not remote.url.startswith("https://") or not remote.host:
            return None
        if bool(remote.client_id) != bool(remote.client_secret):
            print("  Uyarı: CF_ACCESS_CLIENT_ID ve CF_ACCESS_CLIENT_SECRET birlikte verilmeli; jeton kullanılmıyor.")
            remote.client_id = remote.client_secret = ""
        return remote

    @property
    def has_token(self) -> bool:
        return bool(self.client_id and self.client_secret)


def pair_link(url: str, key: str, fp: str, remote: RemoteAccess | None = None) -> str:
    """Telefon uygulamasının okuduğu eşleştirme bağlantısı (QR kodun içeriği).

    Uzak erişim açıksa evin dışı için adres (r), Cloudflare Access varsa hizmet jetonu (ci, cs) eklenir.
    """
    params = {"u": url, "k": key, "f": fp}
    if remote:
        params["r"] = remote.url
        if remote.has_token:
            params.update({"ci": remote.client_id, "cs": remote.client_secret})
    return "mira://pair?" + urlencode(params)


def _pair_page(link: str, url: str, short_fp: str, remote_url: str = "") -> str:
    import segno

    svg = segno.make(link, error="m").svg_inline(scale=8, dark="#0b101b", light="#ffffff", border=3)
    return (
        "<!doctype html><html lang='tr'><head><meta charset='utf-8'><title>Mira telefon eşleştirme</title>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'></head>"
        "<body style='margin:0;min-height:100vh;display:grid;place-items:center;background:#07090e;"
        "color:#e9eef6;font-family:Segoe UI,sans-serif;text-align:center'><main>"
        "<h1 style='font-weight:500;letter-spacing:.02em'>Telefonu eşleştir</h1>"
        "<p style='color:#8c96a8'>Mira uygulamasında <b>QR kodu tara</b>ya bas ya da telefon kamerasıyla okut.</p>"
        f"<div style='background:#fff;display:inline-block;border-radius:18px;padding:8px'>{svg}</div>"
        f"<p style='color:#8c96a8'>{url} &middot; parmak izi <b style='color:#e8a36a'>{short_fp}</b></p>"
        + (
            f"<p style='color:#8c96a8'>Evin dışında: <b style='color:#e9eef6'>{remote_url}</b></p>"
            if remote_url
            else "<p style='color:#8c96a8'>Uzak erişim kapalı: telefon yalnızca aynı Wi-Fi'da bağlanır.</p>"
        )
        + "<p style='color:#f2b84b;font-size:14px'>Bu kod erişim anahtarını içerir; kimseyle paylaşma.</p>"
        "</main></body></html>"
    )


def main() -> None:
    secure_env_file()  # eski .env'deki düz metin anahtarlar şifrelensin
    cfg = load_settings()
    data_protect.protect_data_dir(cfg.data_dir)  # hafıza ve geçmiş, veritabanı açılmadan şifrelensin
    if len(os.getenv("MIRA_ACCESS_KEY", "").strip()) < MIN_KEY_LENGTH:
        raise SystemExit(f".env dosyasında en az {MIN_KEY_LENGTH} karakterlik MIRA_ACCESS_KEY olmalı.")
    port = int(os.getenv("LAN_HTTPS_PORT", str(DEFAULT_LAN_PORT)))
    ips = lan_ips()
    remote = RemoteAccess.from_env()
    # Telefonun gönderdiği Host başlığı (tünel adresi) kabul edilsin; create_app'ten önce.
    hosts = [os.getenv("ALLOWED_HOSTS", ""), remote.host if remote else ""]
    os.environ["ALLOWED_HOSTS"] = ",".join(h for h in hosts if h)
    # Bilgisayarın IP'leri her istekte güncel okunur: Wi-Fi'dan önce açılan ya da ağ değiştiren bilgisayar
    security.register_dynamic_hosts(lan_ips)
    cert, key = ensure_cert(cfg.data_dir)

    from mira.server import create_app

    app = create_app(cfg)
    fp = fingerprint(cert)

    @app.get("/pair", include_in_schema=False)
    async def pair(request: Request):
        # Erişim anahtarını içerdiği için yalnızca bilgisayarın kendisinden açılır.
        if not is_local_request(request.scope):
            return JSONResponse({"error": "Bu sayfa yalnızca bilgisayarda açılır"}, status_code=403)
        # Adres açılışta değil sayfa açılınca okunur (bilgisayar ağ değiştirmiş olabilir)
        now_ips = lan_ips()
        phone_url = f"https://{now_ips[0]}:{port}" if now_ips else ""
        link = pair_link(phone_url, os.getenv("MIRA_ACCESS_KEY", "").strip(), fp, remote) if phone_url else ""
        if not link:
            return HTMLResponse("<h3>Bilgisayarın ağ adresi bulunamadı. Wi-Fi'a bağlı mı?</h3>", status_code=503)
        return HTMLResponse(_pair_page(link, phone_url, short_fingerprint(fp)), headers={"Cache-Control": "no-store"})

    local = uvicorn.Server(uvicorn.Config(app, host=cfg.host, port=cfg.port))
    lan = uvicorn.Server(
        uvicorn.Config(
            app,
            host="0.0.0.0",
            port=port,
            ssl_certfile=str(cert),
            ssl_keyfile=str(key),
            lifespan="off",  # hatırlatıcı zamanlayıcısı yalnızca bir kez başlasın
            log_level="warning",
        )
    )

    print("\n  Telefon uygulamasına girilecek sunucu adresi:")
    for ip in ips:
        print(f"    https://{ip}:{port}")
    print(f"  Sertifika parmak izi (telefonda aynısını görmelisin): {short_fingerprint(fp)}")
    if remote:
        print(f"  Evin dışından (Cloudflare Tunnel): {remote.url}")
    print(f"  Eşleştirme QR kodu (tarayıcıda aç): http://127.0.0.1:{cfg.port}/pair\n", flush=True)

    async def run() -> None:
        tasks = [asyncio.create_task(s.serve()) for s in (local, lan)]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for server in (local, lan):
            server.should_exit = True
        await asyncio.gather(*tasks, return_exceptions=True)

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass  # Ctrl+C: sessizce kapan


if __name__ == "__main__":
    main()
