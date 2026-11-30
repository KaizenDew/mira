"""MCP (Model Context Protocol) istemcisi: başkalarının yazdığı MCP sunucularını Mira'ya araç olarak bağlar.

Ayarlar `data/mcp.json` dosyasındadır (yeri MCP_CONFIG ile değiştirilebilir). Biçim Claude Desktop ve
Cursor'daki "mcpServers" ile aynıdır, internette bulunan ayar kopyalanıp yapıştırılabilir:

    {
      "mcpServers": {
        "dosyalar": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:/Notlar"],
                     "trust": "read_only"},
        "github": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"],
                   "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": "${GITHUB_TOKEN}"}, "tools": ["search_repositories"]},
        "uzak": {"url": "https://ornek.com/mcp", "headers": {"Authorization": "Bearer ${UZAK_ANAHTAR}"}}
      },
      "maxTools": 40
    }

Mira'ya eklenen alanlar: "trust" ("ask" varsayılan; "read_only" ise sunucunun salt okuma dediği araçlar
onaysız çalışır), "tools" (yalnızca bu araçlar açılır), "autoApprove" (bu araçlar onay sormaz; Cline'daki
alanla aynı ad), "disabled", "timeout" (saniye). `${AD}` değerleri
.env dosyasından okunur; böylece şifreler bu dosyaya yazılmaz.

Güvenlik: bir MCP sunucusu bilgisayarda kod çalıştıran bir programdır. Araçları varsayılan olarak onay
ister ve dönen her cevap dışarıdan gelen (güvenilmeyen) metin sayılır.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PREFIX = "mcp_"
DEFAULT_MAX_TOOLS = 40
DEFAULT_TIMEOUT = 60.0
START_TIMEOUT = 45.0
MAX_RESTARTS = 3  # kendiliğinden yeniden başlatma sınırı...
RESTART_WINDOW = 300.0  # ...bu kadar saniye içinde
MAX_RESULT_CHARS = 8000
_NAME_OK = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_UNSAFE = re.compile(r"[^A-Za-z0-9_]")
_TRUST = {"ask", "read_only"}


class ConfigError(ValueError):
    """mcp.json okunamadı ya da bir sunucunun ayarı hatalı."""


@dataclass
class ServerConfig:
    name: str
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    trust: str = "ask"
    tools: list[str] | None = None
    auto_approve: list[str] = field(default_factory=list)  # kullanıcının onaysız çalışmasına izin verdiği araçlar
    disabled: bool = False
    timeout: float = DEFAULT_TIMEOUT

    @property
    def kind(self) -> str:
        return "http" if self.url else "stdio"


@dataclass
class McpTool:
    public_name: str  # modelin gördüğü ad: mcp_<sunucu>_<araç>
    server: str
    name: str  # sunucudaki asıl ad
    description: str
    schema: dict[str, Any]
    read_only: bool
    destructive: bool


@dataclass
class _ServerState:
    config: ServerConfig
    status: str = "off"  # off | starting | ready | error | disabled
    error: str = ""
    tools: list[McpTool] = field(default_factory=list)
    hidden_tools: int = 0  # araç sınırı yüzünden modele gösterilmeyenler
    client: Any = None
    task: asyncio.Task[None] | None = None
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    restarts: list[float] = field(default_factory=list)  # kendiliğinden yeniden başlatma zamanları
    restart_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    restarting: bool = False  # yeniden başlarken araçları listede kalır; gelen çağrı açılmasını bekler


# ---------------------------------------------------------------- ayar dosyası


def _expand(value: str, missing: set[str]) -> str:
    def repl(m: re.Match[str]) -> str:
        val = os.environ.get(m.group(1))
        if val is None:
            missing.add(m.group(1))
            return ""
        return val

    return _ENV_REF.sub(repl, value)


def _str_map(raw: Any, what: str, name: str) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ConfigError(f"'{name}': {what} bir sözlük olmalı.")
    return {str(k): str(v) for k, v in raw.items()}


def parse_server(name: str, raw: Any) -> ServerConfig:
    if not _NAME_OK.match(name):
        raise ConfigError(f"'{name}': sunucu adı yalnızca harf, rakam, - ve _ içerebilir (en çok 32 karakter).")
    if not isinstance(raw, dict):
        raise ConfigError(f"'{name}': ayar bir sözlük olmalı.")
    command = str(raw.get("command") or "").strip()
    url = str(raw.get("url") or "").strip()
    if bool(command) == bool(url):
        raise ConfigError(f"'{name}': ya 'command' ya da 'url' yazılmalı (ikisi birden değil).")
    if url and not url.startswith(("http://", "https://")):
        raise ConfigError(f"'{name}': 'url' http:// ya da https:// ile başlamalı.")
    args = raw.get("args") or []
    if not isinstance(args, list):
        raise ConfigError(f"'{name}': 'args' bir liste olmalı.")
    trust = str(raw.get("trust") or "ask")
    if trust not in _TRUST:
        raise ConfigError(f"'{name}': 'trust' yalnızca \"ask\" ya da \"read_only\" olabilir.")
    tools = raw.get("tools")
    if tools is not None and (not isinstance(tools, list) or not all(isinstance(t, str) for t in tools)):
        raise ConfigError(f"'{name}': 'tools' araç adlarından oluşan bir liste olmalı.")
    auto_approve = raw.get("autoApprove") or []
    if not isinstance(auto_approve, list) or not all(isinstance(t, str) for t in auto_approve):
        raise ConfigError(f"'{name}': 'autoApprove' araç adlarından oluşan bir liste olmalı.")
    try:
        timeout = float(raw.get("timeout") or DEFAULT_TIMEOUT)
    except (TypeError, ValueError):
        raise ConfigError(f"'{name}': 'timeout' saniye cinsinden bir sayı olmalı.") from None
    return ServerConfig(
        name=name,
        command=command,
        args=[str(a) for a in args],
        env=_str_map(raw.get("env"), "'env'", name),
        cwd=str(raw["cwd"]) if raw.get("cwd") else None,
        url=url,
        headers=_str_map(raw.get("headers"), "'headers'", name),
        trust=trust,
        tools=tools,
        auto_approve=auto_approve,
        disabled=bool(raw.get("disabled", False)),
        timeout=max(1.0, min(timeout, 600.0)),
    )


def load_config(path: Path) -> tuple[list[ServerConfig], int, list[str]]:
    """(sunucular, araç_sınırı, hatalar). Dosya yoksa boş liste; hatalı sunucular atlanır, hata listelenir."""
    if not path.exists():
        return [], DEFAULT_MAX_TOOLS, []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        hint = ""
        if isinstance(exc, json.JSONDecodeError) and "escape" in exc.msg:
            hint = " Windows yollarında \\ yerine / kullan (ör. C:/Users/...) ya da \\\\ yaz."
        elif isinstance(exc, json.JSONDecodeError):
            hint = " Virgül, tırnak ya da parantez eksik olabilir; JSON'da yorum satırı kullanılamaz."
        return [], DEFAULT_MAX_TOOLS, [f"{path.name} okunamadı: {exc}.{hint}"]
    if not isinstance(data, dict):
        return [], DEFAULT_MAX_TOOLS, [f"{path.name}: en dışta bir sözlük olmalı."]
    servers_raw = data.get("mcpServers") or {}
    if not isinstance(servers_raw, dict):
        return [], DEFAULT_MAX_TOOLS, [f"{path.name}: 'mcpServers' bir sözlük olmalı."]
    try:
        max_tools = int(data.get("maxTools", DEFAULT_MAX_TOOLS))
    except (TypeError, ValueError):
        max_tools = DEFAULT_MAX_TOOLS
    servers, errors = [], []
    for name, raw in servers_raw.items():
        try:
            servers.append(parse_server(str(name), raw))
        except ConfigError as exc:
            errors.append(str(exc))
    return servers, max(0, max_tools), errors


# ---------------------------------------------------------------- araç dönüşümleri


def public_name(server: str, tool: str, taken: set[str]) -> str:
    """OpenAI ve Gemini'nin kabul ettiği, en çok 64 karakterlik, benzersiz bir ad."""
    base = f"{PREFIX}{_UNSAFE.sub('_', server)}_{_UNSAFE.sub('_', tool)}"
    name = base
    if len(name) > 64 or name in taken:
        digest = hashlib.sha1(f"{server}/{tool}".encode()).hexdigest()[:6]
        name = f"{base[:57]}_{digest}"
    taken.add(name)
    return name


_DROP_KEYS = {"$schema", "$id", "$comment"}


def clean_schema(schema: Any) -> dict[str, Any]:
    """Model sağlayıcılarının takıldığı meta alanları atar; kök her zaman bir nesne olur."""

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items() if k not in _DROP_KEYS}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    out = walk(schema) if isinstance(schema, dict) else {}
    if out.get("type") != "object":
        out = {"type": "object", "properties": {}}
    if not isinstance(out.get("properties"), dict):
        out["properties"] = {}
    return out


def to_openai(tool: McpTool) -> dict[str, Any]:
    desc = f"[{tool.server} MCP] {tool.description}".strip()
    return {"type": "function", "function": {"name": tool.public_name, "description": desc[:1024], "parameters": tool.schema}}


def result_to_dict(server: str, result: Any) -> dict[str, Any]:
    """MCP CallToolResult -> Mira'nın araç sonucu sözlüğü (uzun metin kısaltılır, görseller atlanır)."""
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        kind = getattr(block, "type", "")
        if kind == "text":
            parts.append(block.text)
        elif kind in {"image", "audio"}:
            parts.append(f"[{kind}: {getattr(block, 'mime_type', '')}, gösterilmedi]")
        elif kind == "resource":
            res = getattr(block, "resource", None)
            text = getattr(res, "text", None)
            parts.append(text if text is not None else f"[dosya: {getattr(res, 'uri', '')}]")
        elif kind == "resource_link":
            parts.append(f"[bağlantı: {getattr(block, 'uri', '')}]")
    structured = getattr(result, "structured_content", None)
    if not parts and structured is not None:
        parts.append(json.dumps(structured, ensure_ascii=False, default=str))
    text = "\n".join(parts)
    truncated = len(text) > MAX_RESULT_CHARS
    if truncated:
        text = text[:MAX_RESULT_CHARS]
    out: dict[str, Any] = {"ok": not getattr(result, "is_error", False), "server": server}
    if out["ok"]:
        out["result"] = text
    else:
        out["error"] = text or "MCP aracı hata döndü."
    if truncated:
        out["truncated"] = True
    return out


def _leaf(exc: BaseException) -> BaseException:
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


def _is_closed(exc: BaseException) -> bool:
    import anyio

    leaf = _leaf(exc)
    closed = (anyio.ClosedResourceError, anyio.BrokenResourceError, anyio.EndOfStream, BrokenPipeError, ConnectionResetError)
    return isinstance(leaf, closed) or "connection closed" in str(leaf).lower()


def _is_timeout(exc: BaseException) -> bool:
    leaf = _leaf(exc)
    return isinstance(leaf, TimeoutError) or "timed out" in str(leaf).lower()


def _short_error(exc: BaseException) -> str:
    """anyio görev grubu hataları iç içe gelir; en içteki anlamlı mesajı çıkarır."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    if isinstance(exc, FileNotFoundError):
        return f"Program bulunamadı: {exc.filename or exc}. Kurulu ve PATH'te mi?"
    msg = str(exc) or type(exc).__name__
    return msg[:300]


# ---------------------------------------------------------------- yönetici


class McpManager:
    """Sunucuları başlatır/durdurur, araçlarını listeler ve çağrıları ilgili sunucuya iletir.

    Her sunucu kendi asyncio görevinde açık durur (MCP istemcisi girildiği görevde kapatılmalı).
    Bütün çağrılar Mira sunucusunun olay döngüsünden gelir.
    """

    def __init__(self, config_path: Path | None = None, log_dir: Path | None = None) -> None:
        self.config_path = config_path
        self.log_dir = log_dir
        self.max_tools = DEFAULT_MAX_TOOLS
        self.config_errors: list[str] = []
        self._servers: dict[str, _ServerState] = {}
        self._tools: dict[str, McpTool] = {}
        self._schemas: list[dict[str, Any]] = []
        self._lock = asyncio.Lock()
        self._bg: set[asyncio.Task[bool]] = set()

    def configure(self, config_path: Path, log_dir: Path) -> None:
        self.config_path = config_path
        self.log_dir = log_dir

    # ---- başlatma / durdurma

    async def start(self, wait: bool = True) -> None:
        async with self._lock:
            await self._start(wait)

    async def _start(self, wait: bool = True) -> None:
        if self.config_path is None:
            return
        configs, self.max_tools, self.config_errors = load_config(self.config_path)
        for cfg in configs:
            st = _ServerState(config=cfg)
            self._servers[cfg.name] = st
            if cfg.disabled:
                st.status = "disabled"
                continue
            self._launch(st)
        if wait:
            await self.wait_ready()

    def _launch(self, st: _ServerState) -> None:
        st.status, st.error = "starting", ""
        if not st.restarting:
            st.tools = []
        st.stop, st.ready = asyncio.Event(), asyncio.Event()
        st.task = asyncio.create_task(self._run(st), name=f"mcp-{st.config.name}")

    async def wait_ready(self, timeout: float = START_TIMEOUT) -> None:
        pending = [st.ready.wait() for st in self._servers.values() if st.status == "starting"]
        if pending:
            try:
                await asyncio.wait_for(asyncio.gather(*pending), timeout)
            except TimeoutError:
                pass
        for st in self._servers.values():
            if st.status == "starting":
                st.status, st.error = "error", "Sunucu zamanında açılmadı."
        self._rebuild()

    async def stop(self) -> None:
        async with self._lock:
            await self._stop()

    async def _stop(self) -> None:
        for st in self._servers.values():
            st.stop.set()
        tasks = [st.task for st in self._servers.values() if st.task]
        if tasks:
            _done, still = await asyncio.wait(tasks, timeout=5)
            for t in still:
                t.cancel()
        self._servers.clear()
        self._rebuild()

    async def reload(self) -> None:
        """Ayar dosyasını yeniden okur. Üst üste basılan "Yeniden yükle"ler sırayla çalışır."""
        async with self._lock:
            await self._stop()
            await self._start(wait=True)

    async def _restart(self, st: _ServerState) -> bool:
        """Çöken bir sunucuyu yeniden başlatır (5 dakikada en çok 3 kez; sürekli çöken sunucu bırakılır)."""
        async with st.restart_lock:
            if st.status == "ready" and st.client is not None:
                return True  # başka bir çağrı zaten yeniden başlattı
            if self._servers.get(st.config.name) is not st or st.config.disabled:
                return False
            now = time.monotonic()
            st.restarts = [t for t in st.restarts if now - t < RESTART_WINDOW]
            if len(st.restarts) >= MAX_RESTARTS:
                st.status, st.error = "error", "Sunucu üst üste çöktü; Ayarlar'dan yeniden yükle."
                self._rebuild()
                return False
            st.restarts.append(now)
            st.restarting = True
            try:
                st.stop.set()
                if st.task and not st.task.done():
                    _done, still = await asyncio.wait({st.task}, timeout=5)
                    for t in still:
                        t.cancel()
                self._launch(st)
                try:
                    await asyncio.wait_for(st.ready.wait(), START_TIMEOUT)
                except TimeoutError:
                    pass
                if st.status == "starting":
                    st.status, st.error = "error", "Sunucu zamanında açılmadı."
            finally:
                st.restarting = False
                self._rebuild()
            return st.status == "ready"

    async def set_enabled(self, name: str, enabled: bool) -> None:
        """mcp.json'daki "disabled" alanını değiştirir ve o sunucuyu açar/kapatır."""
        if self.config_path is None or not self.config_path.exists():
            raise ConfigError("mcp.json yok.")
        data = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
        servers = data.get("mcpServers") or {}
        if name not in servers:
            raise ConfigError(f"'{name}' adlı bir MCP sunucusu yok.")
        if enabled:
            servers[name].pop("disabled", None)
        else:
            servers[name]["disabled"] = True
        tmp = self.config_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.config_path)
        await self.reload()

    async def _run(self, st: _ServerState) -> None:
        from mcp import Client

        cfg = st.config
        log = None
        try:
            async with contextlib.AsyncExitStack() as stack:
                if cfg.kind == "stdio":
                    transport, log = self._stdio_transport(cfg)
                else:
                    http, transport = self._http_transport(cfg)
                    await stack.enter_async_context(http)
                client = await stack.enter_async_context(Client(transport, read_timeout_seconds=cfg.timeout))
                st.tools = await self._list_tools(client, cfg)
                st.client = client
                st.status = "ready"
                st.ready.set()
                self._rebuild()
                await st.stop.wait()
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 - bozuk bir sunucu Mira'yı düşürmemeli
            st.status, st.error = "error", _short_error(exc)
        finally:
            st.client = None
            if st.status == "ready":
                st.status = "off"
            st.ready.set()
            if log is not None:
                log.close()
            self._rebuild()

    def _stdio_transport(self, cfg: ServerConfig) -> tuple[Any, Any]:
        from mcp.client.stdio import StdioServerParameters, stdio_client

        missing: set[str] = set()
        env = {k: _expand(v, missing) for k, v in cfg.env.items()}
        args = [_expand(a, missing) for a in cfg.args]
        if missing:
            raise ConfigError(f".env dosyasında eksik: {', '.join(sorted(missing))}")
        log = None
        if self.log_dir is not None:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            log = (self.log_dir / f"mcp-{cfg.name}.log").open("a", encoding="utf-8")
        params = StdioServerParameters(command=cfg.command, args=args, env=env or None, cwd=cfg.cwd)
        return (stdio_client(params, errlog=log) if log else stdio_client(params)), log

    def _http_transport(self, cfg: ServerConfig) -> Any:
        import httpx2
        from mcp.client.streamable_http import streamable_http_client

        missing: set[str] = set()
        headers = {k: _expand(v, missing) for k, v in cfg.headers.items()}
        url = _expand(cfg.url, missing)
        if missing:
            raise ConfigError(f".env dosyasında eksik: {', '.join(sorted(missing))}")
        http = httpx2.AsyncClient(headers=headers, timeout=httpx2.Timeout(30.0, read=300.0))
        return http, streamable_http_client(url, http_client=http)

    async def _list_tools(self, client: Any, cfg: ServerConfig) -> list[McpTool]:
        raw: list[Any] = []
        cursor = None
        for _ in range(20):  # sayfalı liste; sonsuz döngüye karşı sınır
            page = await client.list_tools(cursor=cursor)
            raw.extend(page.tools)
            cursor = page.next_cursor
            if not cursor:
                break
        wanted = set(cfg.tools) if cfg.tools is not None else None
        out = []
        for t in raw:
            if wanted is not None and t.name not in wanted:
                continue
            ann = t.annotations
            out.append(
                McpTool(
                    public_name="",
                    server=cfg.name,
                    name=t.name,
                    description=(t.description or (ann.title if ann and ann.title else "") or t.name).strip(),
                    schema=clean_schema(t.input_schema),
                    read_only=bool(ann and ann.read_only_hint),
                    destructive=bool(ann and ann.destructive_hint),
                )
            )
        return out

    def _rebuild(self) -> None:
        """Modele gösterilecek araç listesini yeniler (ayar sırasıyla, araç sınırına kadar)."""
        taken: set[str] = set()
        tools: dict[str, McpTool] = {}
        for st in self._servers.values():
            st.hidden_tools = 0
            if st.status != "ready" and not st.restarting:
                continue
            for t in st.tools:
                if len(tools) >= self.max_tools:
                    st.hidden_tools += 1
                    continue
                t.public_name = public_name(t.server, t.name, taken)
                tools[t.public_name] = t
        self._tools = tools
        self._schemas = [to_openai(t) for t in tools.values()]

    # ---- Mira'nın araç sistemine açılan yüz

    def schemas(self) -> list[dict[str, Any]]:
        return self._schemas

    def is_tool(self, name: str) -> bool:
        return name.startswith(PREFIX) and name in self._tools

    def tool(self, name: str) -> McpTool | None:
        return self._tools.get(name)

    def _auto_approved(self, t: McpTool) -> bool:
        st = self._servers.get(t.server)
        return bool(st and t.name in st.config.auto_approve)

    def risk(self, name: str) -> str:
        """Onaysız ('safe') çalışan MCP araçları:
        - kullanıcının autoApprove listesine açıkça yazdıkları (sunucunun işaretinden bağımsız; bazı sunucular,
          ör. Playwright, okuma dışındaki her aracı 'yıkıcı' işaretler),
        - read_only güveni verilen sunucunun salt okuma deyip yıkıcı demediği araçlar."""
        t = self._tools.get(name)
        st = self._servers.get(t.server) if t else None
        if t is None or st is None:
            return "confirm"
        if self._auto_approved(t):
            return "safe"
        return "safe" if st.config.trust == "read_only" and t.read_only and not t.destructive else "confirm"

    def safe_after_untrusted(self, name: str) -> bool:
        """Dışarıdan gelen metin okunduktan sonra onaysız kalabilecekler: yalnızca onaysız ve salt okuma olanlar.
        autoApprove'daki bir sayfa açma aracı bile o noktada onay ister; sayfadaki gizli bir talimat
        onu veri taşıyan bir adrese gönderemesin."""
        t = self._tools.get(name)
        return t is not None and t.read_only and not t.destructive and self.risk(name) == "safe"

    def always_confirm(self, name: str) -> bool:
        """Sunucunun açıkça 'yıkıcı' dediği araçlar 'autonomous' modda bile onay ister (autoApprove'dakiler hariç)."""
        t = self._tools.get(name)
        return t is None or (t.destructive and not self._auto_approved(t))

    async def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        t = self._tools.get(name)
        if t is None:
            return {"ok": False, "error": f"Bilinmeyen MCP aracı: {name}"}
        st = self._servers.get(t.server)
        if st is None:
            return {"ok": False, "error": f"'{t.server}' MCP sunucusu bağlı değil. Ayarlardan yeniden yükleyebilirsin."}
        if st.client is None and not await self._restart(st):
            return {"ok": False, "server": t.server, "error": f"'{t.server}' MCP sunucusu açılamadı: {st.error or 'bağlı değil'}"}
        try:
            result = await st.client.call_tool(t.name, args, read_timeout_seconds=st.config.timeout)
        except Exception as exc:  # noqa: BLE001
            if _is_closed(exc):
                # Sunucu kapanmış: bağlantıyı bırak, arka planda yeniden başlat. Çağrı tekrarlanmaz;
                # sunucuyu çökerten çağrı bir işi yarım yapmış olabilir.
                st.client, st.status, st.error = None, "error", "Sunucu kapandı; yeniden başlatılıyor."
                st.restarting = True
                self._rebuild()
                self._bg.add(task := asyncio.create_task(self._restart(st)))
                task.add_done_callback(self._bg.discard)
                return {"ok": False, "server": t.server, "error": f"'{t.server}' MCP sunucusu kapandı; yeniden başlatılıyor. Biraz sonra tekrar dene."}
            if _is_timeout(exc):
                return {"ok": False, "server": t.server, "error": f"'{t.server}' MCP sunucusu {int(st.config.timeout)} saniyede cevap vermedi."}
            return {"ok": False, "server": t.server, "error": _short_error(exc)}
        return result_to_dict(t.server, result)

    def status(self) -> dict[str, Any]:
        """Ayarlar ekranı için: sunucular, durumları ve araçları (şifreler/başlıklar gösterilmez)."""
        servers = []
        for st in self._servers.values():
            cfg = st.config
            servers.append(
                {
                    "name": cfg.name,
                    "kind": cfg.kind,
                    "target": cfg.url.split("?")[0] if cfg.url else " ".join([cfg.command, *cfg.args[:3]]),
                    "status": st.status,
                    "error": st.error,
                    "trust": cfg.trust,
                    "tools": [
                        {"name": t.name, "public_name": t.public_name, "read_only": t.read_only, "risk": self.risk(t.public_name) if t.public_name in self._tools else "hidden"}
                        for t in st.tools
                    ],
                    "hidden_tools": st.hidden_tools,
                    # autoApprove'da yazılı ama sunucuda olmayan adlar (yazım hatası olabilir)
                    "unknown_auto_approve": [n for n in cfg.auto_approve if n not in {t.name for t in st.tools}]
                    if st.status == "ready"
                    else [],
                }
            )
        return {
            "config_path": str(self.config_path) if self.config_path else "",
            "config_exists": bool(self.config_path and self.config_path.exists()),
            "max_tools": self.max_tools,
            "active_tools": len(self._tools),
            "errors": self.config_errors,
            "servers": servers,
        }


manager = McpManager()
