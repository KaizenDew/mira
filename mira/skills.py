"""Beceriler: kullanıcının sohbette öğrettiği "X dediğimde Y yap" kuralları.

Kayıt `routines` tablosunda durur: ad, tetikleyici sözler ve yapılacak adımlar.
- Söylenen cümle bir tetikleyiciyle (ya da beceri adıyla) birebir eşleşirse adımlar modele doğrudan verilir.
- Benzer ifadeler için beceri listesi sistem talimatında modele gösterilir.
- Kullanıcı öğretirken adımlar çalıştırılmaz, yalnızca kaydedilir.
"""

from __future__ import annotations

import re
from typing import Any

# Tetikleyicinin başında/sonunda söylenmesi eşleşmeyi bozmayan sözler
_FILLERS = frozenset(
    {"hey", "mira", "hadi", "haydi", "lütfen", "bi", "bir", "şimdi", "ya", "abi", "kanka", "tamam", "hemen", "baksana", "bakalım"}
)

_TEACH_RE = re.compile(r"(?<!\w)(?:dediğimde|dediğim zaman|dediğim an|dediğimi|dersem|deyince|diyince|yazdığımda|yazarsam|yazınca)(?!\w)")
# "az önce X dediğimde açmadın" bir şikâyettir, öğretme değil
_COMPLAINT_RE = re.compile(r"(?<!\w)(?:az önce|biraz önce|demin|neden|niye|\w+(?:madın|medin)|\w+(?:madı|medi))(?!\w)")

_FORGET_RE = re.compile(r"(?<!\w)(?:unut(?!ma)|sil(?!ah)|kaldır(?!ım))\w*")
_SKILL_WORD_RE = re.compile(r"(?<!\w)(?:beceri|rutin)")

# Öğretme sırasında çalışmasına izin verilen araçlar
TEACHING_TOOLS = frozenset({"save_routine", "list_routines", "delete_routine", "save_memory"})

# Öğretirken söylenen giriş kalıpları tetikleyiciye dahil değildir
_TEACH_PREFIX_RE = re.compile(
    r"^(?:(?:bundan sonra|bundan böyle|bir dahakine|bidahakine|bir dahaki sefere|bidahaki sefere)(?!\w)[\s,]*)+", re.IGNORECASE
)

_MAX_LISTED = 30
_MAX_STEPS_CHARS = 300


def normalize(text: str) -> str:
    """Türkçe küçük harf, noktalama yok, tek boşluk."""
    low = (text or "").replace("I", "ı").replace("İ", "i").lower()
    return " ".join(re.findall(r"\w+", low))


def clean_triggers(triggers: Any) -> list[str]:
    """Model tek metin ya da liste gönderebilir; boş ve tekrar edenler atılır."""
    if isinstance(triggers, str):
        triggers = re.split(r"[,;\n]", triggers)
    out: list[str] = []
    seen: set[str] = set()
    for item in triggers or []:
        phrase = _TEACH_PREFIX_RE.sub("", str(item).strip().strip("\"'“”‘’ "))
        key = normalize(phrase)
        if key and key not in seen:
            seen.add(key)
            out.append(phrase)
    return out


def _matches(words: list[str], trigger: list[str], fillers: frozenset[str]) -> bool:
    """Cümle tetikleyicinin kendisi mi? Yanında yalnızca dolgu sözcükleri olabilir."""
    size = len(trigger)
    for start in range(len(words) - size + 1):
        if words[start : start + size] == trigger and all(w in fillers for w in words[:start] + words[start + size :]):
            return True
    return False


def match_skill(user_text: str, skills: list[dict[str, Any]], assistant_name: str = "Mira") -> dict[str, Any] | None:
    """Cümleye uyan beceri; birden çoksa en uzun tetikleyici, eşitlikte en son kaydedilen."""
    words = normalize(user_text).split()
    if not words:
        return None
    fillers = _FILLERS | frozenset(normalize(assistant_name).split())
    best: tuple[tuple[int, str, int], dict[str, Any]] | None = None
    for skill in skills:
        for phrase in [*(skill.get("triggers") or []), skill.get("name", "")]:
            trigger = normalize(phrase).split()
            if trigger and _matches(words, trigger, fillers):
                rank = (len(trigger), str(skill.get("created_at", "")), int(skill.get("id") or 0))
                if best is None or rank > best[0]:
                    best = (rank, skill)
    return best[1] if best else None


def mentioned_skill(user_text: str, skills: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Cümlenin içinde adı ya da sözü geçen beceri (Türkçe ek alabilir: "film moduna"). En uzun söz kazanır."""
    text = f" {normalize(user_text)}"
    found = [
        (len(key), skill)
        for skill in skills
        for key in (normalize(p) for p in [*(skill.get("triggers") or []), skill.get("name", "")])
        # Kısa tek sözcükler ("iş") başka sözcüklerin başında rastgele geçer
        if len(key) >= 4 and f" {key}" in text
    ]
    return max(found, key=lambda item: item[0])[1] if found else None


def is_forgetting(user_text: str, skills: list[dict[str, Any]]) -> bool:
    low = normalize(user_text)
    return bool(_FORGET_RE.search(low)) and bool(_SKILL_WORD_RE.search(low) or mentioned_skill(user_text, skills))


def is_teaching(user_text: str) -> bool:
    low = normalize(user_text)
    return bool(_TEACH_RE.search(low)) and not _COMPLAINT_RE.search(low)


def prompt_block(skills: list[dict[str, Any]]) -> str:
    rules = (
        "\n\nBeceriler:\n"
        "- Kullanıcı 'X dediğimde Y yap', 'bundan sonra X dersem Y' gibi bir şey ÖĞRETİRSE `save_routine` çağır "
        "(name: kısa ad, triggers: kullanıcının söyleyeceği sözler, prompt: yapılacak adımlar) ve adımları ŞİMDİ çalıştırma. "
        "Aynı sözü yeniden öğretirse aynı adla kaydet (güncellenir). Unutmasını isterse `delete_routine`, neler bildiğini sorarsa `list_routines`.\n"
        "- Belirli bir söze bağlı olmayan kalıcı tercihleri `save_memory` ile sakla.\n"
    )
    if not skills:
        return rules
    lines = []
    for skill in sorted(skills, key=lambda s: str(s.get("created_at", "")), reverse=True)[:_MAX_LISTED]:
        phrases = ", ".join(f'"{p}"' for p in (skill.get("triggers") or [skill.get("name", "")]))
        steps = " ".join(str(skill.get("prompt", "")).split())[:_MAX_STEPS_CHARS]
        lines.append(f"- {skill.get('name')} | sözler: {phrases} | yap: {steps}")
    return (
        rules
        + "Sana öğretilen beceriler (kullanıcı bu sözlerden birini ya da çok yakın bir halini söylerse adımları araçlarla uygula):\n"
        + "\n".join(lines)
    )


def run_note(skill: dict[str, Any]) -> str:
    return (
        f"Kullanıcı sana öğrettiği '{skill.get('name')}' becerisini tetikledi. ŞİMDİ şu adımları gerekli araçları gerçekten "
        f"çağırarak uygula, sonra sonucu kısaca söyle: {skill.get('prompt')}"
    )


def mention_note(skill: dict[str, Any]) -> str:
    return (
        f"Cümlede öğretilen '{skill.get('name')}' becerisi geçiyor (adımları: {skill.get('prompt')}). Kullanıcı çalıştırmanı "
        "istiyorsa adımları ŞİMDİ araçlarla yeniden uygula (daha önce yapmış olsan bile). Yalnızca soru soruyor ya da "
        "değiştirmek istiyorsa ona göre davran."
    )


FORGET_NOTE = "Kullanıcı bir beceriyi unutmanı istiyor: `delete_routine` aracını çağırmadan silindi deme."


TEACH_NOTE = (
    "Kullanıcı şu an sana yeni bir beceri öğretiyor. Adımları ŞİMDİ çalıştırma; `save_routine` ile kaydet "
    "(triggers alanına 'dediğimde/dersem' sözünden hemen önceki ifadeyi AYNEN yaz, başka söz uydurma; "
    "'bundan sonra' ve 'bir dahaki sefere' ifadenin parçası değildir) ve neyi öğrendiğini tek cümleyle doğrula. "
    "Ne yapman gerektiği belli değilse kaydetmeden sor."
)
