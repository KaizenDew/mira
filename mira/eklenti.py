"""Eklentiler: `eklentiler/` klasörüne bırakılan tek bir Python dosyasıyla Mira'ya yeni araç eklemek.

Bir eklenti şöyle yazılır:

    # eklentiler/selam.py
    from mira.eklenti import arac

    @arac("Birine Türkçe selam metni hazırlar.", onay=False, salt_okuma=True)
    def selam_ver(isim: str, resmi: bool = False) -> str:
        return f"Merhabalar {isim} Bey/Hanım" if resmi else f"Selam {isim}!"

Mira açılırken klasördeki her `.py` dosyasını yükler (adı `_` ile başlayanlar ve alt klasörler atlanır).
Fonksiyonun parametreleri tür ipuçlarından (str, int, float, bool, list, Literal) modele anlatılır;
modelden gelen değerler bu türlere çevrilir ("2" -> 2, "evet" -> True, "a, b" -> ["a", "b"]).
Varsayılanı olmayan parametreler zorunludur. Fonksiyon normal ya da `async` olabilir; metin, sayı,
liste ya da sözlük döndürebilir. Hata fırlatırsa Mira bunu "yapılamadı" diye modele iletir.

Eklenti kodu Mira'nın kendi olay döngüsünde değil, ayrı iş parçacıklarında çalışır: donan ya da
`sys.exit()` çağıran bir eklenti Mira'yı kilitleyemez ve kapatamaz. Dosya, yeniden yüklenmeden önce
çağrılacak bir `kapat()` fonksiyonu tanımlayabilir (başlattığı zamanlayıcıları durdurmak için).

Güvenlik: eklenti Mira'nın içinde, kullanıcının yetkisiyle çalışan koddur. Varsayılan olarak her çağrı
onay ister (`onay=True`). `onay=False` onaysız çalıştırır; `salt_okuma=True` aracın hiçbir şeyi
değiştirmediğini söyler (dışarıdan bir metin okunduktan sonra yalnızca bunlar onaysız kalır).
Sonucu internetten ya da başka bir yerden gelen metin taşıyorsa `dis_kaynak=True` yaz; Mira o metni
talimat olarak uygulamaz.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import importlib.util
import inspect
import json
import re
import sys
import threading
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
MAX_TOOLS = 40  # modele gösterilecek en çok eklenti aracı; fazlası hem yavaşlatır hem yanlış seçime yol açar
MAX_BUSY = 16  # aynı anda çalışan (ya da donmuş) eklenti çağrılarının toplam sınırı
MAX_BUSY_PER_TOOL = 3  # bir aracın kendi sınırı: donan bir araç yalnızca kendini kilitler
_UNSAFE = re.compile(r"[^A-Za-z0-9_]")
_TR = str.maketrans("çğıöşüÇĞİÖŞÜâîûÂÎÛ", "cgiosuCGIOSUaiuAIU")
_TRUE = {"true", "1", "evet", "e", "yes", "y", "açık", "acik", "on"}
_FALSE = {"false", "0", "hayır", "hayir", "h", "no", "n", "kapalı", "kapali", "off", ""}


def safe_name(text: str) -> str:
    """Türkçe harfleri sadeleştirip OpenAI/Gemini'nin kabul ettiği bir ada çevirir (şarkı_çal -> sarki_cal)."""
    return _UNSAFE.sub("_", text.translate(_TR))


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
    accepts_extra: bool = False  # fonksiyon **kwargs alıyor mu


@dataclass
class _PluginState:
    name: str
    path: Path
    status: str = "ok"  # ok | error
    error: str = ""
    tools: list[EklentiAraci] = field(default_factory=list)
    module: Any = None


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
    if callable(aciklama):
        raise TypeError('@arac parantezle ve bir açıklamayla yazılmalı, ör. @arac("Ne yaptığı ve ne zaman kullanılacağı")')
    if not isinstance(aciklama, str) or not aciklama.strip():
        raise ValueError("@arac için bir açıklama yazılmalı: modele aracın ne yaptığını anlatır.")
    if parametreler is not None and not isinstance(parametreler, dict):
        raise TypeError('parametreler bir sözlük olmalı, ör. {"isim": "Selam verilecek kişi"}')

    def wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
        if not callable(fn):
            raise TypeError("@arac yalnızca bir fonksiyonun üstüne yazılabilir.")
        if _pending is not None:
            _pending.append(
                {
                    "fn": fn,
                    "aciklama": aciklama.strip(),
                    "onay": bool(onay),
                    "salt_okuma": bool(salt_okuma),
                    "dis_kaynak": bool(dis_kaynak),
                    "ad": ad or fn.__name__,
                    "parametreler": {str(k): str(v) for k, v in (parametreler or {}).items()},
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
        if all(isinstance(v, str) for v in vals):
            return {"type": "string", "enum": vals}
        if all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            return {"type": "integer", "enum": vals}
        return {"type": "number", "enum": vals}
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


# ---------------------------------------------------------------- argüman dönüşümü


class ArgError(ValueError):
    pass


def _coerce(name: str, value: Any, prop: dict[str, Any]) -> Any:
    """Modelden gelen değeri şemadaki türe çevirir; olmuyorsa anlaşılır bir hata verir."""
    kind = prop.get("type", "string")
    if value is None:
        return None
    if kind == "boolean":
        if isinstance(value, bool):
            out: Any = value
        elif isinstance(value, (int, float)) and value in (0, 1):
            out = bool(value)
        elif isinstance(value, str) and value.strip().lower() in _TRUE | _FALSE:
            out = value.strip().lower() in _TRUE
        else:
            raise ArgError(f"'{name}' evet/hayır olmalı, '{value}' geldi.")
    elif kind == "integer":
        try:
            if isinstance(value, bool):
                raise ValueError
            num = float(str(value).strip().replace(",", ".")) if not isinstance(value, (int, float)) else value
            if num != int(num):
                raise ValueError
            out = int(num)
        except (TypeError, ValueError, OverflowError):
            raise ArgError(f"'{name}' tam sayı olmalı, '{value}' geldi.") from None
    elif kind == "number":
        try:
            if isinstance(value, bool):
                raise ValueError
            out = float(str(value).strip().replace(",", ".")) if not isinstance(value, (int, float)) else value
        except (TypeError, ValueError):
            raise ArgError(f"'{name}' sayı olmalı, '{value}' geldi.") from None
    elif kind == "array":
        if isinstance(value, str):
            text = value.strip()
            parsed = None
            if text.startswith("["):
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError:
                    parsed = None
            value = parsed if isinstance(parsed, list) else [p.strip() for p in text.split(",") if p.strip()]
        elif not isinstance(value, (list, tuple)):
            value = [value]
        item = prop.get("items") or {"type": "string"}
        out = [_coerce(f"{name}[{i}]", v, item) for i, v in enumerate(value)]
    elif kind == "object":
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                pass
        if not isinstance(value, dict):
            raise ArgError(f"'{name}' bir sözlük olmalı.")
        out = value
    else:  # string
        out = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else str(value)
    enum = prop.get("enum")
    if enum is not None and out not in enum:
        raise ArgError(f"'{name}' şunlardan biri olmalı: {', '.join(map(str, enum))}. '{value}' geldi.")
    return out


def prepare_args(t: EklentiAraci, args: dict[str, Any]) -> dict[str, Any]:
    props = t.schema.get("properties", {})
    missing = [p for p in t.schema.get("required", []) if args.get(p) is None]
    if missing:
        raise ArgError(f"Eksik bilgi: {', '.join(missing)}")
    out = {}
    for key, value in args.items():
        if key in props:
            out[key] = _coerce(key, value, props[key])
        elif t.accepts_extra:
            out[key] = value
    return out


# ---------------------------------------------------------------- yardımcılar


def _public_name(name: str, taken: set[str]) -> str:
    base = f"{PREFIX}{safe_name(name)}"[:60]
    out, n = base, 2
    while out in taken:
        out = f"{base[:57]}_{n}"
        n += 1
    taken.add(out)
    return out


def _to_result(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        out = {str(k): v for k, v in value.items()}
        out.setdefault("ok", True)
    elif value is None:
        out = {"ok": True}
    else:
        out = {"ok": True, "result": value}
    text = json.dumps(out, ensure_ascii=False, default=str)
    if len(text) > MAX_RESULT_CHARS:
        out = {"ok": out.get("ok", True), "result": text[:MAX_RESULT_CHARS], "truncated": True}
    return out


def describe_load_error(exc: BaseException, path: Path) -> str:
    """Yükleme hatasını eklentiyi yazan kişinin anlayacağı dille anlatır."""
    if isinstance(exc, SyntaxError):
        if "utf-8" in str(exc).lower() or "unicode" in str(exc).lower():
            return (
                f"Dosya UTF-8 olarak kaydedilmemiş (satır {exc.lineno}). Not Defteri'nde Farklı Kaydet → "
                "Kodlama: UTF-8 seçip yeniden kaydet."
            )
        return f"Yazım hatası (satır {exc.lineno}): {exc.msg}"
    if isinstance(exc, ModuleNotFoundError) and exc.name:
        pkg = exc.name.split(".")[0]
        return (
            f"'{pkg}' paketi kurulu değil. Kurmak için Mira klasöründe: .venv\\Scripts\\pip install {pkg} "
            "(paketin pip'teki adı farklı olabilir)."
        )
    tb = traceback.extract_tb(exc.__traceback__)
    line = next((f.lineno for f in reversed(tb) if Path(f.filename) == path), None)
    where = f" (satır {line})" if line else ""
    if isinstance(exc, SystemExit):
        return f"Dosya yüklenirken sys.exit() çağrıldı{where}; eklentiler Mira'yı kapatamaz."
    return f"{type(exc).__name__}: {exc}{where}"


def _invoke(fn: Callable[..., Any], kwargs: dict[str, Any]) -> tuple[bool, Any]:
    """Eklenti fonksiyonunu ayrı bir iş parçacığında çalıştırır. async ise kendi olay döngüsünde;
    böylece eklentideki time.sleep gibi bir hata Mira'nın olay döngüsünü kilitlemez."""
    try:
        value = fn(**kwargs)
        if inspect.isawaitable(value):
            value = asyncio.run(_await(value))
        return True, value
    except SystemExit:
        return False, "Eklenti Mira'yı kapatmaya çalıştı (sys.exit); engellendi."
    except KeyboardInterrupt:
        return False, "Eklenti yarıda kesildi."
    except BaseException as exc:  # noqa: BLE001
        return False, str(exc) or type(exc).__name__


async def _await(aw: Any) -> Any:
    return await aw


# ---------------------------------------------------------------- yönetici


class EklentiYoneticisi:
    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder
        self._plugins: dict[str, _PluginState] = {}
        self._tools: dict[str, EklentiAraci] = {}
        self._schemas: list[dict[str, Any]] = []
        self._load_lock = threading.Lock()
        self._busy: dict[str, int] = {}
        self._busy_lock = threading.Lock()
        self.notice = ""  # yükleme genelindeki uyarı (ör. araç sınırı, zaman aşımı)

    def configure(self, folder: Path) -> None:
        self.folder = folder

    def files(self) -> list[Path]:
        if self.folder is None or not self.folder.is_dir():
            return []
        return sorted(p for p in self.folder.glob("*.py") if not p.name.startswith("_"))

    def _teardown(self, plugins: dict[str, _PluginState]) -> None:
        """Eski eklentilerin kapat() fonksiyonunu çağırır (zamanlayıcı, arka plan iş parçacığı...)."""
        for st in plugins.values():
            fn = getattr(st.module, "kapat", None)
            if callable(fn):
                t = threading.Thread(target=_invoke, args=(fn, {}), daemon=True, name=f"mira-eklenti-kapat-{st.name}")
                t.start()
                t.join(5)

    def load(self) -> None:
        """Klasördeki eklentileri (yeniden) yükler. Bozuk bir dosya diğerlerini etkilemez."""
        global _pending
        if not self._load_lock.acquire(timeout=IMPORT_TIMEOUT):
            self.notice = "Önceki yükleme hâlâ sürüyor; bir eklenti açılırken takılıyor olabilir."
            return
        try:
            self._teardown(self._plugins)
            for name in list(sys.modules):
                if name.startswith("mira_eklenti_"):
                    del sys.modules[name]
            plugins: dict[str, _PluginState] = {}
            for index, path in enumerate(self.files()):
                st = _PluginState(name=path.stem, path=path)
                plugins[st.name] = st
                _pending = []
                try:
                    spec = importlib.util.spec_from_file_location(f"mira_eklenti_{index}_{safe_name(path.stem)}", path)
                    if spec is None or spec.loader is None:
                        raise ImportError("dosya yüklenemedi")
                    module = importlib.util.module_from_spec(spec)
                    sys.modules[spec.name] = module
                    # Kaynaktan derle, __pycache__'e bakma: aynı saniyede aynı boyutta değişen dosyada
                    # Python eski .pyc'yi geçerli sayar ve yeniden yükleme eski kodu çalıştırır.
                    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
                    st.module = module
                    if not _pending:
                        st.status, st.error = "error", 'Dosyada @arac("...") ile işaretli bir fonksiyon yok.'
                    for item in _pending:
                        params = inspect.signature(item["fn"]).parameters.values()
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
                                accepts_extra=any(p.kind is p.VAR_KEYWORD for p in params),
                            )
                        )
                except BaseException as exc:  # noqa: BLE001 - bozuk eklenti Mira'yı düşürmemeli
                    st.status, st.error, st.tools = "error", describe_load_error(exc, path)[:400], []
                finally:
                    _pending = None
                if st.error:
                    print(f"[Mira Eklenti] {st.name}: {st.error}", flush=True)
            taken: set[str] = set()
            tools: dict[str, EklentiAraci] = {}
            hidden = 0
            for st in plugins.values():
                for t in st.tools:
                    if len(tools) >= MAX_TOOLS:
                        hidden += 1
                        continue
                    t.public_name = _public_name(t.name, taken)
                    tools[t.public_name] = t
            self.notice = f"Araç sınırı ({MAX_TOOLS}) aşıldı; {hidden} araç kapalı." if hidden else ""
            self._plugins, self._tools = plugins, tools
            self._schemas = [
                {
                    "type": "function",
                    "function": {"name": t.public_name, "description": f"[Eklenti: {t.plugin}] {t.description}"[:1024], "parameters": t.schema},
                }
                for t in tools.values()
            ]
        finally:
            self._load_lock.release()

    async def load_async(self) -> None:
        """Yüklemeyi ayrı bir iş parçacığında yapar; donan bir eklenti Mira'nın açılışını bekletmez."""
        loop = asyncio.get_running_loop()
        done: asyncio.Future[None] = loop.create_future()

        def work() -> None:
            try:
                self.load()
            finally:
                loop.call_soon_threadsafe(lambda: done.done() or done.set_result(None))

        threading.Thread(target=work, daemon=True, name="mira-eklenti-yukle").start()
        try:
            await asyncio.wait_for(asyncio.shield(done), IMPORT_TIMEOUT)
        except TimeoutError:
            self.notice = "Eklentiler zamanında yüklenmedi; bir dosya açılırken takılıyor olabilir."

    def close(self) -> None:
        """Mira kapanırken eklentilerin kapat() fonksiyonlarını çağırır."""
        self._teardown(self._plugins)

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

    def _release(self, name: str) -> None:
        with self._busy_lock:
            self._busy[name] = self._busy.get(name, 1) - 1

    async def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        t = self._tools.get(name)
        if t is None:
            return {"ok": False, "error": f"Bilinmeyen eklenti aracı: {name}"}
        try:
            kwargs = prepare_args(t, args if isinstance(args, dict) else {})
        except ArgError as exc:
            return {"ok": False, "error": str(exc)}
        with self._busy_lock:
            if self._busy.get(name, 0) >= MAX_BUSY_PER_TOOL:
                return {"ok": False, "error": "Bu araç meşgul: önceki çağrıları hâlâ bitmedi, donmuş olabilir. Biraz sonra dene ya da Mira'yı yeniden başlat."}
            if sum(self._busy.values()) >= MAX_BUSY:
                return {"ok": False, "error": "Eklentiler meşgul: çok sayıda çağrı hâlâ bitmedi. Mira'yı yeniden başlat."}
            self._busy[name] = self._busy.get(name, 0) + 1
        # Her çağrı kendi arka plan (daemon) iş parçacığında: donan bir eklenti Mira'nın ortak iş havuzunu
        # doldurmaz ve Mira kapanırken onu beklemez. Sayaç, iş parçacığı gerçekten bitince düşer.
        cf: concurrent.futures.Future[tuple[bool, Any]] = concurrent.futures.Future()

        def run() -> None:
            try:
                result = _invoke(t.fn, kwargs)
                if not cf.done():  # süre dolduysa bekleyen kalmadı; sonucu bırak
                    try:
                        cf.set_result(result)
                    except concurrent.futures.InvalidStateError:
                        pass
            finally:
                self._release(name)

        threading.Thread(target=run, daemon=True, name=f"mira-eklenti-{t.public_name}").start()
        try:
            ok, value = await asyncio.wait_for(asyncio.wrap_future(cf), t.zaman_asimi)
        except TimeoutError:
            return {"ok": False, "error": f"Eklenti {int(t.zaman_asimi)} saniyede bitmedi."}
        if not ok:
            return {"ok": False, "error": str(value)}
        return _to_result(value)

    def status(self) -> dict[str, Any]:
        return {
            "folder": str(self.folder) if self.folder else "",
            "folder_exists": bool(self.folder and self.folder.is_dir()),
            "active_tools": len(self._tools),
            "max_tools": MAX_TOOLS,
            "notice": self.notice,
            "plugins": [
                {
                    "name": st.name,
                    "status": st.status,
                    "error": st.error,
                    "tools": [
                        {
                            "name": t.name,
                            "public_name": t.public_name,
                            "onay": t.onay,
                            "salt_okuma": t.salt_okuma,
                            "active": bool(t.public_name),
                            "description": t.description[:160],
                        }
                        for t in st.tools
                    ],
                }
                for st in self._plugins.values()
            ],
        }


yonetici = EklentiYoneticisi()
