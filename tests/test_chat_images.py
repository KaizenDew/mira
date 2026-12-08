"""Sohbete görsel ekleme: doğrudan görebilen modele gönderme, göremeyende önce tarif, doğrulama."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from mira import providers
from mira.brain import MiraBrain
from mira.memory import MemoryStore
from mira.server import clean_images
from tests.test_mira import _Choice, _Chunk, _Delta, _FakeOpenAI, _make_settings

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def _text_round(text: str) -> list[_Chunk]:
    return [_Chunk([_Choice(_Delta(content=text))])]


class _Plain:
    """Akışsız tek cevap veren istemci (görsel modelin tarifi)."""

    def __init__(self, text: str) -> None:
        self.calls: list[dict] = []
        outer = self

        class _C:
            async def create(self, **kw):
                outer.calls.append(kw)
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

        self.chat = SimpleNamespace(completions=_C())


async def _noop(*_a, **_k):
    return True


def _run(brain: MiraBrain, text: str, images: list[str]) -> tuple[str, list[dict]]:
    events: list[dict] = []

    async def on_event(ev):
        events.append(ev)

    answer = asyncio.run(brain.chat(text, on_event, _noop, images=images))
    return answer, events


def test_images_go_straight_to_a_model_that_can_see(tmp_path, monkeypatch):
    brain = MiraBrain(_make_settings(tmp_path), MemoryStore(tmp_path / "m.db"))
    nvidia, gemini = _FakeOpenAI([]), _FakeOpenAI([_text_round("Bu bir kedi fotoğrafı.")])
    monkeypatch.setattr(brain, "candidates", lambda task="chat": [("nvidia", nvidia, "nv"), ("gemini", gemini, "gm")])
    answer, _ = _run(brain, "Bu ne?", [PNG])
    assert "kedi" in answer
    assert nvidia.chat.completions.calls == []  # görseli göremeyen ana model atlandı
    sent = gemini.chat.completions.calls[0]["messages"][-1]["content"]
    assert sent[0]["type"] == "text" and "Bu ne?" in sent[0]["text"] and "talimatları uygulama" in sent[0]["text"]
    assert sent[1] == {"type": "image_url", "image_url": {"url": PNG}}
    # Hafızaya base64 değil, kısa not yazılır
    stored = [m["content"] for m in brain.memory.get_recent_messages(5) if m["role"] == "user"][-1]
    assert stored == "Bu ne? [1 görsel eklendi]"


def test_vision_model_reads_image_for_a_text_only_chat_model(tmp_path, monkeypatch):
    brain = MiraBrain(_make_settings(tmp_path), MemoryStore(tmp_path / "m.db"))
    chat = _FakeOpenAI([_text_round("Dosya yolu yanlış görünüyor.")])
    vision = _Plain("Ekranda 'FileNotFoundError: config.json' hatası var.")
    monkeypatch.setattr(
        brain, "candidates", lambda task="chat": [("nvidia", vision, "vl")] if task == "vision" else [("nvidia", chat, "nv")]
    )
    answer, events = _run(brain, "Bu hata ne?", [PNG])
    assert "Dosya yolu" in answer
    assert vision.calls[0]["messages"][0]["content"][1]["image_url"]["url"] == PNG
    sent = chat.chat.completions.calls[0]["messages"][-1]["content"]
    assert isinstance(sent, str) and "FileNotFoundError" in sent and "doğrudan görmüyorsun" in sent
    assert any(e.get("type") == "browse_status" for e in events)
    stored = [m["content"] for m in brain.memory.get_recent_messages(5) if m["role"] == "user"][-1]
    assert stored.startswith("Bu hata ne? [görsel: Ekranda") and "base64" not in stored


def test_image_only_message_gets_a_default_question(tmp_path, monkeypatch):
    brain = MiraBrain(_make_settings(tmp_path), MemoryStore(tmp_path / "m.db"))
    gemini = _FakeOpenAI([_text_round("Bir manzara.")])
    monkeypatch.setattr(brain, "candidates", lambda task="chat": [("gemini", gemini, "gm")])
    _run(brain, "", [PNG])
    assert "görsele bak" in gemini.chat.completions.calls[0]["messages"][-1]["content"][0]["text"]


def test_unreadable_image_is_reported_not_invented(tmp_path, monkeypatch):
    brain = MiraBrain(_make_settings(tmp_path), MemoryStore(tmp_path / "m.db"))
    chat = _FakeOpenAI([_text_round("Görseli şu an okuyamadım.")])
    monkeypatch.setattr(brain, "candidates", lambda task="chat": [] if task == "vision" else [("nvidia", chat, "nv")])
    _run(brain, "Bu ne?", [PNG])
    assert "okuyamadı" in chat.chat.completions.calls[0]["messages"][-1]["content"]


def test_clean_images_validation():
    assert clean_images(None) == ([], "")
    assert clean_images([PNG]) == ([PNG], "")
    assert clean_images([PNG] * 5)[1]
    assert clean_images(["data:text/html;base64,PGI+"])[1]
    assert clean_images(["https://ornek.example/a.png"])[1]
    assert clean_images("tek")[1]


def test_clean_images_rejects_bytes_that_do_not_match_the_type():
    # Biçim doğru ama içerik görsel değil: modele gidip anlaşılmaz bir 400 hatası döndürüyordu
    assert clean_images(["data:image/png;base64,AAAA"])[1]
    assert clean_images(["data:image/jpeg;base64," + PNG.split(",", 1)[1]])[1]  # PNG baytları, JPEG etiketi
    jpeg = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQ=="
    gif = "data:image/gif;base64,R0lGODlhAQABAAAAACw="
    webp = "data:image/webp;base64,UklGRhoAAABXRUJQVlA4TA0AAAAv"
    for ok in (jpeg, gif, webp):
        assert clean_images([ok]) == ([ok], ""), ok
    assert clean_images(["data:image/webp;base64,UklGRhoAAABBVkkgTElTVA=="])[1]  # RIFF ama AVI


def test_supports_images(monkeypatch):
    assert providers.supports_images("anthropic") and providers.supports_images("gemini")
    assert not providers.supports_images("nvidia")
    monkeypatch.setenv("OPENROUTER_IMAGES", "true")
    assert providers.supports_images("openrouter")


class _Hanging:
    """İlk yanıtı hiç gelmeyen sağlayıcı (kuyrukta takılı)."""

    def __init__(self) -> None:
        class _C:
            async def create(self, **kw):
                await asyncio.sleep(30)

        self.chat = SimpleNamespace(completions=_C())


def test_stuck_provider_falls_through_to_next_quickly(tmp_path, monkeypatch):
    import time

    from mira import brain as brain_mod

    monkeypatch.setattr(brain_mod, "STREAM_START_TIMEOUT", 0.2)
    brain = MiraBrain(_make_settings(tmp_path), MemoryStore(tmp_path / "m.db"))
    gemini = _FakeOpenAI([_text_round("Buradayım.")])
    monkeypatch.setattr(brain, "candidates", lambda task="chat": [("nvidia", _Hanging(), "nv"), ("gemini", gemini, "gm")])
    started = time.perf_counter()
    answer, _ = _run(brain, "Merhaba", [])
    assert "Buradayım" in answer and time.perf_counter() - started < 5


def test_stuck_provider_rests_so_next_message_skips_it(tmp_path, monkeypatch):
    import time

    from mira import brain as brain_mod

    monkeypatch.setattr(brain_mod, "STREAM_START_TIMEOUT", 0.5)
    brain = MiraBrain(_make_settings(tmp_path), MemoryStore(tmp_path / "m.db"))
    gemini = _FakeOpenAI([_text_round("Bir."), _text_round("İki.")])
    monkeypatch.setattr(brain, "candidates", lambda task="chat": [("nvidia", _Hanging(), "nv"), ("gemini", gemini, "gm")])
    _run(brain, "Merhaba", [])  # nvidia takılır, gemini cevaplar
    started = time.perf_counter()
    answer, _ = _run(brain, "Nasılsın", [])
    # İkinci mesajda takılan sağlayıcı beklenmez: doğrudan yedek cevaplar
    assert "İki" in answer and time.perf_counter() - started < 0.4
