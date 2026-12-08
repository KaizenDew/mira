from __future__ import annotations

import asyncio
import base64
import binascii
import html
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware

from mira import (
    app_update,
    backup,
    cloud_backup,
    data_protect,
    handoff,
    live,
    live_tts,
    logfile,
    model_health,
    model_speed,
    pc_update,
    phone_control,
    proactive,
    providers,
    recall,
    screen_coach,
    secret_store,
)
from mira.brain import MiraBrain
from mira.config import PROJECT_ROOT, Settings, load_settings, secure_env_file
from mira.eklenti import yonetici as eklenti_yonetici
from mira.mcp_client import manager as mcp_manager
from mira.memory import MemoryStore
from mira.phone_control import PhoneControl
from mira.remote_access import RemoteAccessMiddleware
from mira.scheduler import ReminderScheduler
from mira.security import SAFE_METHODS, OriginPolicy
from mira.tools import google
from mira.tools import web as web_tools
from mira.tools.media import media_control
from mira.tools.spotify import (
    build_pkce_auth_url,
    disconnect_spotify_api,
    exchange_pkce_code,
    spotify_status,
)
from mira.tools.system import get_system_status, launch_work_profile, peek_cached
from mira.voice import (
    ELEVENLABS_VOICES,
    GEMINI_TTS_CHUNK_CHARS,
    GEMINI_TTS_MODELS,
    GEMINI_VOICES,
    VOICE_PRESETS,
    SentenceBuffer,
    gemini_voice_notice,
    synthesize_speech_audio,
    synthesize_speech_b64,
    voice_for_language,
)
from mira.web_login import COOKIE_NAME, SESSION_SECONDS, WebLogin, client_key

WEB_DIST_DIR = PROJECT_ROOT / "web" / "dist"
log = logging.getLogger("mira.server")


def _login_html(error: str = "", disabled: bool = False) -> str:
    """Evin dışından tarayıcı girişi. Dış kaynak yüklemez; tek dosya."""
    if disabled:
        form = (
            "<p class='m'>Tarayıcıdan uzak giriş henüz açılmadı.</p>"
            "<p class='m'>Bilgisayarda şifre belirle:<br><code>.venv\\Scripts\\python.exe -m mira.web_login</code></p>"
        )
    else:
        err = f"<p class='e' role='alert'>{html.escape(error)}</p>" if error else ""
        form = (
            "<form method='post' action='/login'>"
            "<label for='p'>Şifre</label>"
            "<input id='p' name='password' type='password' autocomplete='current-password' required autofocus>"
            f"{err}<button type='submit'>Giriş yap</button></form>"
        )
    return (
        "<!doctype html><html lang='tr'><head><meta charset='utf-8'><title>Mira · Giriş</title>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'>"
        "<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#07090e;color:#e9eef6;"
        "font:16px/1.5 'Segoe UI',system-ui,sans-serif}main{width:min(340px,88vw)}h1{font-weight:500;margin:0 0 4px}"
        ".m{color:#8c96a8;margin:0 0 20px}label{display:block;font-size:14px;color:#8c96a8;margin-bottom:6px}"
        "input{box-sizing:border-box;width:100%;padding:12px 14px;border-radius:12px;border:1px solid #273042;"
        "background:#0f141e;color:inherit;font:inherit}input:focus{outline:2px solid #e8a36a;outline-offset:1px}"
        "button{margin-top:16px;width:100%;padding:12px;border:0;border-radius:12px;background:#e8a36a;color:#1c1007;"
        "font:inherit;font-weight:600;cursor:pointer}.e{color:#ff8a7a;margin:10px 0 0}code{color:#e8a36a}</style>"
        "</head><body><main><h1>Mira</h1><p class='m'>Evin dışından giriş</p>"
        f"{form}</main></body></html>"
    )
# Onay penceresi bu süre içinde yanıtlanmazsa işlem reddedilmiş sayılır
APPROVAL_TIMEOUT_SECONDS = 60.0


class ConnectionHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.kinds: dict[WebSocket, str] = {}  # "phone" ya da "pc" (web arayüzü, masaüstü sesi)
        self.last_seen: dict[WebSocket, float] = {}  # bağlantıdan en son mesaj gelen an

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)
        self.kinds[ws] = "pc"
        self.last_seen[ws] = time.monotonic()

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)
        self.kinds.pop(ws, None)
        self.last_seen.pop(ws, None)

    def touch(self, ws: WebSocket) -> None:
        if ws in self.clients:
            self.last_seen[ws] = time.monotonic()

    def set_kind(self, ws: WebSocket, client: str) -> None:
        if ws in self.clients:
            self.kinds[ws] = "phone" if client == "phone" else "pc"
            self.touch(ws)

    def devices(self) -> dict[str, int]:
        out = {"phone": 0, "pc": 0}
        for kind in self.kinds.values():
            out[kind] = out.get(kind, 0) + 1
        return out

    async def send_to(self, kind: str, payload: dict[str, Any]) -> int:
        """Bilgisayar sekmelerinin hepsine; telefon komutlarını ise yalnızca en son etkin telefona gönderir.

        Telefon komutu (fener, ses, arama) her telefon bağlantısına gidince ağ değişiminden kalan eski bir
        bağlantı ya da ikinci bir cihaz aynı komutu bir kez daha çalıştırıyordu (2026-12-01 testi).
        """
        targets = [w for w, k in list(self.kinds.items()) if k == kind]
        if kind == "phone" and len(targets) > 1:
            targets = [max(targets, key=lambda w: self.last_seen.get(w, 0.0))]
        delivered = 0
        for ws in targets:
            try:
                await ws.send_json(payload)
                delivered += 1
            except Exception:
                self.disconnect(ws)
        return delivered

    async def broadcast(self, payload: dict[str, Any]) -> int:
        """Mesajın ulaştığı istemci sayısını döner (0 = kimse almadı)."""
        dead: list[WebSocket] = []
        delivered = 0
        for ws in list(self.clients):
            try:
                await ws.send_json(payload)
                delivered += 1
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)
        return delivered


# Sohbete eklenen görseller: en fazla 4 tane, her biri ~5 MB (tarayıcı göndermeden önce küçültür)
MAX_IMAGES = 4
MAX_IMAGE_CHARS = 7_000_000
_IMAGE_URL = re.compile(r"^data:image/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$")


_IMAGE_MAGIC = {
    "png": (bytes.fromhex("89504e470d0a1a0a"),),
    "jpeg": (bytes.fromhex("ffd8ff"),),
    "jpg": (bytes.fromhex("ffd8ff"),),
    "gif": (b"GIF87a", b"GIF89a"),
    "webp": (b"RIFF",),
}


def _image_bytes_ok(data_url: str) -> bool:
    """Bildirilen türle dosyanın ilk baytları uyuşuyor mu? Bozuk görsel modele gidip 400 döndürmesin."""
    head, _, b64 = data_url.partition(",")
    kind = head[len("data:image/") :].split(";", 1)[0].lower()
    try:
        start = base64.b64decode("".join(b64[:64].split()) + "==", validate=False)[:12]
    except (ValueError, binascii.Error):
        return False
    if kind == "webp" and start[8:12] != b"WEBP":
        return False
    return any(start.startswith(m) for m in _IMAGE_MAGIC.get(kind, ()))


def clean_images(raw: Any) -> tuple[list[str], str]:
    """İstemciden gelen görsel listesini doğrular: (görseller, hata mesajı)."""
    if not raw:
        return [], ""
    if not isinstance(raw, list):
        return [], "Görseller liste olarak gönderilmeli."
    if len(raw) > MAX_IMAGES:
        return [], f"Bir mesajda en fazla {MAX_IMAGES} görsel gönderilebilir."
    out = []
    for item in raw:
        if (
            not isinstance(item, str)
            or len(item) > MAX_IMAGE_CHARS
            or not _IMAGE_URL.match(item[:64] + "A")
            or not _image_bytes_ok(item)
        ):
            return [], "Görsel okunamadı: PNG, JPEG, WEBP ya da GIF olmalı ve 5 MB'ı geçmemeli."
        out.append(item)
    return out, ""


# Tek istekte seslendirilecek en uzun metin (çok uzun metin ses servisini dakikalarca meşgul eder)
MAX_TTS_CHARS = 4000


class TTSRequest(BaseModel):
    text: str = Field(max_length=MAX_TTS_CHARS)
    voice: str | None = None


class ClientErrorReport(BaseModel):
    message: str = Field(default="", max_length=500)
    stack: str = Field(default="", max_length=2000)
    component: str = Field(default="", max_length=1500)


class SpotifyClientIdRequest(BaseModel):
    client_id: str = ""


class VoiceSettingsRequest(BaseModel):
    # None = bu alana dokunma; "" = kayıtlı değeri sil
    gemini_api_key: str | None = None
    elevenlabs_api_key: str | None = None
    local_tts_url: str | None = None


# İstek gövdeleri modül düzeyinde durmalı: create_app içinde tanımlanınca FastAPI onları sorgu parametresi sanır (422)
class RoutineRequest(BaseModel):
    name: str
    prompt: str
    triggers: list[str] | None = None


class ProviderRequest(BaseModel):
    provider: str | None = None
    api_key: str | None = None
    model: str | None = None
    vision_model: str | None = None
    base_url: str | None = None
    primary: str | None = None
    fallbacks: str | None = None
    code_provider: str | None = None
    vision_provider: str | None = None
    summary_provider: str | None = None


class ProactiveRequest(BaseModel):
    enabled: bool | None = None
    sources: list[str] | None = None
    quiet: str | None = None
    lead_minutes: int | None = None


class WatchRequest(BaseModel):
    goal: str = ""
    minutes: int = 20


class HandoffRequest(BaseModel):
    target: str = ""
    what: str = "auto"
    url: str = ""


class BackupSettingsRequest(BaseModel):
    mode: str = "auto"
    cloud: str = "auto"
    cloud_dir: str | None = None


class ProfileRequest(BaseModel):
    name: str
    apps: list[str]
    urls: list[str] = []
    description: str = ""


_ENV_FORBIDDEN = ("\r", "\n", "\x00")


def _upsert_env_var(key: str, value: str) -> None:
    """.env içindeki anahtarı günceller; dosya yoksa oluşturur. Hata olursa OSError fırlatır.

    Değerde satır sonu olamaz: yoksa tek bir alana yazılan metin .env'e yeni ayarlar ekleyebilirdi.
    Gizli değişkenler (API anahtarı, jeton, client secret) Windows'un kullanıcı şifrelemesiyle
    `dpapi:...` olarak yazılır; os.environ'a düz değeri çağıran koyar.
    """
    if any(ch in value for ch in _ENV_FORBIDDEN):
        raise ValueError(f"{key} değeri satır sonu içeremez")
    env_path = PROJECT_ROOT / ".env"
    lines = env_path.read_text(encoding="utf-8-sig").splitlines() if env_path.exists() else []
    stored = secret_store.env_value_for_file(key, value)
    updated = False
    out: list[str] = []
    for line in lines:
        if line.strip().startswith(f"{key}=") or line.strip().startswith(f"# {key}="):
            out.append(f"{key}={stored}")
            updated = True
        else:
            out.append(line)
    if not updated:
        out.append(f"{key}={stored}")
    secret_store.write_text_atomic(env_path, "\n".join(out) + "\n")


class _HashedAssets(StaticFiles):
    """Vite dosya adlarına içeriğin özetini koyar (index-DB0f4oFj.js): ad değişmeden içerik değişmez,
    tarayıcı bu dosyaları bir daha sormadan önbellekten kullanabilir. index.html önbelleğe alınmaz."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def create_app(settings: Settings | None = None, brain_override: MiraBrain | None = None) -> FastAPI:
    cfg = settings or load_settings()
    logfile.setup(cfg.data_dir)
    memory = MemoryStore(cfg.db_path)
    brain = brain_override or MiraBrain(cfg, memory)
    hub = ConnectionHub()
    scheduler = ReminderScheduler(memory, cfg, hub.broadcast, listeners=lambda: len(hub.clients))

    started_at = time.time()

    async def summarize_job() -> None:
        if not app.state.background_jobs:
            return
        cands = brain.candidates("summary") if hasattr(brain, "candidates") else []
        if cands:
            pid, client, model = cands[0]
            await recall.summarize_pending(memory, client, model, provider=pid)
            await recall.extract_memories(memory, client, model, provider=pid)

    async def speak_text(text: str) -> tuple[str, str]:
        return await synthesize_speech_b64(
            text,
            cfg.tts_voice,
            cfg.tts_rate,
            gemini_api_key=runtime_tts["gemini_api_key"],
            elevenlabs_api_key=runtime_tts["elevenlabs_api_key"],
            elevenlabs_voice_id=cfg.elevenlabs_voice_id,
            local_tts_url=runtime_tts["local_tts_url"],
        )

    notifier = proactive.Proactive(memory, cfg, hub.broadcast, lambda: len(hub.clients), speak_text)

    async def proactive_job() -> None:
        if app.state.background_jobs:
            await notifier.tick()

    async def announce(text: str) -> None:
        audio_b64, mime = "", "audio/mpeg"
        try:
            audio_b64, mime = await speak_text(text)
        except Exception as exc:
            log.warning("Araya girme sesi üretilemedi: %s", exc)
        await hub.broadcast({"type": "interject", "text": text, "audio_b64": audio_b64, "audio_mime": mime})

    async def _no_vision(prompt: str, jpeg_b64: str) -> str:
        return ""

    coach = screen_coach.ScreenCoach(
        getattr(brain, "ask_vision", _no_vision), announce, on_state=lambda on: hud_state.update(screen=on, screen_rect=None)
    )

    async def tool_watch_start(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        if not hasattr(brain, "candidates") or not brain.candidates("vision"):
            return {"ok": False, "error": "Ekranı görebilen bir yapay zekâ ayarlı değil (Gemini, Claude, OpenAI ya da görebilen yerel bir model)."}
        if ctx.get("from_phone") and ctx.get("on_phone"):
            return {"ok": False, "error": "Ekran izleme bilgisayarın ekranı içindir; telefondan istenince 'bilgisayarda' demelisin."}
        return await coach.start(str(args.get("goal", "")), int(args.get("minutes") or 20))

    async def tool_watch_stop(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        return await coach.stop()

    phone = PhoneControl(hub.send_to)

    async def tool_phone_control(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        return await phone.run(args)

    async def tool_handoff(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        return await handoff.handoff(args, bool(ctx.get("from_phone")), memory, cfg, hub.send_to, web_tools.open_url, speak_text)

    if hasattr(brain, "extra_tools"):
        brain.extra_tools.update(
            {
                "watch_screen_start": tool_watch_start,
                "watch_screen_stop": tool_watch_stop,
                "handoff": tool_handoff,
                "phone_control": tool_phone_control,
            }
        )

    async def backup_job() -> None:
        if app.state.background_jobs:
            await backup.run_backup_if_due(cfg)

    async def prune_job() -> None:
        await asyncio.to_thread(memory.prune_stats)

    mcp_path = os.getenv("MCP_CONFIG", "").strip()
    mcp_manager.configure(
        Path(mcp_path).expanduser() if mcp_path else cfg.data_dir / "mcp.json", cfg.data_dir / "logs"
    )

    plugin_dir = os.getenv("EKLENTI_DIR", "").strip()
    eklenti_yonetici.configure(Path(plugin_dir).expanduser() if plugin_dir else PROJECT_ROOT / "eklentiler")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        scheduler.start()
        await eklenti_yonetici.load_async()
        # MCP sunucuları arka planda açılır; yavaş bir sunucu Mira'nın açılışını bekletmez
        mcp_start = asyncio.create_task(mcp_manager.start())
        scheduler.every(10 * 60, summarize_job, "summarize_history", first_delay=90)
        scheduler.every(60 * 60, backup_job, "backup_data", first_delay=120)
        scheduler.every(24 * 60 * 60, prune_job, "prune_stats", first_delay=300)
        scheduler.every(60, proactive_job, "proactive", first_delay=45)
        # Gemini Live istemcisini arka planda hazırla: ilk "Hey Mira" 2-3 sn beklemesin
        warm = asyncio.create_task(asyncio.to_thread(live.warm_up, runtime_tts["gemini_api_key"])) if app.state.live_connect is None else None
        try:
            yield
        finally:
            await coach.stop()
            if not mcp_start.done():
                mcp_start.cancel()
            await mcp_manager.stop()
            await asyncio.to_thread(eklenti_yonetici.close)
            scheduler.shutdown()
            if warm and not warm.done():
                warm.cancel()

    app = FastAPI(title=f"{cfg.assistant_name} — Kişisel AI Asistan", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    policy = OriginPolicy(cfg.host, cfg.port)

    # Yerel olmayan istekler erişim anahtarı (telefon) ya da tarayıcı oturumu gösterir. Aşağıdaki
    # Host/Origin denetimi bunun dışında kalır: sonra eklenen ara katman önce çalışır.
    web_login = WebLogin(cfg.data_dir)
    app.state.web_login = web_login
    app.add_middleware(RemoteAccessMiddleware, web_login=web_login)
    # Arayüz dosyaları telefona (Wi-Fi ya da tünel) sıkıştırılarak gider: 323 KB'lık JS ~100 KB olur.
    # Zaten sıkıştırılmış biçimler (ses, resim, APK) olduğu gibi kalır; APK'nın indirme ilerlemesi bozulmaz.
    app.add_middleware(
        GZipMiddleware,
        minimum_size=4096,  # küçük API cevaplarını sıkıştırmak kazandırmaz, işlemci harcar
        compresslevel=6,
        exclude_content_types=(*DEFAULT_EXCLUDED_CONTENT_TYPES, "application/vnd.android.package-archive"),
    )

    @app.get("/login", include_in_schema=False)
    async def login_page(request: Request):
        if not web_login.enabled:
            return HTMLResponse(_login_html(disabled=True), status_code=503, headers={"Cache-Control": "no-store"})
        return HTMLResponse(_login_html(), headers={"Cache-Control": "no-store"})

    @app.post("/login", include_in_schema=False)
    async def login_submit(request: Request):
        key = client_key(request.scope)
        if not web_login.enabled:
            return HTMLResponse(_login_html(disabled=True), status_code=503)
        if not web_login.throttle.allowed(key):
            return HTMLResponse(_login_html("Çok fazla hatalı deneme. Biraz sonra tekrar dene."), status_code=429)
        body = (await request.body())[:4096].decode("utf-8", "replace")
        password = parse_qs(body).get("password", [""])[0]
        # scrypt bilerek yavaş: olay döngüsünü bekletme
        if not await asyncio.to_thread(web_login.check_password, password):
            web_login.throttle.failed(key)
            log.warning("Mira tarayıcı girişi: hatalı şifre (%s)", key)
            return HTMLResponse(_login_html("Şifre yanlış."), status_code=401)
        web_login.throttle.succeeded(key)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            COOKIE_NAME, web_login.issue(), max_age=SESSION_SECONDS, httponly=True, secure=True, samesite="strict", path="/"
        )
        return response

    @app.post("/logout", include_in_schema=False)
    async def logout(request: Request):
        web_login.revoke(web_login.request_token(request.scope))
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(COOKIE_NAME, path="/", secure=True, httponly=True, samesite="strict")
        return response

    @app.middleware("http")
    async def _origin_guard(request: Request, call_next):
        if not policy.host_ok(request.headers.get("host")):
            return JSONResponse({"error": "Geçersiz Host başlığı"}, status_code=403)
        if request.method not in SAFE_METHODS and not policy.origin_ok(request.headers.get("origin")):
            return JSONResponse({"error": "Bu kaynaktan gelen isteklere izin verilmiyor"}, status_code=403)
        return await call_next(request)

    app.state.settings = cfg
    app.state.memory = memory
    app.state.brain = brain
    app.state.live_connect = None  # testler sahte Gemini Live bağlantısı verir
    app.state.screen_watcher = None  # testler sahte ekran yakalayıcı verir
    app.state.background_jobs = True  # testler özet/yedek işlerini kapatır
    runtime_tts = {
        "gemini_api_key": cfg.gemini_api_key,
        "elevenlabs_api_key": cfg.elevenlabs_api_key,
        "local_tts_url": cfg.local_tts_url,
    }

    def _build_voice_list() -> tuple[list[dict[str, str]], str]:
        voices: list[dict[str, str]] = []
        if runtime_tts["gemini_api_key"]:
            voices.extend(GEMINI_VOICES)
        if runtime_tts["elevenlabs_api_key"]:
            voices.extend(ELEVENLABS_VOICES)
        if runtime_tts["local_tts_url"]:
            voices.append({"id": "local", "label": "★ Yerel Türkçe TTS (Freya/Chatterbox)"})
        voices.extend(VOICE_PRESETS)
        default_v = voices[0]["id"] if (runtime_tts["gemini_api_key"] or runtime_tts["elevenlabs_api_key"] or runtime_tts["local_tts_url"]) else cfg.tts_voice
        return voices, default_v

    assets_dir = WEB_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", _HashedAssets(directory=str(assets_dir)), name="assets")

    @app.get("/")
    async def index():
        dist_index = WEB_DIST_DIR / "index.html"
        if dist_index.exists():
            # index.html önbelleğe alınmaz: yeni derlemenin dosya adları her yenilemede görünsün
            return FileResponse(dist_index, headers={"Cache-Control": "no-cache"})
        return HTMLResponse(
            "<html><body style='font-family:Segoe UI;background:#050a14;color:#e2e8f0;padding:40px'>"
            "<h2>Mira React HUD henüz derlenmemiş</h2>"
            "<p>PowerShell'de <code>.\\setup.ps1</code> veya <code>cd web; npm install; npm run build</code> çalıştırıp sayfayı yenile.</p>"
            "</body></html>",
            status_code=503,
        )

    @app.get("/api/config")
    async def api_config():
        voices, default_voice = _build_voice_list()
        cands = brain.candidates("chat") if hasattr(brain, "candidates") else []
        active = cands[0] if cands else ("nvidia", None, cfg.nvidia_model)
        return {
            "assistant_name": cfg.assistant_name,
            "model": active[2],
            "provider": active[0],
            "vision_model": cfg.nvidia_vision_model,
            "has_api_key": brain.has_model() if hasattr(brain, "has_model") else cfg.has_api_key,
            "has_gemini_tts": bool(runtime_tts["gemini_api_key"]),
            "has_elevenlabs": bool(runtime_tts["elevenlabs_api_key"]),
            "has_local_tts": bool(runtime_tts["local_tts_url"]),
            "security_mode": cfg.security_mode,
            "tts_voice": default_voice,
            "voices": voices,
            "enable_thinking": cfg.enable_thinking,
            "data_dir": str(cfg.data_dir),
            "default_city": cfg.default_city,
            # Gemini Live: anahtar var ve dinlenmede olmayan bir model kaldıysa
            "has_gemini_live": live.is_available(cfg, runtime_tts["gemini_api_key"]),
        }

    @app.get("/api/hints")
    async def api_hints():
        """Arayüzdeki küçük uyarılar: seçili model yavaş mı, bilgisayar uygulamasının yenisi çıktı mı."""
        cands = brain.candidates("chat") if hasattr(brain, "candidates") else []
        labeled = [
            (pid, providers.PROVIDERS[pid].label if pid in providers.PROVIDERS else pid, model) for pid, _c, model in cands
        ]
        slow = model_speed.slow_model_hint(memory, labeled)
        update = await asyncio.to_thread(pc_update.status, cfg.data_dir)
        return {"slow_model": slow, "update": update}

    @app.get("/api/app/latest")
    async def api_app_latest():
        """Telefon uygulamasının bilgisayarda hazır bekleyen son sürümü."""
        return await asyncio.to_thread(app_update.latest)

    @app.get("/api/app/apk")
    async def api_app_apk():
        path = app_update.apk_path()
        if path is None:
            return JSONResponse({"error": "Bilgisayarda derlenmiş telefon uygulaması yok."}, status_code=404)
        return FileResponse(
            path,
            media_type="application/vnd.android.package-archive",
            filename="Mira.apk",
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/voice-settings")
    async def api_voice_settings(req: VoiceSettingsRequest):
        fields = {
            "gemini_api_key": ("GEMINI_API_KEY", req.gemini_api_key),
            "elevenlabs_api_key": ("ELEVENLABS_API_KEY", req.elevenlabs_api_key),
            "local_tts_url": ("LOCAL_TTS_URL", req.local_tts_url),
        }
        not_saved: list[str] = []
        for env_key, value in fields.values():
            if value is not None and any(ch in value for ch in _ENV_FORBIDDEN):
                return JSONResponse({"ok": False, "error": f"{env_key} satır sonu içeremez."}, status_code=400)
        for field, (env_key, value) in fields.items():
            if value is None:
                continue  # gönderilmeyen alan kayıtlı değeri silmez
            runtime_tts[field] = value.strip()
            if field == "gemini_api_key" and runtime_tts[field]:
                asyncio.create_task(asyncio.to_thread(live.warm_up, runtime_tts[field]))
            try:
                _upsert_env_var(env_key, runtime_tts[field])
            except OSError:
                not_saved.append(env_key)
        voices, default_voice = _build_voice_list()
        return {
            "ok": True,
            "warning": (
                f".env dosyasına yazılamadı ({', '.join(not_saved)}); ayar yalnızca bu oturum için geçerli."
                if not_saved
                else ""
            ),
            "has_gemini_tts": bool(runtime_tts["gemini_api_key"]),
            "has_elevenlabs": bool(runtime_tts["elevenlabs_api_key"]),
            "has_local_tts": bool(runtime_tts["local_tts_url"]),
            "voices": voices,
            "default_voice": default_voice,
        }

    @app.post("/api/media/{action}")
    async def api_media(action: str):
        return await asyncio.to_thread(media_control, action)

    @app.get("/api/spotify/status")
    async def api_spotify_status():
        return await spotify_status(cfg)

    @app.get("/api/spotify/login")
    async def api_spotify_login():
        res = build_pkce_auth_url(cfg)
        if not res.get("ok"):
            return JSONResponse(res, status_code=400)
        return RedirectResponse(res["auth_url"])

    @app.get("/api/spotify/callback")
    async def api_spotify_callback(code: str = "", state: str = "", error: str = ""):
        if error:
            return HTMLResponse(f"<h3>Spotify bağlantısı iptal edildi: {html.escape(error)}</h3>", status_code=400)
        if not code or not state:
            return HTMLResponse("<h3>Eksik Spotify OAuth parametreleri.</h3>", status_code=400)
        res = await exchange_pkce_code(cfg, code, state)
        if not res.get("ok"):
            return HTMLResponse(f"<h3>Spotify bağlantısı başarısız: {html.escape(str(res.get('error')))}</h3>", status_code=400)
        return HTMLResponse(
            "<html><body style='background:#0b101b;color:#e6f1ff;font-family:sans-serif;padding:40px;text-align:center'>"
            "<h2 style='color:#1ed760'>Spotify Mira'ya başarıyla bağlandı!</h2>"
            "<p>Bu sekmeyi kapatıp Mira'dan doğrudan şarkı çalabilirsin.</p>"
            "</body></html>"
        )

    @app.post("/api/spotify/client-id")
    async def api_spotify_client_id(req: SpotifyClientIdRequest):
        cid = req.client_id.strip()
        if not re.fullmatch(r"[0-9a-fA-F]{32}", cid):
            return JSONResponse({"ok": False, "error": "Client ID 32 karakterlik bir kod olmalı."}, status_code=400)
        os.environ["SPOTIFY_CLIENT_ID"] = cid  # çalışırken hemen geçerli olur
        try:
            _upsert_env_var("SPOTIFY_CLIENT_ID", cid)
            warning = ""
        except OSError:
            warning = ".env dosyasına yazılamadı; Client ID yalnızca bu oturum için geçerli."
        return {"ok": True, "redirect_uri": cfg.spotify_redirect_uri, "warning": warning}

    @app.post("/api/spotify/disconnect")
    async def api_spotify_disconnect():
        return disconnect_spotify_api(cfg)

    @app.get("/api/google/status")
    async def api_google_status():
        return google.google_status(cfg)

    @app.get("/api/google/login")
    async def api_google_login():
        res = google.build_auth_url(cfg)
        if not res.get("ok"):
            return JSONResponse(res, status_code=400)
        return RedirectResponse(res["auth_url"])

    @app.get("/api/google/callback")
    async def api_google_callback(code: str = "", state: str = "", error: str = ""):
        if error:
            return HTMLResponse(f"<h3>Google bağlantısı iptal edildi: {html.escape(error)}</h3>", status_code=400)
        if not code or not state:
            return HTMLResponse("<h3>Eksik Google OAuth parametreleri.</h3>", status_code=400)
        res = await google.exchange_code(cfg, code, state)
        if not res.get("ok"):
            return HTMLResponse(f"<h3>Google bağlantısı başarısız: {html.escape(str(res.get('error')))}</h3>", status_code=400)
        warning = (
            "<p style='color:#fbbf24'>Bazı izinleri işaretlemedin; ilgili özellikler çalışmaz. Tekrar giriş yapabilirsin.</p>"
            if res.get("missing_scopes")
            else ""
        )
        return HTMLResponse(
            "<html><head><meta charset='utf-8'></head>"
            "<body style='background:#0b101b;color:#e6f1ff;font-family:sans-serif;padding:40px;text-align:center'>"
            "<h2 style='color:#60a5fa'>Google Mira'ya bağlandı!</h2>"
            f"{warning}<p>Bu sekmeyi kapatabilirsin.</p></body></html>"
        )

    @app.post("/api/google/disconnect")
    async def api_google_disconnect():
        return google.disconnect(cfg)

    # ---------- Masaüstü mini HUD ----------
    # Dinleme ve konuşma tarayıcıda olur; tarayıcı durumunu buraya bildirir,
    # masaüstündeki küçük HUD penceresi (mira.desktop_hud) bunu okur.
    hud_state: dict[str, Any] = {"phase": "idle", "text": "", "level": 0.0, "wake": False, "screen": False, "screen_rect": None, "ts": 0.0}
    hud_phases = {"idle", "listening", "thinking", "writing", "working", "speaking"}

    @app.get("/api/hud")
    async def api_hud():
        state = dict(hud_state)
        state["age"] = round(time.time() - state["ts"], 2) if state["ts"] else None
        state["clients"] = len(hub.clients)
        state["assistant_name"] = cfg.assistant_name
        return state

    @app.post("/api/hud/command/{action}")
    async def api_hud_command(action: str):
        if action not in {"hush", "mic", "open"}:
            return JSONResponse({"error": "Bilinmeyen komut"}, status_code=400)
        await hub.broadcast({"type": "hud_command", "action": action})
        return {"ok": True, "clients": len(hub.clients)}

    @app.get("/api/status")
    async def api_status():
        fresh = peek_cached("system_status", 2.5)
        return fresh if fresh is not None else await asyncio.to_thread(get_system_status)

    @app.get("/api/stats")
    async def api_stats(days: int = 7):
        stats = await asyncio.to_thread(memory.usage_stats, days)
        stats["backup"] = await asyncio.to_thread(backup.status, None, google.is_connected(cfg), cfg)
        stats["server"] = {
            "uptime_s": int(time.time() - started_at),
            "clients": len(hub.clients),
            "model": cfg.nvidia_model,
            "security_mode": cfg.security_mode,
            "google": google.is_connected(cfg),
        }
        return stats

    @app.get("/api/backup")
    async def api_backup_status():
        return await asyncio.to_thread(backup.status, None, google.is_connected(cfg), cfg)

    @app.post("/api/backup")
    async def api_backup_now():
        return await backup.run_backup(cfg)

    @app.post("/api/backup/settings")
    async def api_backup_settings(req: BackupSettingsRequest):
        if req.mode not in cloud_backup.MODES or req.cloud not in {"auto", "folder", "gdrive"}:
            return JSONResponse({"ok": False, "error": "Geçersiz yedek ayarı"}, status_code=400)
        updates = {"BACKUP_MODE": req.mode, "BACKUP_CLOUD": req.cloud}
        if req.cloud_dir is not None:
            updates["BACKUP_CLOUD_DIR"] = req.cloud_dir.strip()
        try:
            for k, v in updates.items():
                _upsert_env_var(k, v)
                os.environ[k] = v
        except (OSError, ValueError) as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        return {"ok": True, **(await asyncio.to_thread(backup.status, None, google.is_connected(cfg), cfg))}

    # ---- Yapay zekâ sağlayıcıları
    @app.get("/api/providers")
    async def api_providers():
        return providers.describe()

    @app.post("/api/providers")
    async def api_providers_save(req: ProviderRequest):
        try:
            updates = providers.env_updates(req.model_dump(exclude_none=True))
            for key, value in updates.items():
                _upsert_env_var(key, value)
                os.environ[key] = value
        except (OSError, ValueError) as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        return {"ok": True, **providers.describe()}

    @app.post("/api/providers/{pid}/test")
    async def api_providers_test(pid: str):
        return await providers.test(pid)

    # ---- Eklentiler (eklentiler/ klasöründeki Python dosyaları)
    @app.get("/api/eklentiler")
    async def api_plugins():
        return eklenti_yonetici.status()

    @app.post("/api/eklentiler/reload")
    async def api_plugins_reload():
        await eklenti_yonetici.load_async()
        return eklenti_yonetici.status()

    @app.post("/api/eklentiler/open")
    async def api_plugins_open():
        folder = eklenti_yonetici.folder
        if folder is None:
            return JSONResponse({"ok": False, "error": "Eklenti klasörü ayarlı değil."}, status_code=400)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))  # type: ignore[attr-defined]  # yalnızca Windows
        except (OSError, AttributeError) as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        return {"ok": True, **eklenti_yonetici.status()}

    # ---- MCP bağlantıları (başkalarının yazdığı araç sunucuları)
    @app.get("/api/mcp")
    async def api_mcp():
        return mcp_manager.status()

    @app.post("/api/mcp/reload")
    async def api_mcp_reload():
        await mcp_manager.reload()
        return mcp_manager.status()

    @app.post("/api/mcp/{name}/{action}")
    async def api_mcp_toggle(name: str, action: str):
        if action not in {"enable", "disable"}:
            return JSONResponse({"ok": False, "error": "Geçersiz işlem."}, status_code=400)
        try:
            await mcp_manager.set_enabled(name, action == "enable")
        except (OSError, ValueError) as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        return mcp_manager.status()

    # ---- Uzun süreli anılar
    @app.get("/api/memories")
    async def api_memories():
        return {"memories": memory.list_memories()}

    @app.delete("/api/memories/{memory_id}")
    async def api_memory_delete(memory_id: int):
        return {"ok": memory.delete_memory(memory_id)}

    @app.post("/api/memories/{memory_id}/pin")
    async def api_memory_pin(memory_id: int, pinned: bool = True):
        return {"ok": memory.set_memory_pinned(memory_id, pinned)}

    # ---- Kendiliğinden haber verme
    def _proactive_view() -> dict[str, Any]:
        return {
            "enabled": proactive.enabled(),
            "sources": sorted(proactive.sources()),
            "all_sources": list(proactive.SOURCES),
            "quiet": os.getenv("PROACTIVE_QUIET", "23-08"),
            "lead_minutes": proactive.lead_minutes(),
        }

    @app.get("/api/proactive")
    async def api_proactive():
        return _proactive_view()

    @app.post("/api/proactive")
    async def api_proactive_save(req: ProactiveRequest):
        updates: dict[str, str] = {}
        if req.enabled is not None:
            updates["PROACTIVE"] = "on" if req.enabled else "off"
        if req.sources is not None:
            updates["PROACTIVE_SOURCES"] = ",".join(s for s in req.sources if s in proactive.SOURCES) or "none"
        if req.quiet is not None:
            if req.quiet and not re.fullmatch(r"\d{1,2}-\d{1,2}", req.quiet):
                return JSONResponse({"ok": False, "error": "Sessiz saat biçimi 23-08 gibi olmalı"}, status_code=400)
            updates["PROACTIVE_QUIET"] = req.quiet
        if req.lead_minutes is not None:
            updates["PROACTIVE_LEAD_MINUTES"] = str(max(1, min(120, req.lead_minutes)))
        try:
            for key, value in updates.items():
                _upsert_env_var(key, value)
                os.environ[key] = value
        except (OSError, ValueError) as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        return {"ok": True, **_proactive_view()}

    # ---- Ekran izleme ve cihaz devri
    @app.get("/api/watch")
    async def api_watch():
        return coach.status()

    @app.post("/api/watch")
    async def api_watch_start(req: WatchRequest):
        return await tool_watch_start({"goal": req.goal, "minutes": req.minutes}, {})

    @app.delete("/api/watch")
    async def api_watch_stop():
        return await coach.stop()

    @app.post("/api/phone/control")
    async def api_phone_control(request: Request):
        """Telefona doğrudan komut (arayüz düğmeleri ve cihaz testleri). Arama burada da yapılmaz: onay gerekir."""
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"ok": False, "error": "Geçersiz JSON"}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"ok": False, "error": "Geçersiz istek"}, status_code=400)
        if phone_control.is_risky(body):
            return JSONResponse({"ok": False, "error": "Telefonla arama yalnızca sohbetten, onayla yapılır."}, status_code=403)
        return await phone.run(body)

    @app.get("/api/devices")
    async def api_devices():
        return {"devices": hub.devices(), "last_url": handoff.recent_url()}

    @app.post("/api/handoff")
    async def api_handoff(req: HandoffRequest):
        return await tool_handoff(req.model_dump(), {"from_phone": req.target == "pc"})

    @app.get("/api/memory")
    async def api_memory():
        return {
            "notes": memory.list_notes(limit=20),
            "reminders": memory.list_reminders(include_done=False),
            "facts": memory.list_facts(),
            "routines": memory.list_routines(),
            "profiles": memory.list_profiles(),
            "messages": memory.get_recent_messages(limit=30),
        }

    @app.get("/api/profiles")
    async def api_list_profiles():
        return {"ok": True, "profiles": memory.list_profiles()}

    @app.post("/api/profiles")
    async def api_save_profile(req: ProfileRequest):
        if not req.name.strip() or not req.apps:
            return JSONResponse({"error": "Profil adı ve en az bir uygulama gerekli"}, status_code=400)
        return {"ok": True, "profile": memory.save_profile(req.name, req.apps, req.urls, req.description)}

    @app.post("/api/profiles/{name}/launch")
    async def api_launch_profile(name: str):
        return await asyncio.to_thread(launch_work_profile, memory, name)

    @app.delete("/api/profiles/{name}")
    async def api_delete_profile(name: str):
        return {"ok": memory.delete_profile(name)}

    @app.post("/api/routines")
    async def api_save_routine(req: RoutineRequest):
        if not req.name.strip() or not req.prompt.strip():
            return JSONResponse({"error": "Beceri adı ve yapılacak adımlar gerekli"}, status_code=400)
        return {"ok": True, "routine": memory.save_routine(req.name, req.prompt, req.triggers)}

    @app.delete("/api/routines/{name}")
    async def api_delete_routine(name: str):
        return {"ok": memory.delete_routine(name)}

    @app.post("/api/clear")
    async def api_clear():
        memory.clear_messages()
        return {"ok": True}

    @app.post("/api/client-error")
    async def api_client_error(req: ClientErrorReport):
        # Arayüz çökünce (web ErrorBoundary) ayrıntı data/logs/mira.log'a düşsün
        log.error("Arayüz hatası: %s\n%s\n%s", req.message, req.stack, req.component)
        return {"ok": True}

    @app.post("/api/tts")
    async def api_tts(req: TTSRequest):
        audio, mime = await synthesize_speech_audio(
            req.text,
            voice=req.voice or cfg.tts_voice,
            rate=cfg.tts_rate,
            gemini_api_key=runtime_tts["gemini_api_key"],
            elevenlabs_api_key=runtime_tts["elevenlabs_api_key"],
            elevenlabs_voice_id=cfg.elevenlabs_voice_id,
            local_tts_url=runtime_tts["local_tts_url"],
        )
        if not audio:
            return JSONResponse({"error": "Ses üretilemedi"}, status_code=400)
        return Response(content=audio, media_type=mime)

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        if not policy.host_ok(ws.headers.get("host")) or not policy.origin_ok(ws.headers.get("origin")):
            # Başka bir web sitesinden gelen bağlantı: araç çalıştırmasına izin verme.
            await ws.close(code=1008)
            return
        await hub.connect(ws)
        pending_approvals: dict[str, asyncio.Future[bool]] = {}
        active_task: asyncio.Task[Any] | None = None
        session_state: dict[str, Any] = {}  # bu bağlantıya ait beyin durumu (ör. mail okundu mu)
        live_bridge: live.LiveBridge | None = None
        live_starting: asyncio.Task[Any] | None = None

        async def ask_approval(call_id: str, tool_name: str, arguments: str) -> bool:
            fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
            pending_approvals[call_id] = fut
            await ws.send_json(
                {
                    "type": "approval_request",
                    "id": call_id,
                    "name": tool_name,
                    "arguments": arguments,
                }
            )
            try:
                return await asyncio.wait_for(fut, timeout=APPROVAL_TIMEOUT_SECONDS)
            except TimeoutError:
                await ws.send_json({"type": "approval_timeout", "id": call_id})
                return False
            finally:
                pending_approvals.pop(call_id, None)

        async def start_live(voice: str, client: str) -> None:
            nonlocal live_bridge
            bridge = live.LiveBridge(
                brain,
                send=ws.send_json,
                ask_approval=ask_approval,
                session_state=session_state,
                client=client,
                voice=voice,
                api_key=runtime_tts["gemini_api_key"],
                connect=app.state.live_connect,
                on_screen=lambda on, rect=None: hud_state.update(screen=on, screen_rect=list(rect) if rect else None),
                **({"screen_watcher": app.state.screen_watcher()} if app.state.screen_watcher else {}),
            )
            try:
                await bridge.start()
            except live.LiveUnavailable as exc:
                await ws.send_json({"type": "live_ended", "reason": str(exc), "fallback": True})
                return
            live_bridge = bridge

        async def stop_live(reason: str = "stopped") -> None:
            nonlocal live_bridge, live_starting
            if live_starting and not live_starting.done():
                live_starting.cancel()
            live_starting = None
            bridge, live_bridge = live_bridge, None
            if bridge:
                await bridge.stop(reason)

        async def handle_chat_turn(
            text: str,
            thinking: bool,
            speak: bool,
            voice: str,
            client: str = "",
            images: list[str] | None = None,
            lang: str = "tr",
        ) -> None:
            # Gemini sesinde her istek günlük kotadan (ücretsiz: günde 10) düşer: cevap tek parça seslendirilir
            sentence_buf = SentenceBuffer(min_chars=GEMINI_TTS_CHUNK_CHARS if voice.startswith("gemini:") else 80)
            tts_queue: asyncio.Queue[str | None] = asyncio.Queue()

            async def stream_live_voice(sentence: str) -> bool | None:
                """Gemini sesi seçili ve TTS kotası doluysa aynı sesi canlı sohbet modeliyle, geldikçe parça parça çalar.

                True: okundu (en az bir parça gönderildi). False: denendi ama ses gelmedi. None: denenmedi
                (kota dolu olduğu henüz bilinmiyor); o zaman normal yol Gemini TTS düşerse okuyucuyu kendisi dener.
                """
                key = runtime_tts["gemini_api_key"]
                if not (key and voice.startswith("gemini:")) or model_health.wait_seconds(GEMINI_TTS_MODELS) <= 0:
                    return None
                if not live_tts.available():
                    return False
                sent = False
                try:
                    async for pcm in live_tts.speak_pcm(sentence, key, voice.split(":", 1)[1]):
                        audio = base64.b64encode(live_tts.to_wav(pcm)).decode("ascii")
                        await ws.send_json({"type": "audio_chunk", "audio_b64": audio, "audio_mime": "audio/wav"})
                        sent = True
                except Exception as exc:
                    log.warning("Live okuyucu çalışmadı (%s: %s)", type(exc).__name__, exc)
                return sent

            async def tts_worker() -> None:
                while True:
                    sentence = await tts_queue.get()
                    if sentence is None:
                        break
                    try:
                        streamed = await stream_live_voice(sentence)
                        if streamed:
                            continue
                        audio_b64, audio_mime = await synthesize_speech_b64(
                            sentence,
                            voice,
                            cfg.tts_rate,
                            gemini_api_key=runtime_tts["gemini_api_key"],
                            elevenlabs_api_key=runtime_tts["elevenlabs_api_key"],
                            elevenlabs_voice_id=cfg.elevenlabs_voice_id,
                            local_tts_url=runtime_tts["local_tts_url"],
                            lang=lang,
                            # Akışlı okuma denendiyse tekrar deneme. Denenmediyse (yeniden başlatma ya da 10 dakikalık
                            # dinlenme bitti, kota hâlâ dolu) Gemini TTS düşünce aynı ses okuyucuyla gelsin; eskiden bu
                            # ilk cümle doğrudan Emel'e (robotik ses) düşüyordu.
                            use_live=streamed is None,
                        )
                        notice = gemini_voice_notice(voice)
                        if notice and session_state.get("voice_notice") != notice[:40]:
                            # Ses sessizce değişmesin; aynı not bu bağlantıda bir kez gösterilir
                            session_state["voice_notice"] = notice[:40]
                            await ws.send_json({"type": "voice_notice", "text": notice})
                        if audio_b64:
                            await ws.send_json({"type": "audio_chunk", "audio_b64": audio_b64, "audio_mime": audio_mime})
                    except Exception as exc:
                        # Ses gelmediğinde nedeni görülsün; metin cevabı yine de akmaya devam eder
                        log.warning("Cümle seslendirilemedi (%s: %s)", type(exc).__name__, exc)

            worker_task = asyncio.create_task(tts_worker()) if speak else None

            async def on_event(ev: dict[str, Any]) -> None:
                await ws.send_json(ev)
                if speak and ev.get("type") == "token":
                    for sentence in sentence_buf.push(ev.get("text", "")):
                        await tts_queue.put(sentence)

            try:
                extra = {"images": images} if images else {}
                await brain.chat(
                    text, on_event=on_event, on_confirm=ask_approval, thinking=thinking, client=client, session=session_state, **extra
                )
                if speak and worker_task:
                    tail = sentence_buf.flush()
                    if tail:
                        await tts_queue.put(tail)
                    await tts_queue.put(None)
                    await worker_task
                await ws.send_json({"type": "done"})
            except asyncio.CancelledError:
                if worker_task and not worker_task.done():
                    worker_task.cancel()
                await ws.send_json({"type": "cancelled"})
            except Exception as exc:
                if worker_task and not worker_task.done():
                    worker_task.cancel()
                await ws.send_json({"type": "error", "message": f"Sunucu hatası: {exc}"})

        try:
            while True:
                raw = await ws.receive_text()
                hub.touch(ws)
                try:
                    data = json.loads(raw)
                except ValueError:
                    data = None
                if not isinstance(data, dict):
                    # Bozuk ya da nesne olmayan tek bir mesaj bağlantıyı (ve süren cevabı) düşürmesin
                    await ws.send_json({"type": "error", "message": "Mesaj okunamadı (geçersiz JSON)."})
                    continue
                msg_type = data.get("type")

                if msg_type == "approval_response":
                    call_id = data.get("id", "")
                    fut = pending_approvals.get(call_id)
                    if fut and not fut.done():
                        fut.set_result(bool(data.get("approved")))
                elif msg_type == "phone_control_result":
                    phone.resolve(data)
                elif msg_type == "hello":
                    hub.set_kind(ws, str(data.get("client") or ""))
                elif msg_type == "chat":
                    hub.set_kind(ws, str(data.get("client") or ""))
                    text = str(data.get("text", "")).strip()
                    images, image_error = clean_images(data.get("images"))
                    if image_error:
                        await ws.send_json({"type": "error", "message": image_error})
                        continue
                    if not text and not images:
                        continue
                    if live_bridge and live_bridge.active and not images:
                        await live_bridge.push_text(text)  # canlı sohbet sürerken yazılan mesaj
                        continue
                    if active_task and not active_task.done():
                        active_task.cancel()
                    thinking = bool(data.get("thinking", cfg.enable_thinking))
                    speak = bool(data.get("speak", True))
                    lang = "en" if data.get("lang") == "en" else "tr"
                    session_state["lang"] = lang
                    voice = voice_for_language(str(data.get("voice") or cfg.tts_voice), lang)
                    client = str(data.get("client") or "")
                    active_task = asyncio.create_task(handle_chat_turn(text, thinking, speak, voice, client, images, lang))
                elif msg_type == "hud":
                    phase = str(data.get("phase", "idle"))
                    try:
                        level = float(data.get("level") or 0.0)
                    except (TypeError, ValueError):
                        level = 0.0
                    hud_state.update(
                        phase=phase if phase in hud_phases else "idle",
                        text=str(data.get("text", ""))[:300],
                        level=max(0.0, min(1.0, level)),
                        wake=bool(data.get("wake")),
                        ts=time.time(),
                    )
                elif msg_type == "cancel":
                    if active_task and not active_task.done():
                        active_task.cancel()
                elif msg_type == "live_audio":
                    if live_bridge:
                        await live_bridge.push_audio(str(data.get("data", "")))
                elif msg_type == "live_start":
                    if live_bridge and live_bridge.active or (live_starting and not live_starting.done()):
                        continue
                    if active_task and not active_task.done():
                        active_task.cancel()
                    live_starting = asyncio.create_task(
                        start_live(str(data.get("voice") or cfg.tts_voice), str(data.get("client") or ""))
                    )
                elif msg_type == "live_stop":
                    await stop_live("stopped")
                elif msg_type == "live_screen":
                    if live_bridge and live_bridge.active:
                        await live_bridge.set_screen(bool(data.get("on")), data.get("monitor"))
        except WebSocketDisconnect:
            pass
        finally:
            if active_task and not active_task.done():
                active_task.cancel()
            await stop_live("disconnected")
            for fut in pending_approvals.values():
                if not fut.done():
                    fut.set_result(False)
            hub.disconnect(ws)

    return app


_default_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    """`mira.server:app` istendiğinde uygulamayı ilk erişimde kurar.

    Modülü yalnızca içe aktarmak (testler, tepsi) artık .env okumaz ve veritabanı açmaz;
    uvicorn "mira.server:app" yolunu kullanmaya devam edebilir.
    """
    global _default_app
    if name == "app":
        if _default_app is None:
            secure_env_file()  # eski .env'deki düz metin anahtarlar şifrelensin
            data_protect.protect_data_dir(load_settings().data_dir)  # hafıza ve geçmiş de
            _default_app = create_app()
        return _default_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
