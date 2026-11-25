from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from mira.brain import MiraBrain
from mira.config import PROJECT_ROOT, Settings, load_settings
from mira.memory import MemoryStore
from mira.scheduler import ReminderScheduler
from mira.tools.system import get_system_status
from mira.voice import synthesize_speech_b64, synthesize_speech_mp3

WEB_DIR = PROJECT_ROOT / "web"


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
    app.state.settings = cfg
    app.state.memory = memory
    app.state.brain = brain

    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @app.get("/")
    async def index():
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/api/config")
    async def api_config():
        return {
            "assistant_name": cfg.assistant_name,
            "model": cfg.nvidia_model,
            "vision_model": cfg.nvidia_vision_model,
            "has_api_key": cfg.has_api_key,
            "security_mode": cfg.security_mode,
            "tts_voice": cfg.tts_voice,
            "enable_thinking": cfg.enable_thinking,
            "data_dir": str(cfg.data_dir),
            "default_city": cfg.default_city,
        }

    @app.get("/api/status")
    async def api_status():
        return await asyncio.to_thread(get_system_status)

    @app.get("/api/memory")
    async def api_memory():
        return {
            "notes": memory.list_notes(limit=20),
            "reminders": memory.list_reminders(include_done=False),
            "facts": memory.list_facts(),
            "messages": memory.get_recent_messages(limit=30),
        }

    @app.post("/api/clear")
    async def api_clear():
        memory.clear_messages()
        return {"ok": True}

    @app.post("/api/tts")
    async def api_tts(req: TTSRequest):
        audio = await synthesize_speech_mp3(req.text, voice=req.voice or cfg.tts_voice, rate=cfg.tts_rate)
        if not audio:
            return JSONResponse({"error": "Ses üretilemedi"}, status_code=400)
        return Response(content=audio, media_type="audio/mpeg")

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await hub.connect(ws)
        pending_approvals: dict[str, asyncio.Future[bool]] = {}
        active_task: asyncio.Task[Any] | None = None

        async def handle_chat_turn(text: str, thinking: bool, speak: bool) -> None:
            async def on_event(ev: dict[str, Any]) -> None:
                await ws.send_json(ev)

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
                answer = await brain.chat(text, on_event=on_event, on_confirm=on_confirm, thinking=thinking)
                if speak and answer:
                    try:
                        audio_b64 = await synthesize_speech_b64(answer, cfg.tts_voice, cfg.tts_rate)
                        if audio_b64:
                            await ws.send_json({"type": "audio", "audio_b64": audio_b64})
                    except Exception:
                        pass
                await ws.send_json({"type": "done"})
            except asyncio.CancelledError:
                await ws.send_json({"type": "cancelled"})
            except Exception as exc:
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
                    active_task = asyncio.create_task(handle_chat_turn(text, thinking, speak))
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
