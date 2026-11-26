from __future__ import annotations

import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

from mira.config import load_settings


def _create_icon_image():
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (5, 10, 20, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((6, 6, 58, 58), outline=(34, 211, 238, 255), width=4)
    draw.ellipse((18, 18, 46, 46), fill=(56, 189, 248, 255))
    return img


def start_desktop_hud() -> subprocess.Popen | None:
    """Masaüstü mini HUD'u konsol penceresi açmadan ayrı süreçte başlatır."""
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    try:
        return subprocess.Popen([str(pythonw if pythonw.exists() else exe), "-m", "mira.desktop_hud"])
    except Exception:
        return None


def main() -> None:
    cfg = load_settings()
    url = f"http://{cfg.host}:{cfg.port}"

    config = uvicorn.Config("mira.server:app", host=cfg.host, port=cfg.port, log_level="warning")
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    hud = start_desktop_hud()

    try:
        import pystray
    except ImportError:
        print(f"pystray kurulu değil, normal modda çalışıyor: {url}")
        webbrowser.open(url)
        thread.join()
        return

    def open_hud(_icon, _item):
        webbrowser.open(url)

    def toggle_hud(_icon, _item):
        nonlocal hud
        if hud and hud.poll() is None:
            hud.terminate()
            hud = None
        else:
            hud = start_desktop_hud()

    def quit_app(icon, _item):
        server.should_exit = True
        if hud and hud.poll() is None:
            hud.terminate()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(f"{cfg.assistant_name} HUD'u Aç", open_hud, default=True),
        pystray.MenuItem("Masaüstü mini HUD'u aç / kapat", toggle_hud),
        pystray.MenuItem("Çıkış", quit_app),
    )
    icon = pystray.Icon("mira", _create_icon_image(), f"{cfg.assistant_name} — Aktif", menu)
    webbrowser.open(url)
    icon.run()


if __name__ == "__main__":
    main()
