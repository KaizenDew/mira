"""Terminalde adım adım kolay kurulum: yapay zekâ anahtarı, ses, şehir, Google, Spotify, telefon, yedek, açılış.

Her adım tek bir ekrandır ve Enter'a basarak atlanabilir; atlanan her şey sonradan web arayüzünün
Ayarlar bölümünden ya da bu sihirbazı yeniden çalıştırarak yapılabilir. Girilen her ayar hemen `.env`
dosyasına yazılır: kurulum yarıda kesilse de o ana kadarkiler kaybolmaz. Anahtarlar ekranda görünmez.

Çalıştırma:  Ayarla.bat  ya da  .venv\\Scripts\\python.exe -m mira.kurulum
Tek adım:    .venv\\Scripts\\python.exe -m mira.kurulum --adim yapay-zeka
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import re
import secrets
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from mira import secret_store
from mira.config import PROJECT_ROOT, secure_env_file

# ---------------------------------------------------------------- .env

_PLACEHOLDER = re.compile(r"BURAYA|YOUR_|xxxx", re.IGNORECASE)


class EnvFile:
    """`.env`'i yorumlarını ve sırasını bozmadan günceller. `# AD=` satırı varsa onun yerine yazar."""

    def __init__(self, path: Path) -> None:
        self.path = path
        if not path.exists():
            example = path.with_name(".env.example")
            if example.exists():
                shutil.copyfile(example, path)
            else:
                path.write_text("", encoding="utf-8")
        self.lines = path.read_text(encoding="utf-8-sig").splitlines()

    def get(self, key: str) -> str:
        for line in self.lines:
            m = re.match(rf"^\s*{re.escape(key)}\s*=(.*)$", line)
            if m:
                value = secret_store.unprotect(m.group(1).split(" #")[0].strip())
                return "" if _PLACEHOLDER.search(value) else value
        return ""

    def set(self, key: str, value: str) -> None:
        if any(ch in value for ch in "\r\n\x00"):
            raise ValueError("Değer satır sonu içeremez")
        line = f"{key}={secret_store.env_value_for_file(key, value)}"  # anahtarlar şifreli yazılır
        pattern = re.compile(rf"^\s*(#\s*)?{re.escape(key)}\s*=")
        for i, old in enumerate(self.lines):
            if pattern.match(old):
                self.lines[i] = line
                break
        else:
            self.lines.append(line)
        os.environ[key] = value  # sağlayıcı denemesi yeni anahtarı hemen görsün
        self.save()

    def save(self) -> None:
        secret_store.write_text_atomic(self.path, "\n".join(self.lines) + "\n")


# ---------------------------------------------------------------- ekran

_COLOR = True
ACCENT, DIM, OK, WARN, BAD, BOLD, RESET = "\x1b[38;5;215m", "\x1b[38;5;248m", "\x1b[32m", "\x1b[33m", "\x1b[31m", "\x1b[1m", "\x1b[0m"


def _enable_ansi() -> None:
    """Windows konsolunda renk kodlarını aç (Windows 10+)."""
    global _COLOR
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel.SetConsoleMode(handle, mode.value | 0x0004)
        else:
            _COLOR = False
    except Exception:
        _COLOR = False
    for stream in (sys.stdout, sys.stdin):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if _COLOR:
        print("\x1b]0;Mira kurulumu\x07", end="", flush=True)  # pencere başlığı


def _rule_width() -> int:
    return max(40, min(96, shutil.get_terminal_size((100, 30)).columns - 4))


def c(text: str, *styles: str) -> str:
    return "".join(styles) + text + RESET if _COLOR and styles else text


def out(text: str = "") -> None:
    print(text, flush=True)


def clear() -> None:
    if _COLOR:
        print("\x1b[2J\x1b[3J\x1b[H", end="", flush=True)
    else:
        out("\n" * 2)


# Testlerde ve ekran görüntüsü alırken yerine başkası konur
def _input(prompt: str) -> str:
    return input(prompt)


def _secret(prompt: str) -> str:
    return getpass.getpass(prompt)


def ask(question: str, default: str = "") -> str:
    hint = c(f" (Enter = {default})", DIM) if default else ""
    answer = _input(f"  {c('›', ACCENT)} {question}{hint}: ").strip()
    return answer or default


def ask_secret(question: str) -> str:
    out(c("    Yapıştırınca ekranda görünmez; Ctrl+V ya da sağ tık ile yapıştırıp Enter'a bas.", DIM))
    return _secret(f"  {c('›', ACCENT)} {question}: ").strip()


def yes_no(question: str, default: bool = False) -> bool:
    hint = "Enter = evet, h = hayır" if default else "e = evet, Enter = hayır"
    answer = _input(f"  {c('›', ACCENT)} {question} {c(f'({hint})', DIM)}: ").strip().lower()
    if not answer:
        return default
    return answer in {"e", "evet", "y", "yes"}


def choose(options: list[tuple[str, str, str]], question: str = "Seçimin", skip_text: str = "atla") -> str:
    """options: (tuş, başlık, açıklama). Boş Enter '' döner."""
    width = max(len(title) for _, title, _ in options)
    for key, title, note in options:
        out(f"    {c(key.rjust(5), ACCENT, BOLD)}  {title.ljust(width)}  {c(note, DIM)}")
    out(f"    {c('Enter', DIM)}  {c(skip_text, DIM)}")
    out()
    valid = {k.lower() for k, _, _ in options}
    while True:
        answer = _input(f"  {c('›', ACCENT)} {question}: ").strip().lower()
        if not answer or answer in valid:
            return answer
        out(c(f"    '{answer}' listede yok. Numarayı yaz ya da atlamak için yalnızca Enter'a bas.", WARN))


def offer_browser(url: str) -> None:
    """Bağlantıyı kopyalatmak yerine tarayıcıda açmayı teklif et."""
    if yes_no("Sayfayı tarayıcıda açayım mı?", default=True):
        try:
            _open_url(url)
        except Exception:
            warn("Tarayıcı açılamadı; adresi kendin aç.")


def _open_url(url: str) -> None:
    import webbrowser

    webbrowser.open(url)


def done(text: str) -> None:
    out(f"  {c('✓', OK, BOLD)} {text}")


def warn(text: str) -> None:
    out(f"  {c('!', WARN, BOLD)} {text}")


def fail(text: str) -> None:
    out(f"  {c('✗', BAD, BOLD)} {text}")


def para(*lines: str) -> None:
    for line in lines:
        out(f"  {line}")
    out()


# ---------------------------------------------------------------- adımlar


@dataclass
class Step:
    slug: str
    title: str
    run: Callable[[EnvFile], str]  # özet satırı döner ("" = atlandı)


def header(index: int, total: int, title: str) -> None:
    clear()
    dots = "".join(c("●", ACCENT) if i <= index else c("○", DIM) for i in range(1, total + 1))
    out()
    out(f"  {c('Mira', ACCENT, BOLD)} {c('kurulumu', BOLD)}{' ' * 6}{dots}  {c(f'{index}/{total}', DIM)}")
    out(f"  {c('─' * _rule_width(), DIM)}")
    out(f"  {c(title, BOLD)}")
    out()


# Kurulumda sunulan sağlayıcılar: en kolaydan başlayarak. Kimlikler mira.providers ile aynı.
AI_CHOICES = [
    ("1", "gemini", "Google Gemini", "önerilen: ücretsiz katman, Türkçesi iyi, doğal ses de açar"),
    ("2", "ollama", "Ollama", "internetsiz, bu bilgisayarda yerel model (güçlü ekran kartı ister)"),
    ("3", "anthropic", "Anthropic Claude", "ücretli, en dikkatli cevaplar"),
    ("4", "openai", "OpenAI (ChatGPT)", "ücretli"),
    ("5", "groq", "Groq", "ücretsiz katman, çok hızlı"),
    ("6", "openrouter", "OpenRouter", "tek anahtarla yüzlerce model"),
    ("7", "deepseek", "DeepSeek", "ucuz"),
    ("8", "mistral", "Mistral AI", ""),
    ("9", "xai", "xAI Grok", ""),
    ("n", "nvidia", "NVIDIA NIM", ""),
]


def _configured_ai() -> list[str]:
    from mira import providers

    return [p.label for pid, p in providers.PROVIDERS.items() if pid != "custom" and providers.is_configured(pid)]


def _test_provider(pid: str) -> dict:
    from mira import providers

    return asyncio.run(providers.test(pid))


def step_ai(env: EnvFile) -> str:
    para(
        "Mira'nın düşünmesi için bir yapay zekâ servisi gerekir. Bir tane yeter; istersen yedek de eklersin,",
        "biri çalışmazsa Mira ötekine geçer. Anahtar yalnızca bu bilgisayardaki .env dosyasına yazılır.",
    )
    have = _configured_ai()
    added: list[str] = []
    first_round = True
    while True:
        if not first_round:
            # Her denemede ekranı yeniden çiz: önceki denemenin çıktısı listeyi aşağı itmesin
            _redraw()
        first_round = False
        if have or added:
            done("Kayıtlı: " + ", ".join(dict.fromkeys(have + added)))
            out()
        pick = choose([(k, title, note) for k, _, title, note in AI_CHOICES], "Hangisini ekleyelim",
                      "atla (sonra Ayarlar > Yapay zekâ'dan da eklenir)" if not added and not have else "bitti, devam et")
        if not pick:
            break
        _, pid, title, _ = next(x for x in AI_CHOICES if x[0] == pick)
        if _add_provider(env, pid, title, first=not have and not added):
            added.append(title)
        out()
        more = "Yedek olarak bir sağlayıcı daha ekleyelim mi?" if added or have else "Başka bir sağlayıcı deneyelim mi?"
        if not yes_no(more):
            break
        out()
    if added:
        return "Yapay zekâ: " + ", ".join(added)
    if have:
        return "Yapay zekâ: " + ", ".join(have) + " (değişmedi)"
    warn("Yapay zekâ anahtarı girilmedi. Mira açılınca Ayarlar > Yapay zekâ'dan ekleyebilirsin.")
    return ""


def _add_provider(env: EnvFile, pid: str, title: str, first: bool) -> bool:
    from mira import providers

    p = providers.PROVIDERS[pid]
    out()
    if pid == "ollama":
        para("Ollama'yı ollama.com/download adresinden kurup bir model indirmen gerekir, ör:",
             c(f"ollama pull {p.model}", BOLD))
        model = ask("Model", p.model)
        env.set("OLLAMA_MODEL", model)
        env.set("OLLAMA_ENABLED", "true")
    else:
        out(f"  {title} anahtarını buradan alırsın: {c(p.key_url, ACCENT)}")
        offer_browser(p.key_url)
        out()
        key = ask_secret(f"{title} anahtarı")
        if not key:
            warn("Boş geçildi.")
            return False
        os.environ[f"{p.env_prefix}_API_KEY"] = key
    while True:
        out(c("    Deneniyor…", DIM))
        result = _test_provider(pid)
        if result.get("ok"):
            done(f"{title} çalışıyor ({result.get('model')}).")
            break
        fail(result.get("message") or result.get("error") or "Denenemedi.")
        out()
        retry_note = "Ollama'yı açtıktan sonra" if pid == "ollama" else "anahtarı tekrar yapıştır"
        what = choose([("1", "Yeniden dene", retry_note), ("2", "Yine de kaydet", "sonra düzeltirim")],
                      "Ne yapalım", "vazgeç, kaydetme")
        if what == "1":
            if pid == "ollama":
                continue
            key = ask_secret(f"{title} anahtarı")
            if key:
                os.environ[f"{p.env_prefix}_API_KEY"] = key
            continue
        if what == "2":
            break
        if pid == "ollama":
            env.set("OLLAMA_ENABLED", "false")
        else:
            os.environ.pop(f"{p.env_prefix}_API_KEY", None)
        return False
    if pid != "ollama":
        env.set(f"{p.env_prefix}_API_KEY", os.environ[f"{p.env_prefix}_API_KEY"])
    if first or not env.get("AI_PROVIDER"):
        env.set("AI_PROVIDER", pid)
    return True


VOICES = [("1", "tr-TR-EmelNeural", "Emel", "kadın sesi (önerilen)"), ("2", "tr-TR-AhmetNeural", "Ahmet", "erkek sesi")]


def step_voice(env: EnvFile) -> str:
    para("Mira cevaplarını sesli okur. Bu iki ses ücretsizdir ve anahtar istemez.")
    current = env.get("TTS_VOICE") or "tr-TR-EmelNeural"
    pick = choose([(k, name, note + (" · şu an bu" if vid == current else "")) for k, vid, name, note in VOICES],
                  "Ses", "olduğu gibi kalsın")
    summary = ""
    if pick:
        vid, name = next((v, n) for k, v, n, _ in VOICES if k == pick)
        env.set("TTS_VOICE", vid)
        done(f"Ses: {name}")
        summary = f"Ses: {name}"
    else:
        summary = "Ses: " + next((n for _, v, n, _ in VOICES if v == current), current)
    out()
    if env.get("GEMINI_API_KEY"):
        done("Gemini anahtarın var: canlı sohbet açık. Daha doğal Gemini seslerini Ayarlar > Ses'ten seçebilirsin.")
        return summary + " + Gemini sesleri"
    para("İstersen ücretsiz bir Gemini anahtarıyla daha doğal sesler ve kesintisiz canlı sohbet açılır.",
         c("Anahtar: https://aistudio.google.com/apikey", DIM))
    if yes_no("Gemini anahtarı ekleyelim mi?"):
        key = ask_secret("Gemini anahtarı")
        if key:
            env.set("GEMINI_API_KEY", key)
            done("Gemini sesleri açıldı.")
            return summary + " + Gemini sesleri"
    return summary


def step_city(env: EnvFile) -> str:
    para("Hava durumu ve sabah özeti için hangi şehirdesin?")
    current = env.get("DEFAULT_CITY") or "Istanbul"
    city = ask("Şehir", current)
    if city != current:
        env.set("DEFAULT_CITY", city)
    done(f"Şehir: {city}")
    return f"Şehir: {city}"


GOOGLE_LOGIN = "http://127.0.0.1:8765/api/google/login"


def step_google(env: EnvFile) -> str:
    para(
        "Gmail, Takvim, Görevler, Drive ve YouTube için Mira'yı Google hesabına bağlayabilirsin.",
        "Bunun için Google Cloud'da kendi küçük projeni açman gerekir (yaklaşık 5 dakika):",
        c("console.cloud.google.com > APIs & Services > Credentials > OAuth client ID > Desktop app", DIM),
        "Orada aldığın Client ID ve Client Secret'ı buraya yapıştırırsın.",
    )
    if env.get("GOOGLE_CLIENT_ID"):
        done("Google bilgileri zaten girilmiş.")
        if not yes_no("Değiştirmek ister misin?"):
            return "Google: kayıtlı"
    elif not yes_no("Şimdi kuralım mı?"):
        return ""
    offer_browser("https://console.cloud.google.com/apis/credentials")
    cid = ask("Client ID")
    if not cid:
        return ""
    if not cid.endswith(".apps.googleusercontent.com"):
        warn("Client ID genelde '.apps.googleusercontent.com' ile biter; yine de kaydettim, kontrol et.")
    secret = ask_secret("Client Secret")
    env.set("GOOGLE_CLIENT_ID", cid)
    if secret:
        env.set("GOOGLE_CLIENT_SECRET", secret)
    done("Kaydedildi. Mira açılınca hesabını bağla: " + GOOGLE_LOGIN)
    return "Google: bilgiler girildi. Mira açılınca hesabını bağla: " + GOOGLE_LOGIN


def step_spotify(env: EnvFile) -> str:
    para(
        "Spotify'ı Mira yönetsin istersen (Premium gerekir): developer.spotify.com/dashboard'da bir uygulama aç,",
        "Redirect URI olarak şunu yaz ve Client ID'yi buraya yapıştır:",
        c("http://127.0.0.1:8765/api/spotify/callback", ACCENT),
    )
    if env.get("SPOTIFY_CLIENT_ID"):
        done("Spotify Client ID zaten girilmiş.")
        return "Spotify: kayıtlı"
    if not yes_no("Şimdi kuralım mı?"):
        return ""
    offer_browser("https://developer.spotify.com/dashboard")
    cid = ask("Spotify Client ID")
    if not cid:
        return ""
    if not re.fullmatch(r"[0-9a-fA-F]{32}", cid):
        warn("Client ID 32 karakterlik bir koddur; yine de kaydettim, kontrol et.")
    env.set("SPOTIFY_CLIENT_ID", cid)
    done("Kaydedildi. Mira açılınca Ayarlar > Spotify'dan bir kez izin ver.")
    return "Spotify: Client ID girildi"


def step_phone(env: EnvFile) -> str:
    para(
        "Android uygulamasıyla telefondan konuşmak istersen Mira aynı Wi-Fi'de şifreli bir bağlantı açar.",
        "Gerekli gizli anahtarı ben üretirim. Telefona Mira uygulamasını kurman yeter; eşleştirme Mira açılınca yapılır.",
    )
    if env.get("MIRA_ACCESS_KEY") and env.get("LAN_HTTPS_PORT"):
        done("Telefon bağlantısı zaten açık.")
        return "Telefon: açık"
    if not yes_no("Telefon bağlantısını açalım mı?"):
        return ""
    if len(env.get("MIRA_ACCESS_KEY")) < 24:
        env.set("MIRA_ACCESS_KEY", secrets.token_urlsafe(32))
    if not env.get("LAN_HTTPS_PORT"):
        env.set("LAN_HTTPS_PORT", "8766")
    done("Açıldı. Mira başlayınca penceresinde telefon adresi ve eşleştirme bilgisi yazar.")
    return "Telefon: açık"


def _cloud_folders() -> list[str]:
    found = []
    onedrive = os.environ.get("OneDrive")
    if onedrive and Path(onedrive).exists():
        found.append("OneDrive")
    home = Path.home()
    if (home / "Google Drive").exists() or (home / "My Drive").exists():
        found.append("Google Drive")
    if (Path(os.environ.get("LOCALAPPDATA", "")) / "Dropbox" / "info.json").exists():
        found.append("Dropbox")
    return found


def step_backup(env: EnvFile) -> str:
    cloud = _cloud_folders()
    where = ("Bulunan bulut klasörü: " + ", ".join(cloud)) if cloud else "Bulut klasörü bulunamadı; Google'a bağlanırsan Drive'a yüklenir."
    para("Mira hafızasını (notlar, hatırlatıcılar, öğrendikleri) her gün yedekler.", c(where, DIM))
    names = {"local": "bu bilgisayar", "cloud": "bulut", "both": "ikisi birden"}
    current = env.get("BACKUP_MODE")
    pick = choose([("1", "Bu bilgisayar", ""), ("2", "Bulut", ""), ("3", "İkisi birden", "önerilen")], "Nereye",
                  f"olduğu gibi kalsın ({names.get(current, current)})" if current
                  else "otomatik: bulut klasörü varsa ikisi, yoksa bu bilgisayar")
    if not pick:
        return f"Yedek: {names.get(current, 'otomatik')}"
    mode = {"1": "local", "2": "cloud", "3": "both"}[pick]
    env.set("BACKUP_MODE", mode)
    if mode != "local" and not cloud:
        env.set("BACKUP_CLOUD", "gdrive")
        warn("Bulut için Google hesabını bağlaman gerekir; yedek Drive'daki 'Mira-Yedek' klasörüne gider.")
    done(f"Yedek: {names[mode]}")
    return f"Yedek: {names[mode]}"


def _startup_link() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Mira.lnk"


def _run_autostart(on: bool) -> bool:
    script = PROJECT_ROOT / "autostart.ps1"
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)] + ([] if on else ["-Off"])
    try:
        return subprocess.run(args, capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def step_autostart(env: EnvFile) -> str:
    link = _startup_link()
    is_on = bool(link and link.exists())
    para("Bilgisayar açılınca Mira kendiliğinden başlasın mı? Başlarsa arka planda sessizce bekler.",
         c("Şu an: " + ("açık" if is_on else "kapalı"), DIM))
    want = yes_no("Açılışta başlasın mı?", default=is_on)
    if want == is_on:
        return "Açılışta başlama: " + ("açık" if is_on else "kapalı")
    if _run_autostart(want):
        done("Açılışta başlayacak." if want else "Açılışta başlamayacak.")
    else:
        fail("Ayarlanamadı. Elle: .\\autostart.ps1" + ("" if want else " -Off"))
    return "Açılışta başlama: " + ("açık" if want else "kapalı")


STEPS = [
    Step("yapay-zeka", "Yapay zekâ", step_ai),
    Step("ses", "Ses", step_voice),
    Step("sehir", "Şehir", step_city),
    Step("google", "Google hesabı (isteğe bağlı)", step_google),
    Step("spotify", "Spotify (isteğe bağlı)", step_spotify),
    Step("telefon", "Telefon (isteğe bağlı)", step_phone),
    Step("yedek", "Yedek", step_backup),
    Step("acilis", "Açılışta başlatma", step_autostart),
]

# Ekran görüntüsü / test için: her adım bitip ekran temizlenmeden önce çağrılır
after_step: Callable[[str], None] = lambda slug: None
# O anki adımın başlığını yeniden çizer (adım içinde ekran temizlenince)
_redraw: Callable[[], None] = lambda: None


def welcome() -> bool:
    clear()
    out()
    out(f"  {c('Mira', ACCENT, BOLD)} {c('kurulumu', BOLD)}")
    out(f"  {c('─' * _rule_width(), DIM)}")
    para(
        "Merhaba! Birkaç kısa soruyla Mira'yı hazırlayalım. Her adımı Enter'a basarak atlayabilirsin;",
        "atladıklarını sonra web arayüzünün Ayarlar bölümünden ya da bu sihirbazı yeniden açarak yaparsın.",
    )
    for i, s in enumerate(STEPS, 1):
        out(f"    {c(str(i).rjust(2), ACCENT)}  {s.title}")
    out()
    para(c("Girdiğin anahtarlar ekranda görünmez ve yalnızca bu bilgisayarda saklanır.", DIM))
    answer = _input(f"  {c('›', ACCENT)} Başlamak için Enter, çıkmak için {c('q', BOLD)}: ").strip().lower()
    after_step("hosgeldin")
    return answer not in {"q", "çık", "cik", "quit"}


def summary(results: list[tuple[str, str]], offer_restart: bool = False) -> None:
    clear()
    out()
    out(f"  {c('Mira', ACCENT, BOLD)} {c('hazır', BOLD)}")
    out(f"  {c('─' * _rule_width(), DIM)}")
    for title, line in results:
        if line:
            done(line)
        else:
            out(f"  {c('–', DIM)} {c(title + ': atlandı', DIM)}")
    out()
    para(
        "Değiştirmek için: Mira'da Ayarlar, ya da bu sihirbaz: " + c(str(PROJECT_ROOT / "Ayarla.bat"), BOLD),
        "Mira'yı açıp kapatmak için masaüstündeki " + c("Mira", BOLD) + " kısayolunu kullan.",
    )
    if offer_restart:
        _offer_restart()
    after_step("ozet")


def _mira_running(port: int = 8765) -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def _start_mira() -> bool:
    """start.ps1'i gizli pencerede başlatır; o da eski Mira'yı kapatıp yenisini açar."""
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-File", str(PROJECT_ROOT / "start.ps1")]
    try:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(args, cwd=PROJECT_ROOT, creationflags=flags, close_fds=True)
        return True
    except OSError:
        return False


def _offer_restart() -> None:
    running = _mira_running()
    question = "Ayarların geçmesi için Mira'yı yeniden başlatayım mı?" if running else "Mira'yı şimdi başlatayım mı?"
    if not yes_no(question, default=True):
        return
    if _start_mira():
        done("Mira başlatılıyor; tarayıcı birazdan açılır.")
    else:
        fail("Başlatılamadı. Masaüstündeki Mira kısayolunu kullan.")


def run(env_path: Path | None = None, only: str | None = None, offer_restart: bool = False) -> int:
    _enable_ansi()
    env = EnvFile(env_path or PROJECT_ROOT / ".env")
    if secure_env_file(env.path):  # eski düz metin anahtarlar şifrelendi: satırları yeniden oku
        env = EnvFile(env.path)
    # Sağlayıcı modülü ortamdan okur: .env'deki değerler (yorum olmayanlar) ortama girsin
    for line in env.lines:
        m = re.match(r"^\s*([A-Z0-9_]+)\s*=(.*)$", line)
        if m and m.group(1) not in os.environ:
            os.environ[m.group(1)] = secret_store.unprotect(m.group(2).split(" #")[0].strip())
    steps = [s for s in STEPS if s.slug == only] if only else STEPS
    if only and not steps:
        out(f"Böyle bir adım yok: {only}. Adımlar: " + ", ".join(s.slug for s in STEPS))
        return 2
    if not only and not welcome():
        return 0
    results: list[tuple[str, str]] = []
    try:
        global _redraw
        for s in steps:
            _redraw = lambda s=s: header(STEPS.index(s) + 1, len(STEPS), s.title)
            _redraw()
            results.append((s.title, s.run(env)))
            after_step(s.slug)
            if not only:
                _input(c("\n  Devam etmek için Enter… ", DIM))
    except (KeyboardInterrupt, EOFError):
        out()
        warn("Kurulum yarıda bırakıldı. O ana kadar girdiklerin kaydedildi; kalanını Ayarla.bat ile sürdürebilirsin.")
        return 1
    if not only:
        summary(results, offer_restart)
    elif offer_restart:
        out()
        _offer_restart()
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Mira kolay kurulum sihirbazı")
    parser.add_argument("--adim", help="yalnızca bu adım: " + ", ".join(s.slug for s in STEPS))
    # Kur.bat içinden çağrılınca Mira'yı kurulum betiği başlatır; burada sorma
    parser.add_argument("--kurulum-icinde", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not sys.stdin.isatty():
        print("Kurulum sihirbazı bir terminal penceresinde çalışır (soru sorar). Atlandı.")
        return
    sys.exit(run(only=args.adim, offer_restart=not args.kurulum_icinde))


if __name__ == "__main__":
    main()
