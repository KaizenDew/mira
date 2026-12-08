"""Yapay zekâ sağlayıcıları: Mira tek bir firmaya bağlı kalmaz.

Hepsi OpenAI uyumlu sohbet uç noktası sunar (Anthropic ve Gemini de dahil), bu yüzden aynı araç
çağırma döngüsü hepsinde çalışır. Kullanıcı birini ana sağlayıcı seçer, isterse yedek sırası verir:
ana sağlayıcı hata verirse (kota, kesinti, yanlış anahtar) Mira sıradakiyle devam eder.

İş türüne göre ayrı sağlayıcı da seçilebilir:
- chat:   günlük sohbet ve araç kullanımı (AI_PROVIDER)
- code:   kod yazma / açıklama istekleri (AI_CODE_PROVIDER, ör. Claude)
- vision: ekranı görme ve ekran izleme (AI_VISION_PROVIDER)
- summary: arka plandaki özet ve hafıza çıkarma (AI_SUMMARY_PROVIDER; boşsa chat sağlayıcısı)

Ayarlar `.env` içinde tutulur ve çalışma sırasında web arayüzünden değiştirilebilir:
  <SAĞLAYICI>_API_KEY, <SAĞLAYICI>_MODEL, <SAĞLAYICI>_VISION_MODEL
Anahtarlar hiçbir yere yazdırılmaz; arayüze yalnızca son dört karakteri gider.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

import httpx
from openai import AsyncOpenAI

from mira import model_health

TIMEOUT = httpx.Timeout(120.0, connect=10.0)
TASKS = ("chat", "code", "vision", "summary")


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    base_url: str
    model: str
    vision_model: str = ""
    key_url: str = ""
    needs_key: bool = True
    # Model ailesine özel istek biçimi
    style: str = "openai"  # nvidia | openai | anthropic | plain
    # Ayarlardaki model kutusunda öneri olarak gösterilir (elle başka model de yazılabilir)
    suggested_models: tuple[str, ...] = ()

    @property
    def env_prefix(self) -> str:
        return self.id.upper()


# Sıra arayüzdeki ve yedek denemedeki sıradır: önce önerilenler (Gemini, bu bilgisayarda Ollama)
PROVIDERS: dict[str, Provider] = {
    p.id: p
    for p in (
        Provider(
            "gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/",
            "gemini-3.5-flash", "gemini-3.5-flash", "https://aistudio.google.com/apikey", style="plain",
        ),
        Provider(
            "ollama", "Ollama (bu bilgisayarda, internetsiz)", "http://127.0.0.1:11434/v1",
            "qwen3:8b", "qwen2.5vl:7b", "https://ollama.com/download", needs_key=False, style="plain",
        ),
        Provider(
            "anthropic", "Anthropic Claude", "https://api.anthropic.com/v1/",
            "claude-sonnet-5-5", "claude-sonnet-5-5", "https://console.anthropic.com/settings/keys", style="anthropic",
        ),
        Provider(
            "openai", "OpenAI (ChatGPT)", "https://api.openai.com/v1",
            "gpt-5-mini", "gpt-5-mini", "https://platform.openai.com/api-keys", style="openai",
        ),
        Provider(
            "groq", "Groq (çok hızlı)", "https://api.groq.com/openai/v1",
            "llama-3.3-70b-versatile", "meta-llama/llama-4-scout-17b-16e-instruct", "https://console.groq.com/keys", style="plain",
        ),
        Provider(
            "openrouter", "OpenRouter (yüzlerce model)", "https://openrouter.ai/api/v1",
            "openrouter/auto", "openrouter/auto", "https://openrouter.ai/keys", style="plain",
        ),
        Provider(
            "deepseek", "DeepSeek", "https://api.deepseek.com/v1",
            "deepseek-chat", "", "https://platform.deepseek.com/api_keys", style="plain",
        ),
        Provider(
            "mistral", "Mistral AI", "https://api.mistral.ai/v1",
            "mistral-large-latest", "pixtral-large-latest", "https://console.mistral.ai/api-keys", style="plain",
        ),
        Provider(
            "xai", "xAI Grok", "https://api.x.ai/v1",
            "grok-4", "grok-4", "https://console.x.ai", style="plain",
        ),
        Provider(
            "nvidia", "NVIDIA NIM", "https://integrate.api.nvidia.com/v1",
            "nvidia/nemotron-3-ultra-550b-a55b", "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "https://build.nvidia.com", style="nvidia",
            # Kimi K3.1 Pro: Türkçe ve araç çağırma çalışıyor; düşünme Mira'nın gönderdiği
            # chat_template_kwargs.enable_thinking ile kapanıyor (açıkken cevap çok gecikiyor)
            suggested_models=("nvidia/nemotron-3-ultra-550b-a55b", "moonshotai/kimi-k3.1-pro"),
        ),
        Provider(
            "custom", "Özel (OpenAI uyumlu adres)", "", "", "", needs_key=False, style="plain",
        ),
    )
}

# Gemini anahtarı ses için zaten GEMINI_API_KEY adıyla tutuluyordu: aynı anahtar sohbet için de geçer
_PLACEHOLDER = re.compile(r"BURAYA|YOUR_|xxxx", re.IGNORECASE)


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def api_key(pid: str) -> str:
    p = PROVIDERS.get(pid)
    if p is None:
        return ""
    key = _env(f"{p.env_prefix}_API_KEY")
    if pid == "custom":
        key = key or "yok"
    if not key and not p.needs_key:
        return "ollama"
    return "" if _PLACEHOLDER.search(key) else key


def base_url(pid: str) -> str:
    p = PROVIDERS[pid]
    return (_env(f"{p.env_prefix}_BASE_URL") or p.base_url).rstrip("/") + ("/" if p.style == "anthropic" else "")


def model(pid: str, task: str = "chat") -> str:
    p = PROVIDERS[pid]
    if task == "vision":
        return _env(f"{p.env_prefix}_VISION_MODEL") or p.vision_model
    if task == "code":
        return _env(f"{p.env_prefix}_CODE_MODEL") or _env(f"{p.env_prefix}_MODEL") or p.model
    return _env(f"{p.env_prefix}_MODEL") or p.model


# Sohbet modeli görseli doğrudan görebilen sağlayıcılar (araç çağırmayla birlikte).
# Diğerlerinde (NVIDIA, Groq, DeepSeek, Ollama...) görseli önce görsel model okur, sohbet modeline tarifi gider.
# <AD>_IMAGES=true/false ile değiştirilebilir (ör. OpenRouter'da görsel destekli model seçildiyse).
IMAGE_CHAT = {"anthropic", "openai", "gemini", "xai"}


def supports_images(pid: str) -> bool:
    p = PROVIDERS.get(pid)
    if p is None:
        return False
    flag = _env(f"{p.env_prefix}_IMAGES").lower()
    if flag:
        return flag in {"1", "true", "evet", "on"}
    return pid in IMAGE_CHAT


def is_configured(pid: str) -> bool:
    p = PROVIDERS.get(pid)
    if p is None:
        return False
    if pid == "custom":
        return bool(_env("CUSTOM_BASE_URL") and _env("CUSTOM_MODEL"))
    if pid == "ollama":
        # Ollama anahtarsızdır; kullanıcı açıkça seçmedikçe "kurulu" sayılmaz (yoksa her istek önce ona gider)
        return _env("OLLAMA_ENABLED").lower() in {"1", "true", "evet", "on"} or primary() == "ollama"
    return bool(api_key(pid))


def primary() -> str:
    pid = _env("AI_PROVIDER").lower()
    return pid if pid in PROVIDERS else "gemini"


def fallbacks() -> list[str]:
    raw = _env("AI_FALLBACKS")
    if raw:
        return [p.strip().lower() for p in raw.split(",") if p.strip().lower() in PROVIDERS]
    # Sıra verilmediyse: anahtarı girilmiş diğer sağlayıcılar, tanımlandıkları sırayla
    return [pid for pid in PROVIDERS if pid != "custom"]


def task_provider(task: str) -> str:
    if task != "chat":
        pid = _env(f"AI_{task.upper()}_PROVIDER").lower()
        if pid in PROVIDERS and is_configured(pid):
            return pid
    return primary()


def chain(task: str = "chat") -> list[str]:
    """Bu iş için denenecek sağlayıcılar: seçilen önce, sonra yedekler; anahtarı olmayanlar hariç."""
    out: list[str] = []
    for pid in [task_provider(task), primary(), *fallbacks()]:
        if pid in out or not is_configured(pid):
            continue
        if task == "vision" and not model(pid, "vision"):
            continue
        out.append(pid)
    return out


def any_configured() -> bool:
    return bool(chain("chat"))


_CLIENTS: dict[tuple[str, str, str], AsyncOpenAI] = {}


def client(pid: str) -> AsyncOpenAI:
    """Sağlayıcı başına tek istemci (bağlantı havuzu yeniden kullanılır); anahtar değişince yenisi kurulur."""
    key = (pid, base_url(pid), api_key(pid))
    c = _CLIENTS.get(key)
    if c is None:
        headers = {"HTTP-Referer": "https://github.com/KaizenDew/mira", "X-Title": "Mira"} if pid == "openrouter" else None
        c = AsyncOpenAI(base_url=key[1], api_key=key[2], timeout=TIMEOUT, max_retries=1, default_headers=headers)
        _CLIENTS[key] = c
    return c


def leading_system_only(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sistem mesajı yalnız en başta kalır; aradakiler yerinde birer kullanıcı notuna döner.

    Qwen gibi modellerin llama.cpp / Ollama şablonu ortadaki sistem mesajında
    "System message must be at the beginning" diye 500 verir; Mira ise geçmişten sonra not ekler.
    """
    out: list[dict[str, Any]] = []
    for i, msg in enumerate(messages):
        if msg.get("role") != "system":
            out.append(msg)
        elif all(m.get("role") == "system" for m in messages[:i]):
            if out and isinstance(out[-1].get("content"), str) and isinstance(msg.get("content"), str):
                out[-1] = {**out[-1], "content": out[-1]["content"] + "\n\n" + msg["content"]}
            else:
                out.append(msg)
        else:
            content = msg.get("content")
            text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
            out.append({"role": "user", "content": f"[Sistem notu, kullanıcı yazmadı]\n{text}"})
    return out


def adapt(pid: str, kwargs: dict[str, Any], thinking: bool = False) -> dict[str, Any]:
    """Ortak istek parametrelerini sağlayıcının kabul ettiği biçime çevirir.

    - NVIDIA: düşünme anahtarı chat_template_kwargs ile gider.
    - OpenAI gpt-5/o-serisi: temperature/top_p kabul etmez, max_tokens yerine max_completion_tokens.
    - Anthropic: temperature ile top_p birlikte gönderilemez.
    """
    style = PROVIDERS[pid].style
    out = dict(kwargs)
    if style == "nvidia":
        out["extra_body"] = {"chat_template_kwargs": {"enable_thinking": thinking}}
        return out
    out.pop("extra_body", None)
    if pid in {"custom", "ollama"} and isinstance(out.get("messages"), list):
        out["messages"] = leading_system_only(out["messages"])
    if pid == "custom":
        # llama.cpp / vLLM gibi sunucularda Qwen vb. düşünme şablonu varsayılan açıktır; kapatmazsak her cevap yavaşlar.
        out["extra_body"] = {"chat_template_kwargs": {"enable_thinking": thinking}}
    out.pop("top_p", None)
    if style == "openai" and re.match(r"(gpt-5|o\d)", str(out.get("model", ""))):
        out.pop("temperature", None)
        if "max_tokens" in out:
            out["max_completion_tokens"] = out.pop("max_tokens")
    if not out.get("tools"):
        out.pop("tool_choice", None)
    return out


def mask(key: str) -> str:
    return f"…{key[-4:]}" if len(key) >= 8 else ("girildi" if key else "")


def describe() -> dict[str, Any]:
    """Arayüz için sağlayıcı listesi (anahtarın yalnızca son dört karakteri)."""
    items = []
    for pid, p in PROVIDERS.items():
        key = _env(f"{p.env_prefix}_API_KEY")
        items.append(
            {
                "id": pid,
                "label": p.label,
                "configured": is_configured(pid),
                "needs_key": p.needs_key,
                "key_hint": mask(key) if not _PLACEHOLDER.search(key) else "",
                "model": model(pid),
                "vision_model": model(pid, "vision"),
                "default_model": p.model,
                "suggested_models": list(p.suggested_models),
                "key_url": p.key_url,
                "base_url": base_url(pid) if pid in {"custom", "ollama"} else "",
            }
        )
    return {
        "primary": primary(),
        "fallbacks": _env("AI_FALLBACKS"),
        "tasks": {t: task_provider(t) for t in TASKS},
        "chains": {t: chain(t) for t in TASKS},
        "providers": items,
    }


def env_updates(data: dict[str, Any]) -> dict[str, str]:
    """Arayüzden gelen ayarı .env satırlarına çevirir (doğrulanmış, yalnızca bilinen alanlar)."""
    updates: dict[str, str] = {}
    pid = str(data.get("provider") or "").lower()
    if pid:
        if pid not in PROVIDERS:
            raise ValueError("Bilinmeyen sağlayıcı")
        prefix = PROVIDERS[pid].env_prefix
        for field, suffix in (("api_key", "API_KEY"), ("model", "MODEL"), ("vision_model", "VISION_MODEL"), ("base_url", "BASE_URL")):
            if data.get(field) is not None:
                value = str(data[field]).strip()
                if field == "base_url" and value and not value.startswith(("http://", "https://")):
                    raise ValueError("Adres http:// ya da https:// ile başlamalı")
                updates[f"{prefix}_{suffix}"] = value
    if data.get("primary"):
        p = str(data["primary"]).lower()
        if p not in PROVIDERS:
            raise ValueError("Bilinmeyen ana sağlayıcı")
        updates["AI_PROVIDER"] = p
    if data.get("fallbacks") is not None:
        parts = [x.strip().lower() for x in str(data["fallbacks"]).split(",") if x.strip()]
        if any(x not in PROVIDERS for x in parts):
            raise ValueError("Yedek listesinde bilinmeyen sağlayıcı var")
        updates["AI_FALLBACKS"] = ",".join(parts)
    for task in ("code", "vision", "summary"):
        if data.get(f"{task}_provider") is not None:
            p = str(data[f"{task}_provider"]).lower()
            if p and p not in PROVIDERS:
                raise ValueError(f"Bilinmeyen {task} sağlayıcısı")
            updates[f"AI_{task.upper()}_PROVIDER"] = p
    for k, v in updates.items():
        if any(ch in v for ch in "\r\n\x00"):
            raise ValueError(f"{k} satır sonu içeremez")
    return updates


def explain_error(pid: str, status: int | None, error: str) -> str:
    """Deneme hatasını kullanıcının anlayacağı tek cümleye çevirir (teknik ayrıntı 'error'da kalır)."""
    label = PROVIDERS[pid].label if pid in PROVIDERS else pid
    low = error.lower()
    if status in (401, 403) or "invalid api key" in low or "unauthorized" in low or "api key not valid" in low:
        return "Anahtar kabul edilmedi. Eksiksiz kopyaladığından ve doğru sağlayıcıyı seçtiğinden emin ol."
    if status == 402 or "insufficient" in low or "billing" in low or "credit" in low:
        return f"{label} hesabında bakiye ya da ödeme yöntemi yok."
    if status == 429 or "rate limit" in low or "quota" in low:
        return f"{label} kotası dolmuş ya da çok sık istek gitti. Biraz sonra yeniden dene."
    if status == 404 or "model_not_found" in low or "does not exist" in low:
        return f"Model bulunamadı ({model(pid) if pid in PROVIDERS else '?'}). Model adını kontrol et."
    if status is None and ("connect" in low or "timeout" in low or "timed out" in low):
        if pid == "ollama":
            return "Ollama'ya ulaşılamadı. Ollama kurulu ve açık mı? (ollama.com/download, sonra: ollama pull " + model(pid) + ")"
        return f"{label} adresine ulaşılamadı. İnternet bağlantını kontrol et."
    if status is not None and status >= 500:
        return f"{label} şu an hata veriyor (sunucu tarafı). Biraz sonra yeniden dene."
    return f"{label} denenemedi."


async def test(pid: str) -> dict[str, Any]:
    """Anahtarı denemek için tek kelimelik kısa bir istek."""
    if pid not in PROVIDERS:
        return {"ok": False, "error": "Bilinmeyen sağlayıcı"}
    if not api_key(pid) and PROVIDERS[pid].needs_key:
        return {"ok": False, "error": "Anahtar girilmemiş"}
    m = model(pid)
    try:
        resp = await client(pid).chat.completions.create(
            **adapt(pid, {"model": m, "messages": [{"role": "user", "content": "Sadece 'tamam' yaz."}], "max_tokens": 200, "temperature": 0})
        )
        text = (resp.choices[0].message.content or "").strip()
        model_health.mark_ok(f"provider:{pid}", m)
        return {"ok": True, "model": m, "reply": text[:60]}
    except Exception as exc:
        status = model_health.status_of(exc)
        error = f"{type(exc).__name__}: {str(exc)[:200]}"
        return {"ok": False, "model": m, "status": status, "error": error, "message": explain_error(pid, status, error)}


# Kod isteği: kullanıcı kod yazdırmak/açıklatmak istiyor (kod sağlayıcısı ayrıca seçildiyse ona gider)
_CODE_RE = re.compile(
    r"(?<!\w)(?:kod\w*|python|javascript|typescript|java|c\+\+|c#|rust|golang|sql|regex|fonksiyon\w*|script\w*|betik\w*|"
    r"algoritma\w*|hata ayıkla\w*|debug\w*|derle\w*|class|api|react|html|css)(?!\w)",
    re.IGNORECASE,
)


def is_code_request(text: str) -> bool:
    return bool(_CODE_RE.search(text or ""))


def retryable(exc: BaseException) -> bool:
    """Bir sonraki sağlayıcıya geçilmeli mi: bağlantı, kota, sunucu ve yetki hataları evet."""
    status = model_health.status_of(exc)
    return status is None or status in {401, 402, 403, 404, 408, 409, 429} or status >= 500
