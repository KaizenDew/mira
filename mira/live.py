"""Gemini Live: sesli canlı sohbet (konuşmayı doğrudan duyan ve sesle cevap veren model).

Tarayıcı mikrofondan 16 kHz PCM ses yollar; bu modül sesi Gemini Live'a iletir, gelen 24 kHz
sesi ve yazıya dökülmüş metni geri gönderir. API anahtarı yalnızca bu bilgisayarda kalır.

Araçlar Mira'nın kendi araçlarıdır ve normal sohbetteki kurallarla çalışır: riskli işlemler onay
ister, mail okunduktan sonra eylemler onaya bağlanır, telefondan gelen istek bilgisayarda bir şey
açmaz. Live kullanılamazsa (kota dolu, bağlantı yok, model kaldırılmış) istemciye `live_ended`
ile `fallback: true` gider ve tarayıcı ücretsiz ses sistemine (Web Speech + Nemotron + Edge) döner.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Awaitable, Callable

from mira import model_health, phone_mode
from mira.brain import open_google_calendar, result_ok, route_music_call, wants_calendar_view
from mira.tools import (
    TOOL_SCHEMAS,
    approval_text,
    execute_tool,
    is_untrusted_result,
    needs_confirmation,
    needs_confirmation_after_untrusted,
)

log = logging.getLogger("mira.live")

GROUP = "gemini_live"
# Sıra: en yeni ve en yetenekli önce. GEMINI_LIVE_MODEL ile başka bir model öne alınabilir.
LIVE_MODELS = ("gemini-3.8-live", "gemini-3.1-flash-live-preview", "gemini-2.5-flash-native-audio-preview-12-2025")
DEFAULT_VOICE = "Kore"
INPUT_MIME = "audio/pcm;rate=16000"
QUOTA_REST_SECONDS = 15 * 60  # kota dolunca bu model bir süre denenmez
ERROR_REST_SECONDS = 2 * 60
MAX_AUDIO_CHUNK = 64 * 1024  # tek mesajda en fazla ~2 sn ses

LIVE_PROMPT = (
    "\n\nŞU AN SESLİ CANLI SOHBETTESİN: kullanıcı seninle konuşuyor, söylediğin her şey doğrudan sese dönüşür. "
    "Her zaman Türkçe konuş. Kısa, doğal ve sıcak konuş; madde işareti, emoji, bağlantı ya da kod okuma. "
    "Bir işi yapmak için ilgili aracı çağır; araç sonucunu görmeden 'yaptım', 'açtım' deme. "
    "Araç onay bekliyorsa kullanıcıya ekrandaki onay penceresini söyle. "
    "Kullanıcı sözünü keserse hemen sus ve yeni söylediğine geç."
)

SendEvent = Callable[[dict[str, Any]], Awaitable[None]]
AskApproval = Callable[[str, str, str], Awaitable[bool]]


class LiveUnavailable(Exception):
    """Gemini Live şu an kullanılamıyor; istemci ücretsiz ses sistemine dönmeli."""


def function_declarations() -> list[dict[str, Any]]:
    """Mira'nın OpenAI biçimindeki araç tanımlarını Gemini'nin JSON Schema biçimine çevirir."""
    decls = []
    for tool in TOOL_SCHEMAS:
        fn = tool["function"]
        decl: dict[str, Any] = {"name": fn["name"], "description": fn.get("description", "")}
        params = fn.get("parameters") or {}
        if params.get("properties"):
            decl["parameters_json_schema"] = params
        decls.append(decl)
    return decls


def voice_name(voice: str | None) -> str:
    """HUD'daki ses seçimi ("gemini:Kore") Live sesine çevrilir; Gemini sesi değilse varsayılan."""
    v = (voice or "").strip()
    if v.startswith("gemini:") and v[7:]:
        return v[7:]
    return DEFAULT_VOICE


def live_models() -> list[str]:
    preferred = os.getenv("GEMINI_LIVE_MODEL", "").strip()
    return model_health.candidates(GROUP, [m for m in (preferred, *LIVE_MODELS) if m])


def _error_status(exc: BaseException) -> int | None:
    code = getattr(exc, "code", None)
    if isinstance(code, int) and 100 <= code < 600:
        return code
    status = model_health.status_of(exc)
    if status:
        return status
    text = str(exc).upper()
    if "RESOURCE_EXHAUSTED" in text or "QUOTA" in text or "429" in text:
        return 429
    if "NOT_FOUND" in text or "NOT FOUND" in text or "IS NOT SUPPORTED" in text:
        return 404
    if "PERMISSION_DENIED" in text or "API KEY NOT VALID" in text or "API_KEY_INVALID" in text:
        return 403
    return None


def is_available(settings: Any, api_key: str | None = None) -> bool:
    key = api_key if api_key is not None else getattr(settings, "gemini_api_key", "")
    return bool(key) and bool(live_models())


@asynccontextmanager
async def _gemini_connect(api_key: str, model: str, config: Any) -> AsyncIterator[Any]:
    from google import genai

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    async with client.aio.live.connect(model=model, config=config) as session:
        yield session


def build_config(system_prompt: str, voice: str, handle: str | None) -> Any:
    from google.genai import types

    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=system_prompt,
        tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in function_declarations()])],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))
        ),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        session_resumption=types.SessionResumptionConfig(handle=handle),
        # Bağlam dolunca eski kısımlar atılır: oturum 15 dakika sınırına takılmaz
        context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(silence_duration_ms=700, prefix_padding_ms=200)
        ),
    )


def _audio_blob(pcm: bytes) -> Any:
    from google.genai import types

    return types.Blob(data=pcm, mime_type=INPUT_MIME)


def _function_response(call_id: str, name: str, result: Any) -> Any:
    from google.genai import types

    return types.FunctionResponse(id=call_id, name=name, response={"result": result})


class LiveBridge:
    """Bir WebSocket istemcisi ile bir Gemini Live oturumu arasındaki köprü.

    connect/make_config/make_blob/make_response testlerde sahteleriyle değiştirilir.
    """

    def __init__(
        self,
        brain: Any,
        send: SendEvent,
        ask_approval: AskApproval,
        session_state: dict[str, Any],
        client: str = "",
        voice: str | None = None,
        api_key: str | None = None,
        connect: Callable[[str, str, Any], Any] | None = None,
        make_config: Callable[[str, str, str | None], Any] = build_config,
        make_blob: Callable[[bytes], Any] = _audio_blob,
        make_response: Callable[[str, str, Any], Any] = _function_response,
    ) -> None:
        self.brain = brain
        self.settings = brain.settings
        self.memory = brain.memory
        self.send = send
        self.ask_approval = ask_approval
        self.state = session_state
        self.client = client
        self.voice = voice_name(voice)
        # Ayarlar sayfasından sonradan girilen anahtar da geçerli olsun (sunucu çalışırken değişebilir)
        self.api_key = (api_key if api_key is not None else getattr(self.settings, "gemini_api_key", "")).strip()
        self._connect = connect or _gemini_connect
        self._make_config = make_config
        self._make_blob = make_blob
        self._make_response = make_response

        self.model = ""
        self._session: Any = None
        self._runner: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()
        self._closed = False
        self._handle: str | None = None
        self._tool_tasks: dict[str, asyncio.Task[None]] = {}
        self._heard = ""  # bu turda kullanıcının söyledikleri (yazıya dökülmüş)
        self._said = ""  # bu turda Mira'nın söyledikleri
        self._music_played = False
        # Gemini araç çağırınca turu kapatır, cevabı yeni turda söyler. Araçtan sonra konuşma gelene
        # kadar tur bitmiş sayılmaz: kullanıcının sözü (yönlendirme için) ve geçmiş kaydı bölünmez.
        self._tool_turn = False
        # Bu istekte reddedilen işlemler: model aynısını yeniden denerse onay penceresi tekrar açılmaz
        self._rejected: set[tuple[str, str]] = set()
        self._untrusted = bool(session_state.pop("untrusted_carry", False))

    # ---------- yaşam döngüsü ----------
    async def start(self) -> None:
        """Bağlanır ve dinlemeye başlar. Hiçbir model bağlanamazsa LiveUnavailable fırlatır."""
        if not self.api_key:
            raise LiveUnavailable("Gemini API anahtarı yok.")
        errors: list[str] = []
        for model in live_models():
            try:
                cm = self._connect(self.api_key, model, self._config())
                session = await cm.__aenter__()
            except Exception as exc:  # her model ayrı denenir
                errors.append(f"{model}: {exc}")
                self._rest(model, exc)
                continue
            self.model = model
            model_health.mark_ok(GROUP, model)
            # Okuyucu görev ilk kez çalışmadan gelen ses de kaybolmasın: oturum hemen kullanılabilir
            self._session = session
            self._runner = asyncio.create_task(self._run(cm, session))
            await self.send({"type": "live_ready", "model": model, "voice": self.voice})
            return
        raise LiveUnavailable(errors[-1] if errors else "Kullanılabilir Gemini Live modeli yok (hepsi dinlenmede).")

    def _config(self) -> Any:
        prompt = self.brain._build_system_prompt() + LIVE_PROMPT
        if phone_mode.is_phone(self.client):
            prompt += phone_mode.PROMPT
        return self._make_config(prompt, self.voice, self._handle)

    @staticmethod
    def _rest(model: str, exc: BaseException) -> None:
        status = _error_status(exc)
        if status in {404, 410}:
            model_health.mark_failed(model, status)
        else:
            model_health.block(model, QUOTA_REST_SECONDS if status == 429 else ERROR_REST_SECONDS)
        log.warning("Gemini Live bağlanamadı (%s, durum %s): %s", model, status, exc)

    async def stop(self, reason: str = "stopped", fallback: bool = False) -> None:
        if self._closed:
            return
        self._closed = True
        for task in self._tool_tasks.values():
            task.cancel()
        self._save_turn()
        runner, self._runner = self._runner, None
        if runner and runner is not asyncio.current_task():
            runner.cancel()
            try:
                await runner
            except (asyncio.CancelledError, Exception):
                pass
        if self._untrusted:
            self.state["untrusted_carry"] = True  # sonraki yazılı istek de onaya bağlı kalsın
        try:
            await self.send({"type": "live_ended", "reason": reason, "fallback": fallback})
        except Exception:
            pass

    @property
    def active(self) -> bool:
        return not self._closed and self._session is not None

    # ---------- istemciden gelen ----------
    async def push_audio(self, b64: str) -> None:
        if not self.active:
            return
        try:
            pcm = base64.b64decode(b64, validate=True)
        except (ValueError, TypeError):
            return
        if not pcm or len(pcm) > MAX_AUDIO_CHUNK:
            return
        try:
            await self._session.send_realtime_input(audio=self._make_blob(pcm))
        except Exception as exc:
            log.warning("Ses Gemini'ye gönderilemedi: %s", exc)

    async def push_text(self, text: str) -> None:
        """Yazılan mesaj canlı oturumdayken: sesli söylenmiş gibi iletilir."""
        if self.active and text.strip():
            self._heard = (self._heard + " " + text.strip()).strip()
            await self._session.send_realtime_input(text=text.strip())

    # ---------- Gemini'den gelen ----------
    async def _run(self, cm: Any, session: Any) -> None:
        """Oturumu okur; sunucu bağlantıyı kapatmak isterse (go_away) aynı sohbetle yeniden bağlanır."""
        reason, fallback = "closed", False
        try:
            while not self._closed:
                self._session = session
                reconnect = await self._read(session)
                await cm.__aexit__(None, None, None)
                self._session = None
                if not reconnect or self._closed:
                    break
                cm = self._connect(self.api_key, self.model, self._config())
                session = await cm.__aenter__()
        except asyncio.CancelledError:
            await _quiet_exit(cm)
            raise
        except Exception as exc:
            await _quiet_exit(cm)
            status = _error_status(exc)
            if status == 429:
                model_health.block(self.model, QUOTA_REST_SECONDS)
            reason, fallback = f"Gemini Live bağlantısı koptu: {exc}", True
            log.warning("Gemini Live oturumu bitti (%s): %s", self.model, exc)
        self._session = None
        if not self._closed:
            await self.stop(reason, fallback=fallback)

    async def _read(self, session: Any) -> bool:
        """Mesajları işler. True: yeniden bağlanılmalı (go_away)."""
        while not self._closed:
            got_any = False
            async for msg in session.receive():
                got_any = True
                if getattr(msg, "session_resumption_update", None):
                    upd = msg.session_resumption_update
                    if upd.resumable and upd.new_handle:
                        self._handle = upd.new_handle
                if getattr(msg, "go_away", None):
                    return bool(self._handle)
                if getattr(msg, "tool_call", None):
                    self._tool_turn = True
                    for fc in msg.tool_call.function_calls or []:
                        task = asyncio.create_task(self._handle_call(session, fc))
                        self._tool_tasks[fc.id or fc.name] = task
                        task.add_done_callback(lambda _t, key=fc.id or fc.name: self._tool_tasks.pop(key, None))
                if getattr(msg, "tool_call_cancellation", None):
                    for call_id in msg.tool_call_cancellation.ids or []:
                        task = self._tool_tasks.pop(call_id, None)
                        if task:
                            task.cancel()
                content = getattr(msg, "server_content", None)
                if content is not None:
                    await self._on_content(content)
                data = getattr(msg, "data", None)
                if data:
                    self._tool_turn = False
                    await self.send({"type": "live_audio", "data": base64.b64encode(data).decode("ascii")})
            if not got_any:
                return False  # sunucu oturumu kapattı

        return False

    async def _on_content(self, content: Any) -> None:
        heard = getattr(getattr(content, "input_transcription", None), "text", None)
        if heard:
            self._heard += heard
            await self.send({"type": "live_heard", "text": heard})
        said = getattr(getattr(content, "output_transcription", None), "text", None)
        if said:
            self._tool_turn = False
            self._said += said
            await self.send({"type": "token", "text": said})
        if getattr(content, "interrupted", None):
            self._tool_turn = False
            await self.send({"type": "live_interrupted"})
            self._save_turn()
        if getattr(content, "turn_complete", None):
            if self._tool_turn:
                return  # araç çağrısıyla kapanan tur: cevap araçtan sonra gelecek
            self._save_turn()
            await self.send({"type": "live_turn_done"})

    def _save_turn(self) -> None:
        """Turun yazıya dökülmüş hâli sohbet geçmişine girer (yazılı sohbet de hatırlasın)."""
        heard, said = self._heard.strip(), self._said.strip()
        self._heard = self._said = ""
        self._music_played = False
        self._rejected.clear()
        if heard:
            self.memory.add_message("user", heard)
        if said:
            self.memory.add_message("assistant", said)

    # ---------- araçlar ----------
    async def _handle_call(self, session: Any, fc: Any) -> None:
        call_id = fc.id or f"live_{fc.name}"
        name = fc.name or ""
        args = dict(fc.args or {})
        raw_args = json.dumps(args, ensure_ascii=False)
        await self.send({"type": "tool_call", "id": call_id, "name": name, "arguments": raw_args})
        try:
            result_str = await self._run_tool(call_id, name, args, raw_args)
        except asyncio.CancelledError:
            await self.send({"type": "tool_result", "id": call_id, "name": name, "result": '{"ok": false, "cancelled": true}'})
            raise
        await self.send({"type": "tool_result", "id": call_id, "name": name, "result": result_str[:2500]})
        try:
            result: Any = json.loads(result_str)
        except ValueError:
            result = result_str
        try:
            await session.send_tool_response(function_responses=[self._make_response(call_id, name, result)])
        except Exception as exc:
            log.warning("Araç sonucu Gemini'ye gönderilemedi (%s): %s", name, exc)

    async def _run_tool(self, call_id: str, name: str, args: dict[str, Any], raw_args: str) -> str:
        """Normal sohbetteki (brain.py) kuralların sesli sohbete uyarlanmışı."""
        heard = self._heard
        stay_on_phone = phone_mode.stay_on_phone(self.client, heard)
        args, music_skip = route_music_call(name, args, heard, self._music_played)
        if music_skip:
            return json.dumps(music_skip, ensure_ascii=False)
        ask, blocked = needs_confirmation(name, self.settings.security_mode, args)
        if blocked:
            return json.dumps({"ok": False, "error": blocked}, ensure_ascii=False)
        if self._untrusted and needs_confirmation_after_untrusted(name):
            ask = True
        if stay_on_phone and name in phone_mode.PC_PHYSICAL_TOOLS:
            return json.dumps(phone_mode.skipped_on_pc(name), ensure_ascii=False)
        if stay_on_phone and name in phone_mode.PHONE_OPEN_TOOLS:
            opened = await self.brain._open_on_phone(name, args or {}, self.send)
            if opened is not None:
                return opened
        if ask:
            key = (name, json.dumps(args or {}, ensure_ascii=False, sort_keys=True))
            if key in self._rejected or not await self.ask_approval(call_id, name, approval_text(name, raw_args)):
                self._rejected.add(key)
                return (
                    '{"ok": false, "rejected_by_user": true, "message": "Kullanıcı bu işleme izin vermedi. '
                    'Aynı işlemi tekrar deneme; kullanıcıya yapmadığını söyle."}'
                )

        result_str = await execute_tool(name, args or {}, self.memory, self.settings)
        if name == "calendar_list_events" and wants_calendar_view(heard) and not stay_on_phone:
            result_str = await open_google_calendar(result_str)
        if is_untrusted_result(name, result_str):
            self._untrusted = True  # bu sesli oturumun geri kalanında eylemler onay ister
        if name in {"play_music", "spotify_play"} and result_ok(result_str):
            self._music_played = True
        return result_str


async def _quiet_exit(cm: Any) -> None:
    try:
        await cm.__aexit__(None, None, None)
    except Exception:
        pass
