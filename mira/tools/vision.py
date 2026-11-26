from __future__ import annotations

import asyncio
import base64
import io
from typing import Any

import httpx
from openai import AsyncOpenAI

from mira import model_health
from mira.config import Settings


def _capture_screen_jpeg_b64(max_width: int = 1280) -> str:
    import mss
    from PIL import Image

    with mss.mss() as sct:
        monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.rgb)

    if img.width > max_width:
        ratio = max_width / img.width
        img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode("ascii")


# Gemini görsel modelleri, 2026-11-26 ölçümüne göre (3.5-flash ~7 sn, lite modeller ~3 sn; 3.8-flash 503, flash-latest zaman aşımı).
GEMINI_VISION_MODELS = ("gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-flash-lite-latest", "gemini-3.8-flash")
# NVIDIA NIM yedekleri. nemotron-3.5-super-vl önce uzun bir düşünme bölümü yazar; token sınırı geniş tutulur.
FALLBACK_VISION_MODELS = (
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "meta/llama-4-maverick-17b-128e-instruct",
    "nvidia/nemotron-nano-12b-v2-vl",
)


def vision_candidates(settings: Settings) -> list[str]:
    """Son çalışan model > .env'deki model > yedekler; kaldırılmış veya dinlenen modeller atlanır."""
    return model_health.candidates("nim_vision", [settings.nvidia_vision_model, *FALLBACK_VISION_MODELS])


async def _ask_gemini(model: str, api_key: str, prompt: str, b64_img: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": f"Türkçe ve kısa yanıt ver. Kullanıcının sorusu: {prompt}"},
                    {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                ]
            }
        ]
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, json=payload, headers={"x-goog-api-key": api_key})
        resp.raise_for_status()
        parts = resp.json()["candidates"][0]["content"]["parts"]
        return " ".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


async def analyze_screen(question: str, settings: Settings) -> dict[str, Any]:
    if not settings.has_api_key and not settings.gemini_api_key:
        return {"ok": False, "error": "NVIDIA_API_KEY veya GEMINI_API_KEY tanımlı değil."}

    try:
        b64_img = await asyncio.to_thread(_capture_screen_jpeg_b64)
    except Exception as exc:
        return {"ok": False, "error": f"Ekran görüntüsü alınamadı: {exc}"}

    prompt = question.strip() or "Ekranda ne görüyorsun? Önemli noktaları Türkçe ve kısa özetle."
    errors: list[str] = []

    # 1. Gemini (anahtar varsa). Modeller dalgalı (503/zaman aşımı) olduğundan ilk üçü aynı anda
    #    sorulur ve ilk gelen dolu cevap alınır; sırayla beklemek 30 sn'yi bulabiliyordu.
    if settings.gemini_api_key:
        racers = model_health.candidates("gemini_vision", GEMINI_VISION_MODELS)[:3]

        async def ask(model: str) -> tuple[str, str]:
            return model, await _ask_gemini(model, settings.gemini_api_key, prompt, b64_img)

        tasks = {asyncio.create_task(ask(m)): m for m in racers}
        try:
            for fut in asyncio.as_completed(list(tasks)):
                try:
                    model, answer = await fut
                except Exception as exc:
                    # Hangi modelin düştüğünü bulmak için biten görevleri tara
                    for t, m in tasks.items():
                        if t.done() and not t.cancelled() and t.exception() is exc:
                            model_health.mark_failed(m, model_health.status_of(exc))
                            errors.append(f"{m}: {model_health.status_of(exc) or type(exc).__name__}")
                    continue
                if answer:
                    model_health.mark_ok("gemini_vision", model)
                    return {"ok": True, "vision_model": model, "analysis": answer}
                errors.append(f"{model}: boş cevap")
        finally:
            for t in tasks:
                t.cancel()

    # 2. NVIDIA NIM görsel modelleri
    if settings.has_api_key:
        client = AsyncOpenAI(base_url=settings.nvidia_base_url, api_key=settings.nvidia_api_key)
        for model in vision_candidates(settings):
            try:
                resp = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": f"Türkçe yanıt ver. Kullanıcının sorusu: {prompt}"},
                                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}},
                            ],
                        }
                    ],
                    max_tokens=2048,
                    temperature=0.3,
                    timeout=60,
                )
                answer = (resp.choices[0].message.content or "").strip()
                if not answer:
                    # Düşünen modeller sınırı düşünmeye harcarsa içerik boş gelir: başarısız say
                    errors.append(f"{model}: boş cevap")
                    continue
                model_health.mark_ok("nim_vision", model)
                return {"ok": True, "vision_model": model, "analysis": answer}
            except Exception as exc:
                model_health.mark_failed(model, model_health.status_of(exc))
                errors.append(f"{model}: {model_health.status_of(exc) or type(exc).__name__}")

    return {"ok": False, "error": "Görsel model hatası: " + ("; ".join(errors[-4:]) or "kullanılabilir model yok")}
