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


async def analyze_screen(question: str, settings: Settings) -> dict[str, Any]:
    if not settings.has_api_key:
        return {"ok": False, "error": "NVIDIA_API_KEY tanımlı değil."}

    try:
        b64_img = await asyncio.to_thread(_capture_screen_jpeg_b64)
    except Exception as exc:
        return {"ok": False, "error": f"Ekran görüntüsü alınamadı: {exc}"}

    client = AsyncOpenAI(base_url=settings.nvidia_base_url, api_key=settings.nvidia_api_key)
    prompt = question.strip() or "Ekranda ne görüyorsun? Önemli noktaları Türkçe ve kısa özetle."

    try:
        resp = await client.chat.completions.create(
            model=settings.nvidia_vision_model,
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
        return {"ok": True, "vision_model": settings.nvidia_vision_model, "analysis": answer}
    except Exception as exc:
        return {"ok": False, "error": f"Görsel model hatası ({settings.nvidia_vision_model}): {exc}"}
