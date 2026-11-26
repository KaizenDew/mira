from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Awaitable, Callable

from openai import AsyncOpenAI

from mira.config import Settings
from mira.memory import MemoryStore
from mira.tools import TOOL_SCHEMAS, execute_tool, needs_confirmation

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]
ConfirmCallback = Callable[[str, str, str], Awaitable[bool]]


class _ThinkSplitter:
    """Bazı modeller <think>...</think> etiketini content içinde yollar; canlı ayırır."""

    def __init__(self) -> None:
        self.in_think = False
        self.buf = ""

    def push(self, chunk: str) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        self.buf += chunk
        while self.buf:
            tag = "</think>" if self.in_think else "<think>"
            idx = self.buf.find(tag)
            if idx >= 0:
                piece = self.buf[:idx]
                if piece:
                    out.append(("thinking" if self.in_think else "token", piece))
                self.buf = self.buf[idx + len(tag) :]
                self.in_think = not self.in_think
                continue
            keep = 0
            for k in range(min(len(tag) - 1, len(self.buf)), 0, -1):
                if tag.startswith(self.buf[-k:]):
                    keep = k
                    break
            emit = self.buf[: len(self.buf) - keep]
            if emit:
                out.append(("thinking" if self.in_think else "token", emit))
            self.buf = self.buf[len(self.buf) - keep :]
            break
        return out

    def flush(self) -> list[tuple[str, str]]:
        if not self.buf:
            return []
        res = [("thinking" if self.in_think else "token", self.buf)]
        self.buf = ""
        return res


# Eylem isteği / sahte "yaptım" iddiası ipuçları. Türkçe ekleri yakalamak için kelime BAŞINDAN
# eşleşir: "ses" -> "sesi", "sesini" eşleşir ama "kesin" gibi kelimelerin ortası eşleşmez.
_ACTION_HINTS = (
    "aç", "oynat", "çal", "başlat", "arat", "google", "chrome", "spotify", "youtube",
    "yan yana", "böl", "küçült", "kapat", "temizle", "yedekle", "hatırlat", "ses", "parlaklık",
    # Anlık veri istekleri: cevap mutlaka araçtan gelmeli, geçmiş mesajdan kopyalanmamalı
    "durum", "tara", "cpu", "ram", "bellek", "pil", "disk", "ağ bağlantı", "ağ bilgi", "internet", "wifi", "ne çalıyor", "ekranım",
)
_CLAIM_HINTS = (
    "açıldı", "açtım", "oynatılıyor", "başlatıldı", "yapıldı", "yerleştirildi",
    "ekranda", "temizlendi", "kuruldu", "kaydedildi", "ayarlandı", "tamamlandı",
)
# Araç çağırmadan sistem SAYISI söylemek = uydurma ("CPU %11", "RAM kullanımı yüzde 40", "pil: 80").
# Yalnızca kelimenin geçmesi ("CPU nedir?") uydurma sayılmaz.
_METRIC_CLAIM_RE = re.compile(
    r"(?<!\w)(?:cpu|işlemci|ram|bellek|pil|batarya|disk)\w*"  # ölçüm adı (+ Türkçe ek)
    r"(?:\s+\w+)?"  # isteğe bağlı tek kelime: "kullanımı", "seviyesi"
    r"\s*[:=]?\s*(?:%|yüzde)?\s*\d"
)
# "aç"/"çal" ön ekleri bilgi isteklerini ("açıkla", "çalışıyor mu") yakalamasın
_ACTION_EXCLUDE = ("açıkla", "açıklama", "çalış")


def _prefix_pattern(words: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in words) + ")")


_ACTION_RE = _prefix_pattern(_ACTION_HINTS)
_CLAIM_RE = _prefix_pattern(_CLAIM_HINTS)
_EXCLUDE_RE = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in _ACTION_EXCLUDE) + r")\w*")


def _turkish_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def expects_action(user_text: str) -> bool:
    low = _EXCLUDE_RE.sub(" ", _turkish_lower(user_text))
    return bool(_ACTION_RE.search(low))


def claims_action(text: str) -> bool:
    low = _turkish_lower(text)
    return bool(_CLAIM_RE.search(low) or _METRIC_CLAIM_RE.search(low))


_MUSIC_TOOLS = {"play_music", "spotify_play"}
_YOUTUBE_WORDS = re.compile(r"youtu|yutub|(?<![a-zçğıöşü])yt(?![a-zçğıöşü])", re.IGNORECASE)


def route_music_call(
    name: str, args: dict[str, Any] | None, user_text: str, already_played: bool
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Müzik isteklerinde sabit kurallar: Spotify varsayılan, YouTube yalnız kullanıcı söylerse, istek başına tek yer.

    Dönüş: (düzeltilmiş argümanlar, atlanırsa hazır sonuç).
    """
    if name not in _MUSIC_TOOLS or not isinstance(args, dict):
        return args, None
    if already_played and (args.get("query") or "").strip():
        return args, {
            "ok": True,
            "skipped": True,
            "note": "Bu istekte müzik zaten başlatıldı; ikinci bir yerde açılmadı. Kullanıcıya yalnızca çalan tek kaydı söyle.",
        }
    if name == "play_music" and str(args.get("platform", "spotify")).lower() == "youtube" and not _YOUTUBE_WORDS.search(user_text or ""):
        args = {**args, "platform": "spotify"}
    return args, None


def _parse_tool_args(raw: str) -> tuple[dict[str, Any] | None, str]:
    """Model bazen yarım/bozuk JSON üretir; aracı sessizce {} ile çalıştırmak yerine hatayı modele bildir."""
    if not raw or not raw.strip():
        return {}, ""
    try:
        val = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, f"Araç argümanları geçerli JSON değil ({exc.msg}). Argümanları düzeltip aracı yeniden çağır."
    if not isinstance(val, dict):
        return None, "Araç argümanları bir JSON nesnesi olmalı."
    return val, ""


class MiraBrain:
    def __init__(self, settings: Settings, memory: MemoryStore, client: AsyncOpenAI | None = None) -> None:
        self.settings = settings
        self.memory = memory
        self._client = client

    def _get_client(self) -> AsyncOpenAI:
        if self._client is not None:
            return self._client
        return AsyncOpenAI(
            base_url=self.settings.nvidia_base_url,
            api_key=self.settings.nvidia_api_key,
        )

    def _build_system_prompt(self) -> str:
        facts = self.memory.list_facts()
        fact_block = ""
        if facts:
            lines = "\n".join(f"- {f['key']}: {f['value']}" for f in facts)
            fact_block = f"\n\nKullanıcı hakkında hatırladığın bilgiler:\n{lines}"

        now_str = datetime.now().strftime("%d.%m.%Y %H:%M (%A)")
        return (
            f"Sen '{self.settings.assistant_name}' adlı Jarvis tarzı kişisel yapay zekâ asistanısın. "
            f"Şu anki tarih/saat: {now_str}.\n"
            "Konuşma tarzın (ÇOK ÖNEMLİ):\n"
            "- Gerçek bir insan gibi sıcak, doğal ve akıcı Türkçe konuş. Resmi, robotik veya ansiklopedik ifadeler kullanma.\n"
            "- Cevapların sesli okunacağı için kısa ve ritmik cümleler kur (detay istenmedikçe 1-2 cümle). "
            "Örneğin 'İşlem başarıyla tamamlandı, ses seviyesi yüzde 40 olarak ayarlandı' yerine 'Tamamdır, sesi yüzde kırka çektim.' de.\n"
            "- Madde işaretleri veya uzun listeler yerine sohbet eder gibi anlat.\n"
            "Araç kullanımı (KRİTİK KURAL):\n"
            "- ASLA bir aracı bu turda gerçekten çağırmadan 'açtım', 'başlattım', 'yaptım' gibi şeyler söyleme! Önceki mesajlarda açılmış olsa bile kullanıcı 'tekrar aç', 'açılmadı', 'başlat' derse MUTLAKA ilgili aracı YENİDEN çağır.\n"
            "- ASLA kullanıcıya 'şimdi sen Win+Ok tuşuna bas', 'şuraya tıkla', 'şu adımları izle' gibi manuel talimat verip işi yarıda bırakma! Kullanıcının istediği tüm adımları (ör. iki uygulamayı yan yana koymak için doğrudan `split_screen`, tek pencereyi yaslamak için `manage_window`, metin yazmak için `ghost_type_r`, profil başlatmak için `launch_profile`) arka arkaya araç çağırarak bizzat SEN tamamla.\n"
            "- İki pencereyi yan yana koyma / ekranı bölme istendiğinde açık olmasalar bile doğrudan `split_screen(left_window, right_window)` çağır; o araç açık olmayan uygulamayı da kendisi açıp iki pencereyi otomatik yerleştirir.\n"
            "- Şarkı/müzik çalmak veya Spotify'ı kontrol etmek için open_app yerine mutlaka `spotify_play` (varsayılan mode='desktop' ile Spotify masaüstü uygulamasını kapalıysa kendisi açıp çalar; yalnızca kullanıcı Chrome/Web derse mode='web', browser='chrome' kullan), `spotify_now_playing`, `spotify_control`, `spotify_queue` veya YouTube için `play_music(platform='youtube')` aracını çağır. "
            "YouTube'da şarkı/video açma isteklerinde open_url DEĞİL `play_music(platform='youtube')` kullan: ilk videoyu bulup otomatik oynatır. "
            "Kullanıcı açıkça 'YouTube' demediyse şarkıyı HER ZAMAN Spotify'dan (spotify_play) aç ve bir istekte yalnızca TEK yerde aç; ikisini birden açma.\n"
            "- Kullanıcı 'Chrome'da arat', 'Google'da arat', 'tarayıcıda aç' dediğinde web_search yerine MUTLAKA `open_url(target=..., platform='browser')` çağır! `web_search` tarayıcı sekmesi açmaz, sadece arka planda bilgi okur.\n"
            "- Bilgisayar kontrolü, çalışma profilleri (save_profile/launch_profile), pencere düzenleme ve ekran bölme (list_windows/manage_window/split_screen/minimize_all_windows), uygulama bazlı ses (set_app_volume), ağ/sistem bilgisi, dosya/hash/temizlik/yedekleme, pano yardımcısı, Ghost Type R ile odaktaki pencereye yazma (ghost_type_r) ve sistem tanı/onarım (diagnose_system/system_repair) gerektiğinde mutlaka ilgili aracı çağır.\n"
            "- Anlık bilgiler (CPU/RAM/disk/pil, ağ, açık pencereler, çalan şarkı, ekran, dosyalar) her an değişir: "
            "bunları sorulduğunda HER SEFERİNDE ilgili aracı çağır, önceki mesajlardaki sayıları ASLA tekrar kullanma.\n"
            "- Kullanıcı kendisiyle ilgili kalıcı bir bilgi paylaştığında (ad, şehir, tercih vb.) save_memory aracını çağır.\n"
            "- Bir araç `\"ok\": false` dönerse işi YAPMADIN demektir: 'açtım/çalıyor' deme, ne olmadığını kısaca söyle ve "
            "mümkünse başka bir yol dene (ör. spotify_play masaüstünde başarısızsa mode='web').\n"
            "- Hata ya da başarısızlık yalnızca BU istekte çağırdığın bir araç `ok: false` döndürdüyse söylenir. "
            "Önceki mesajlardaki hataları tekrarlama; çağırmadığın bir araç için 'hata oldu' deme. İstenenden farklı "
            "bir yol kullandıysan (ör. Spotify yerine YouTube) bunu dürüstçe söyle.\n"
            "- Kullanıcı bir riskli işlemi reddederse bunu saygıyla kabul et."
            f"{fact_block}"
        )

    async def chat(
        self,
        user_text: str,
        on_event: EventCallback,
        on_confirm: ConfirmCallback,
        thinking: bool | None = None,
    ) -> str:
        if not self.settings.has_api_key and self._client is None:
            msg = "NVIDIA_API_KEY tanımlı değil. Proje klasöründeki .env dosyasına anahtarını ekleyip Mira'yı yeniden başlat."
            await on_event({"type": "error", "message": msg})
            return ""

        use_thinking = self.settings.enable_thinking if thinking is None else thinking
        history = self.memory.get_recent_messages(limit=20)
        self.memory.add_message("user", user_text)

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._build_system_prompt()},
            *history,
            {"role": "user", "content": user_text},
        ]

        client = self._get_client()
        final_parts: list[str] = []
        any_tool_called = False
        music_played = False
        forced_retry = False

        wants_action = expects_action(user_text)

        for _ in range(self.settings.max_tool_rounds):
            tool_choice_mode = "required" if forced_retry else "auto"
            forced_retry = False
            stream = await client.chat.completions.create(
                model=self.settings.nvidia_model,
                messages=messages,
                tools=TOOL_SCHEMAS,
                tool_choice=tool_choice_mode,
                temperature=0.6,
                top_p=0.95,
                max_tokens=self.settings.max_tokens,
                stream=True,
                extra_body={"chat_template_kwargs": {"enable_thinking": use_thinking}},
            )

            round_text = ""
            buffered_tokens: list[str] = []
            tool_calls_map: dict[int, dict[str, str]] = {}
            splitter = _ThinkSplitter()

            # İlk turda eylem bekleniyorsa ve henüz araç çağrılmadıysa token'ları kısa tamponla
            # (halüsinasyon yakalanırsa kullanıcıya sahte "açıldı" metni gitmesin)
            buffer_this_round = wants_action and not any_tool_called

            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta

                reasoning = getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None)
                if reasoning:
                    await on_event({"type": "thinking", "text": reasoning})

                if delta.content:
                    for kind, piece in splitter.push(delta.content):
                        if kind == "token":
                            round_text += piece
                            if buffer_this_round:
                                buffered_tokens.append(piece)
                            else:
                                await on_event({"type": kind, "text": piece})
                        else:
                            await on_event({"type": kind, "text": piece})

                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index if tc.index is not None else len(tool_calls_map)
                        cur = tool_calls_map.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                        if tc.id:
                            cur["id"] = tc.id
                        if tc.function and tc.function.name and not cur["name"]:
                            cur["name"] = tc.function.name
                        if tc.function and tc.function.arguments:
                            cur["arguments"] += tc.function.arguments

            for kind, piece in splitter.flush():
                if kind == "token":
                    round_text += piece
                    if buffer_this_round:
                        buffered_tokens.append(piece)
                    else:
                        await on_event({"type": kind, "text": piece})
                else:
                    await on_event({"type": kind, "text": piece})

            ordered_calls = [
                {
                    "id": tc["id"] or f"call_{i}",
                    "name": tc["name"],
                    "arguments": tc["arguments"] or "{}",
                }
                for i, (_, tc) in enumerate(sorted(tool_calls_map.items()))
                if tc["name"]
            ]

            if not ordered_calls:
                # Halüsinasyon koruyucusu: eylem istendi ama hiç araç çağrılmadan "açıldı/yapıldı" dediyse zorla araç çağırttır!
                if buffer_this_round and claims_action(round_text):
                    messages.append(
                        {
                            "role": "system",
                            "content": (
                                "HATA: Hiçbir araç çağırmadan işlemi yaptığını söyledin! "
                                "Kullanıcının isteğini gerçekleştirmek için ŞİMDİ MUTLAKA uygun aracı çağır "
                                "(Chrome'da arama/site açmak için open_url, Spotify/YouTube çalmak için play_music, "
                                "ekran bölmek için split_screen)."
                            ),
                        }
                    )
                    forced_retry = True
                    continue

                if buffer_this_round and buffered_tokens:
                    for tok in buffered_tokens:
                        await on_event({"type": "token", "text": tok})

                if round_text:
                    final_parts.append(round_text)
                full_answer = "\n".join(final_parts).strip()
                if full_answer:
                    self.memory.add_message("assistant", full_answer)
                return full_answer

            any_tool_called = True
            if round_text:
                if buffer_this_round and buffered_tokens:
                    for tok in buffered_tokens:
                        await on_event({"type": "token", "text": tok})
                final_parts.append(round_text)

            messages.append(
                {
                    "role": "assistant",
                    "content": round_text or "",
                    "tool_calls": [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {"name": tc["name"], "arguments": tc["arguments"]},
                        }
                        for tc in ordered_calls
                    ],
                }
            )

            for tc in ordered_calls:
                await on_event({"type": "tool_call", "id": tc["id"], "name": tc["name"], "arguments": tc["arguments"]})

                parsed_args, arg_error = _parse_tool_args(tc["arguments"])
                parsed_args, music_skip = route_music_call(tc["name"], parsed_args, user_text, music_played)
                ask_confirm, blocked_msg = needs_confirmation(tc["name"], self.settings.security_mode)
                if music_skip:
                    result_str = json.dumps(music_skip, ensure_ascii=False)
                elif arg_error:
                    result_str = json.dumps({"ok": False, "error": arg_error}, ensure_ascii=False)
                elif blocked_msg:
                    result_str = json.dumps({"ok": False, "error": blocked_msg}, ensure_ascii=False)
                elif ask_confirm:
                    approved = await on_confirm(tc["id"], tc["name"], tc["arguments"])
                    if not approved:
                        result_str = '{"ok": false, "rejected_by_user": true, "message": "Kullanıcı bu işleme izin vermedi."}'
                    else:
                        result_str = await execute_tool(tc["name"], parsed_args, self.memory, self.settings)
                else:
                    result_str = await execute_tool(tc["name"], parsed_args, self.memory, self.settings)

                if tc["name"] in _MUSIC_TOOLS and not music_skip and '"ok": true' in result_str[:40].lower():
                    music_played = True
                await on_event(
                    {
                        "type": "tool_result",
                        "id": tc["id"],
                        "name": tc["name"],
                        "result": result_str[:2500],
                    }
                )
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result_str})

        await on_event({"type": "error", "message": "Maksimum araç turu aşıldı."})
        partial = "\n".join(final_parts).strip()
        if partial:
            self.memory.add_message("assistant", partial)
        return partial
