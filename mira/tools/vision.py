from __future__ import annotations

import asyncio
import base64
import io
from typing import Any

from openai import AsyncOpenAI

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


FALLBACK_VISION_MODELS = (
    "meta/llama-4-maverick-17b-128e-instruct",
    "nvidia/nemotron-nano-12b-v2-vl",
    "qwen/qwen2.5-vl-72b-instruct",
)
_dead_models: set[str] = set()
_working_model: dict[str, str] = {}


def vision_candidates(settings: Settings) -> list[str]:
    """Son çalışan model > .env'deki model > yedekler; kaldırılmış (404/410) modeller atlanır."""
    order = [_working_model.get("name", ""), settings.nvidia_vision_model, *FALLBACK_VISION_MODELS]
    out: list[str] = []
    for m in order:
        if m and m not in out and m not in _dead_models:
            out.append(m)
    return out


async def analyze_screen(question: str, settings: Settings) -> dict[str, Any]:
    if not settings.has_api_key:
        return {"ok": False, "error": "NVIDIA_API_KEY tanımlı değil."}

    try:
        b64_img = await asyncio.to_thread(_capture_screen_jpeg_b64)
    except Exception as exc:
        return {"ok": False, "error": f"Ekran görüntüsü alınamadı: {exc}"}

    client = AsyncOpenAI(base_url=settings.nvidia_base_url, api_key=settings.nvidia_api_key)
    prompt = question.strip() or "Ekranda ne görüyorsun? Önemli noktaları Türkçe ve kısa özetle."

    # 1. Gemini API anahtarı varsa hızlı ve yüksek kaliteli Gemini 2.5 Flash görsel analizini dene
    if settings.gemini_api_key:
        try:
            import httpx

            g_url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
            g_payload = {
                "contents": [
                    {
                        "parts": [
                            {"text": f"Türkçe ve kısa yanıt ver. Kullanıcının sorusu: {prompt}"},
                            {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                        ]
                    }
                ]
            }
            async with httpx.AsyncClient(timeout=20.0) as hclient:
                gresp = await hclient.post(g_url, json=g_payload, headers={"x-goog-api-key": settings.gemini_api_key})
                if gresp.status_code == 200:
                    gdata = gresp.json()
                    answer = (gdata["candidates"][0]["content"]["parts"][0].get("text") or "").strip()
                    if answer:
                        return {"ok": True, "vision_model": "gemini-2.5-flash", "analysis": answer}
        except Exception:
            pass

    # 2. NVIDIA NIM görsel modelleri: önce .env'deki model, sonra yedekler.
    #    404/410 veren (kaldırılmış) modeller bu oturumda bir daha denenmez.
    last_err = ""
    for model_name in vision_candidates(settings):
        try:
            resp = await client.chat.completions.create(
                model=model_name,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": f"Türkçe yanıt ver. Kullanıcının sorusu: {prompt}"},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}},
                        ],
                    }
                ],
                max_tokens=700,
                temperature=0.3,
            )
            answer = (resp.choices[0].message.content or "").strip()
            _working_model["name"] = model_name
            return {"ok": True, "vision_model": model_name, "analysis": answer}
        except Exception as exc:
            if getattr(exc, "status_code", None) in {404, 410}:
                _dead_models.add(model_name)
            last_err = f"{model_name}: {exc}"
            continue

    return {"ok": False, "error": f"Görsel model hatası: {last_err or 'kullanılabilir model yok'}"}
