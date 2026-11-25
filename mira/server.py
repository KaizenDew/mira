from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from mira.brain import MiraBrain
from mira.config import PROJECT_ROOT, Settings, load_settings
from mira.memory import MemoryStore
from mira.scheduler import ReminderScheduler
from mira.tools.media import media_control
from mira.tools.system import get_system_status
from mira.voice import ELEVENLABS_VOICES, VOICE_PRESETS, SentenceBuffer, synthesize_speech_b64, synthesize_speech_mp3

WEB_DIST_DIR = PROJECT_ROOT / "web" / "dist"


class ConnectionHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


class TTSRequest(BaseModel):
    text: str
    voice: str | None = None


class VoiceSettingsRequest(BaseModel):
    elevenlabs_api_key: str = ""


def _upsert_env_var(key: str, value: str) -> None:
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    lines = env_path.read_text(encoding="utf-8").splitlines()
    updated = False
    out: list[str] = []
    for line in lines:
        if line.strip().startswith(f"{key}=") or line.strip().startswith(f"# {key}="):
            out.append(f"{key}={value}")
            updated = True
        else:
            out.append(line)
    if not updated:
        out.append(f"{key}={value}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def create_app(settings: Settings | None = None, brain_override: MiraBrain | None = None) -> FastAPI:
    cfg = settings or load_settings()
    memory = MemoryStore(cfg.db_path)
    brain = brain_override or MiraBrain(cfg, memory)
    hub = ConnectionHub()
    scheduler = ReminderScheduler(memory, cfg, hub.broadcast)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        scheduler.start()
        try:
            yield
        finally:
            scheduler.shutdown()

    app = FastAPI(title=f"{cfg.assistant_name} — Kişisel AI Asistan", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = cfg
    app.state.memory = memory
    app.state.brain = brain
    runtime_el = {"api_key": cfg.elevenlabs_api_key}

    assets_dir = WEB_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/")
    async def index():
        dist_index = WEB_DIST_DIR / "index.html"
        if dist_index.exists():
            return FileResponse(dist_index)
        return HTMLResponse(
            "<html><body style='font-family:Segoe UI;background:#050a14;color:#e2e8f0;padding:40px'>"
            "<h2>Mira React HUD henüz derlenmemiş</h2>"
            "<p>PowerShell'de <code>.\\setup.ps1</code> veya <code>cd web; npm install; npm run build</code> çalıştırıp sayfayı yenile.</p>"
            "</body></html>",
            status_code=503,
        )

    @app.get("/api/config")
    async def api_config():
        has_el = bool(runtime_el["api_key"])
        voices = (list(ELEVENLABS_VOICES) + list(VOICE_PRESETS)) if has_el else list(VOICE_PRESETS)
        default_voice = ELEVENLABS_VOICES[0]["id"] if has_el else cfg.tts_voice
        return {
            "assistant_name": cfg.assistant_name,
            "model": cfg.nvidia_model,
            "vision_model": cfg.nvidia_vision_model,
            "has_api_key": cfg.has_api_key,
            "has_elevenlabs": has_el,
            "security_mode": cfg.security_mode,
            "tts_voice": default_voice,
            "voices": voices,
            "enable_thinking": cfg.enable_thinking,
            "data_dir": str(cfg.data_dir),
            "default_city": cfg.default_city,
        }

    @app.post("/api/voice-settings")
    async def api_voice_settings(req: VoiceSettingsRequest):
        key = req.elevenlabs_api_key.strip()
        runtime_el["api_key"] = key
        try:
            _upsert_env_var("ELEVENLABS_API_KEY", key)
        except Exception:
            pass
        has_el = bool(key)
        voices = (list(ELEVENLABS_VOICES) + list(VOICE_PRESETS)) if has_el else list(VOICE_PRESETS)
        return {
            "ok": True,
            "has_elevenlabs": has_el,
            "voices": voices,
            "default_voice": ELEVENLABS_VOICES[0]["id"] if has_el else cfg.tts_voice,
        }

    @app.post("/api/media/{action}")
    async def api_media(action: str):
        return await asyncio.to_thread(media_control, action)

    @app.get("/api/status")
    async def api_status():
        return await asyncio.to_thread(get_system_status)

    @app.get("/api/memory")
    async def api_memory():
        return {
            "notes": memory.list_notes(limit=20),
            "reminders": memory.list_reminders(include_done=False),
            "facts": memory.list_facts(),
            "routines": memory.list_routines(),
            "messages": memory.get_recent_messages(limit=30),
        }

    class RoutineRequest(BaseModel):
        name: str
        prompt: str

    @app.post("/api/routines")
    async def api_save_routine(req: RoutineRequest):
        if not req.name.strip() or not req.prompt.strip():
            return JSONResponse({"error": "Rutin adı ve açıklaması gerekli"}, status_code=400)
        return {"ok": True, "routine": memory.save_routine(req.name, req.prompt)}

    @app.delete("/api/routines/{name}")
    async def api_delete_routine(name: str):
        return {"ok": memory.delete_routine(name)}

    @app.post("/api/clear")
    async def api_clear():
        memory.clear_messages()
        return {"ok": True}

    @app.post("/api/tts")
    async def api_tts(req: TTSRequest):
        audio = await synthesize_speech_mp3(
            req.text,
            voice=req.voice or cfg.tts_voice,
            rate=cfg.tts_rate,
            elevenlabs_api_key=runtime_el["api_key"],
            elevenlabs_voice_id=cfg.elevenlabs_voice_id,
        )
        if not audio:
            return JSONResponse({"error": "Ses üretilemedi"}, status_code=400)
        return Response(content=audio, media_type="audio/mpeg")

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await hub.connect(ws)
        pending_approvals: dict[str, asyncio.Future[bool]] = {}
        active_task: asyncio.Task[Any] | None = None

        async def handle_chat_turn(text: str, thinking: bool, speak: bool, voice: str) -> None:
            sentence_buf = SentenceBuffer()
            tts_queue: asyncio.Queue[str | None] = asyncio.Queue()

            async def tts_worker() -> None:
                while True:
                    sentence = await tts_queue.get()
                    if sentence is None:
                        break
                    try:
                        audio_b64 = await synthesize_speech_b64(
                            sentence,
                            voice,
                            cfg.tts_rate,
                            elevenlabs_api_key=runtime_el["api_key"],
                            elevenlabs_voice_id=cfg.elevenlabs_voice_id,
                        )
                        if audio_b64:
                            await ws.send_json({"type": "audio_chunk", "audio_b64": audio_b64})
                    except Exception:
                        pass

            worker_task = asyncio.create_task(tts_worker()) if speak else None

            async def on_event(ev: dict[str, Any]) -> None:
                await ws.send_json(ev)
                if speak and ev.get("type") == "token":
                    for sentence in sentence_buf.push(ev.get("text", "")):
                        await tts_queue.put(sentence)

            async def on_confirm(call_id: str, tool_name: str, arguments: str) -> bool:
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
                    return await asyncio.wait_for(fut, timeout=60.0)
                except asyncio.TimeoutError:
                    await ws.send_json({"type": "approval_timeout", "id": call_id})
                    return False
                finally:
                    pending_approvals.pop(call_id, None)

            try:
                await brain.chat(text, on_event=on_event, on_confirm=on_confirm, thinking=thinking)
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
                data = await ws.receive_json()
                msg_type = data.get("type")

                if msg_type == "approval_response":
                    call_id = data.get("id", "")
                    fut = pending_approvals.get(call_id)
                    if fut and not fut.done():
                        fut.set_result(bool(data.get("approved")))
                elif msg_type == "chat":
                    text = str(data.get("text", "")).strip()
                    if not text:
                        continue
                    if active_task and not active_task.done():
                        active_task.cancel()
                    thinking = bool(data.get("thinking", cfg.enable_thinking))
                    speak = bool(data.get("speak", True))
                    voice = str(data.get("voice") or cfg.tts_voice)
                    active_task = asyncio.create_task(handle_chat_turn(text, thinking, speak, voice))
                elif msg_type == "cancel":
                    if active_task and not active_task.done():
                        active_task.cancel()
        except WebSocketDisconnect:
            pass
        finally:
            if active_task and not active_task.done():
                active_task.cancel()
            for fut in pending_approvals.values():
                if not fut.done():
                    fut.set_result(False)
            hub.disconnect(ws)

    return app


app = create_app()
