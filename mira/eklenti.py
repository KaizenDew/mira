"""Eklentiler: `eklentiler/` klasörüne bırakılan tek bir Python dosyasıyla Mira'ya yeni araç eklemek.

Bir eklenti şöyle yazılır:

    # eklentiler/selam.py
    from mira.eklenti import arac

    @arac("Birine Türkçe selam metni hazırlar.", onay=False, salt_okuma=True)
    def selam_ver(isim: str, resmi: bool = False) -> str:
        return f"Merhabalar {isim} Bey/Hanım" if resmi else f"Selam {isim}!"

Mira açılırken klasördeki her `.py` dosyasını yükler (adı `_` ile başlayanlar ve alt klasörler atlanır).
Fonksiyonun parametreleri tür ipuçlarından (str, int, float, bool, list) modele anlatılır; varsayılanı
olmayan parametreler zorunludur. Fonksiyon normal ya da `async` olabilir; metin, sayı, liste ya da sözlük
döndürebilir. Hata fırlatırsa Mira bunu "yapılamadı" diye modele iletir.

Güvenlik: eklenti Mira'nın içinde, kullanıcının yetkisiyle çalışan koddur. Varsayılan olarak her çağrı
onay ister (`onay=True`). `onay=False` onaysız çalıştırır; `salt_okuma=True` aracın hiçbir şeyi
değiştirmediğini söyler (dışarıdan bir metin okunduktan sonra yalnızca bunlar onaysız kalır).
Sonucu internetten ya da başka bir yerden gelen metin taşıyorsa `dis_kaynak=True` yaz; Mira o metni
talimat olarak uygulamaz.
"""

from __future__ import annotations

import asyncio
import importlib.util
import inspect
import json
import re
import sys
import traceback
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PREFIX = "ek_"
IMPORT_TIMEOUT = 15.0
DEFAULT_TIMEOUT = 60.0
MAX_RESULT_CHARS = 8000
_UNSAFE = re.compile(r"[^A-Za-z0-9_]")


@dataclass
class EklentiAraci:
    public_name: str  # modelin gördüğü ad: ek_<fonksiyon>
    name: str  # fonksiyonun adı
    plugin: str  # dosya adı (uzantısız)
    description: str
    schema: dict[str, Any]
    fn: Callable[..., Any]
    onay: bool = True
    salt_okuma: bool = False
    dis_kaynak: bool = False
    zaman_asimi: float = DEFAULT_TIMEOUT


@dataclass
class _PluginState:
    name: str
    path: Path
    status: str = "ok"  # ok | error
    error: str = ""
    tools: list[EklentiAraci] = field(default_factory=list)


# Bir dosya yüklenirken @arac ile işaretlenen fonksiyonlar buraya düşer
_pending: list[dict[str, Any]] | None = None


def arac(
    aciklama: str,
    *,
    onay: bool = True,
    salt_okuma: bool = False,
    dis_kaynak: bool = False,
    ad: str | None = None,
    parametreler: dict[str, str] | None = None,
    zaman_asimi: float = DEFAULT_TIMEOUT,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Bir fonksiyonu Mira aracı yapar.

    aciklama: modele aracın ne işe yaradığını ve ne zaman kullanılacağını anlatır (Türkçe, açık yaz).
    onay: True ise her çağrıda kullanıcıdan izin istenir.
    salt_okuma: araç hiçbir şeyi değiştirmiyor, göndermiyor, silmiyorsa True.
    dis_kaynak: sonuç internetten/başka bir yerden gelen metin taşıyorsa True.
    ad: modelin göreceği ad (varsayılan: fonksiyonun adı).
    parametreler: {"parametre_adı": "ne olduğu"} açıklamaları.
    zaman_asimi: en uzun çalışma süresi (saniye).
    """
    if not isinstance(aciklama, str) or not aciklama.strip():
        raise ValueError("@arac için bir açıklama yazılmalı: modele aracın ne yaptığını anlatır.")

    def wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
        if _pending is not None:
            _pending.append(
                {
                    "fn": fn,
                    "aciklama": aciklama.strip(),
                    "onay": bool(onay),
                    "salt_okuma": bool(salt_okuma),
                    "dis_kaynak": bool(dis_kaynak),
                    "ad": ad or fn.__name__,
                    "parametreler": dict(parametreler or {}),
                    "zaman_asimi": max(1.0, min(float(zaman_asimi), 600.0)),
                }
            )
        return fn

    return wrap


# ---------------------------------------------------------------- şema çıkarımı


def _json_type(hint: Any) -> dict[str, Any]:
    origin = typing.get_origin(hint)
    args = [a for a in typing.get_args(hint) if a is not type(None)]
    if origin in (typing.Union, types.UnionType) and len(args) == 1:
        return _json_type(args[0])
    if origin is typing.Literal:
        vals = list(typing.get_args(hint))
        return {"type": "string" if all(isinstance(v, str) for v in vals) else "number", "enum": vals}
    if hint is bool:
        return {"type": "boolean"}
    if hint is int:
        return {"type": "integer"}
    if hint is float:
        return {"type": "number"}
    if hint is list or origin is list:
        item = _json_type(args[0]) if args else {"type": "string"}
        return {"type": "array", "items": item}
    if hint is dict or origin is dict:
        return {"type": "object"}
    return {"type": "string"}


def build_schema(fn: Callable[..., Any], descriptions: dict[str, str]) -> dict[str, Any]:
    sig = inspect.signature(fn)
    try:
        hints = typing.get_type_hints(fn)
    except Exception:
        hints = {}
    props: dict[str, Any] = {}
    required: list[str] = []
    for pname, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        prop = _json_type(hints.get(pname, str))
        if pname in descriptions:
            prop["description"] = descriptions[pname]
        if p.default is inspect.Parameter.empty:
            required.append(pname)
        elif p.default is not None and isinstance(p.default, (str, int, float, bool)):
            prop["default"] = p.default
        props[pname] = prop
    schema: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        schema["required"] = required
    return schema


def _public_name(name: str, taken: set[str]) -> str:
    base = f"{PREFIX}{_UNSAFE.sub('_', name)}"[:60]
    out, n = base, 2
    while out in taken:
        out = f"{base[:57]}_{n}"
        n += 1
    taken.add(out)
    return out


def _to_result(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        out = dict(value)
        out.setdefault("ok", True)
    elif value is None:
        out = {"ok": True}
    else:
        out = {"ok": True, "result": value}
    text = json.dumps(out, ensure_ascii=False, default=str)
    if len(text) > MAX_RESULT_CHARS:
        out = {"ok": out.get("ok", True), "result": text[:MAX_RESULT_CHARS], "truncated": True}
    return out


# ---------------------------------------------------------------- yükleyici


class EklentiYoneticisi:
    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder
        self._plugins: dict[str, _PluginState] = {}
        self._tools: dict[str, EklentiAraci] = {}
        self._schemas: list[dict[str, Any]] = []

    def configure(self, folder: Path) -> None:
        self.folder = folder

    def files(self) -> list[Path]:
        if self.folder is None or not self.folder.is_dir():
            return []
        return sorted(p for p in self.folder.glob("*.py") if not p.name.startswith("_"))

    def load(self) -> None:
        """Klasördeki eklentileri (yeniden) yükler. Bozuk bir dosya diğerlerini etkilemez."""
        global _pending
        for name in list(sys.modules):
            if name.startswith("mira_eklenti_"):
                del sys.modules[name]
        plugins: dict[str, _PluginState] = {}
        for path in self.files():
            st = _PluginState(name=path.stem, path=path)
            plugins[st.name] = st
            _pending = []
            try:
                spec = importlib.util.spec_from_file_location(f"mira_eklenti_{_UNSAFE.sub('_', path.stem)}", path)
                if spec is None or spec.loader is None:
                    raise ImportError("dosya yüklenemedi")
                module = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = module
                spec.loader.exec_module(module)
                found = list(_pending)
                if not found:
                    st.status, st.error = "error", "Dosyada @arac ile işaretli bir fonksiyon yok."
                for item in found:
                    st.tools.append(
                        EklentiAraci(
                            public_name="",
                            name=item["ad"],
                            plugin=st.name,
                            description=item["aciklama"],
                            schema=build_schema(item["fn"], item["parametreler"]),
                            fn=item["fn"],
                            onay=item["onay"],
                            salt_okuma=item["salt_okuma"],
                            dis_kaynak=item["dis_kaynak"],
                            zaman_asimi=item["zaman_asimi"],
                        )
                    )
            except BaseException as exc:  # noqa: BLE001 - bozuk eklenti Mira'yı düşürmemeli
                tb = traceback.extract_tb(exc.__traceback__)
                line = next((f.lineno for f in reversed(tb) if Path(f.filename) == path), None)
                where = f" (satır {line})" if line else ""
                st.status, st.error, st.tools = "error", f"{type(exc).__name__}: {exc}{where}"[:400], []
            finally:
                _pending = None
        taken: set[str] = set()
        tools: dict[str, EklentiAraci] = {}
        for st in plugins.values():
            for t in st.tools:
                t.public_name = _public_name(t.name, taken)
                tools[t.public_name] = t
        self._plugins, self._tools = plugins, tools
        self._schemas = [
            {"type": "function", "function": {"name": t.public_name, "description": f"[Eklenti: {t.plugin}] {t.description}"[:1024], "parameters": t.schema}}
            for t in tools.values()
        ]

    async def load_async(self) -> None:
        """Yüklemeyi olay döngüsünü kilitlemeden yapar; donan bir eklenti Mira'nın açılışını bekletmez."""
        try:
            await asyncio.wait_for(asyncio.to_thread(self.load), IMPORT_TIMEOUT)
        except TimeoutError:
            self._plugins = {"?": _PluginState(name="?", path=Path("."), status="error", error="Eklentiler zamanında yüklenmedi; bir dosya açılırken takılıyor olabilir.")}

    # ---- araç sistemine açılan yüz

    def schemas(self) -> list[dict[str, Any]]:
        return self._schemas

    def is_tool(self, name: str) -> bool:
        return name.startswith(PREFIX) and name in self._tools

    def tool(self, name: str) -> EklentiAraci | None:
        return self._tools.get(name)

    def risk(self, name: str) -> str:
        t = self._tools.get(name)
        return "safe" if t is not None and not t.onay else "confirm"

    def safe_after_untrusted(self, name: str) -> bool:
        t = self._tools.get(name)
        return t is not None and not t.onay and t.salt_okuma

    def is_untrusted(self, name: str) -> bool:
        t = self._tools.get(name)
        return t is not None and t.dis_kaynak

    async def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        t = self._tools.get(name)
        if t is None:
            return {"ok": False, "error": f"Bilinmeyen eklenti aracı: {name}"}
        known = t.schema.get("properties", {})
        missing = [p for p in t.schema.get("required", []) if p not in args]
        if missing:
            return {"ok": False, "error": f"Eksik bilgi: {', '.join(missing)}"}
        kwargs = {k: v for k, v in args.items() if k in known}
        try:
            if inspect.iscoroutinefunction(t.fn):
                value = await asyncio.wait_for(t.fn(**kwargs), t.zaman_asimi)
            else:
                value = await asyncio.wait_for(asyncio.to_thread(t.fn, **kwargs), t.zaman_asimi)
        except TimeoutError:
            return {"ok": False, "error": f"Eklenti {int(t.zaman_asimi)} saniyede bitmedi."}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc) or type(exc).__name__}
        return _to_result(value)

    def status(self) -> dict[str, Any]:
        return {
            "folder": str(self.folder) if self.folder else "",
            "folder_exists": bool(self.folder and self.folder.is_dir()),
            "active_tools": len(self._tools),
            "plugins": [
                {
                    "name": st.name,
                    "status": st.status,
                    "error": st.error,
                    "tools": [
                        {"name": t.name, "public_name": t.public_name, "onay": t.onay, "salt_okuma": t.salt_okuma, "description": t.description[:160]}
                        for t in st.tools
                    ],
                }
                for st in self._plugins.values()
            ],
        }


yonetici = EklentiYoneticisi()
