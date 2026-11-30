"""İstek üzerine tek dosyalık web sitesi yapar ve ekranda açar ("bana portfolio sitesi yap").

Neden ayrı bir araç: modelin bütün sayfayı write_file aracının argümanına yazması hem sohbet
cevabının token sınırına takılıyor (yarım kalan araç çağrısı sessizce kayboluyordu) hem de çok yavaş.
Burada sayfa ayrı bir model isteğinde düz metin olarak, geniş token sınırıyla akış hâlinde üretilir.

React istenirse kurulum (npm) gerektirmesin diye React + Babel CDN'den yüklenir; dosya çift
tıklayınca da açılır.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

SITES_DIR = Path.home() / "Documents" / "Mira Siteler"
MAX_TOKENS = 16000
# Sayfa token sınırında kesilirse model kaldığı yerden devam ettirilir (en fazla bu kadar ek parça)
MAX_CONTINUATIONS = 3
_CONTINUE = (
    "Sayfa yarıda kesildi. Tam olarak kaldığın karakterden devam et: önceki kısmı tekrar etme, "
    "açıklama ya da markdown çiti ekleme, yalnızca devamını yaz ve </html> ile bitir."
)

_REACT_RULES = """\
- React 18 kullan, kurulum gerektirmeden: <head> içinde şu üç betik olsun:
  <script crossorigin src="https://unpkg.com/react@18/umd/react.production.min.js"></script>
  <script crossorigin src="https://unpkg.com/react-dom@18/umd/react-dom.production.min.js"></script>
  <script src="https://unpkg.com/@babel/standalone/babel.min.js"></script>
- Bütün uygulama tek bir <script type="text/babel"> içinde fonksiyon bileşenleriyle yazılsın
  (useState/useEffect ile en az bir etkileşim: ör. proje filtresi, tema düğmesi ya da iletişim formu).
- Sonunda ReactDOM.createRoot(document.getElementById("root")).render(<App />) olsun."""

_HTML_RULES = "- Düz HTML + CSS + gerekirse az miktarda JavaScript kullan; dış kütüphane gerekmez."

_SYSTEM = """Sen deneyimli bir ön yüz geliştiricisi ve tasarımcısın. Kullanıcının istediği web sitesini
TEK bir index.html dosyası olarak yaz.

Kurallar:
{framework_rules}
- CSS aynı dosyada <style> içinde olsun; modern, özenli ve mobil uyumlu bir tasarım yap
  (iyi tipografi, boşluk, renk uyumu, hover/geçiş efektleri). Görsel gerekiyorsa CSS gradyanları,
  emoji ya da inline SVG kullan; olmayan resim dosyalarına bağlantı verme.
- Kullanıcı kişisel bilgi vermediyse gerçekçi ama açıkça örnek olan yer tutucular kullan
  (ör. "Adın Soyadın", "ornek@eposta.com"); gerçek bir kişiyi taklit etme.
- Metinler kullanıcının dilinde olsun (aksi istenmedikçe Türkçe).
- Kısa ve öz yaz: tekrar eden CSS'ten kaçın, bütün dosya yaklaşık 900 satırı geçmesin.
- Yalnızca dosyanın içeriğini yaz: <!DOCTYPE html> ile başla, </html> ile bitir. Açıklama ya da
  markdown çiti ekleme."""

_FENCE_RE = re.compile(r"```(?:html)?\s*\n(.*?)(?:\n```|$)", re.DOTALL | re.IGNORECASE)


def slugify(name: str) -> str:
    table = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (name or "").translate(table)).strip("-").lower()
    return s[:48] or "site"


def extract_html(text: str) -> str:
    """Model cevabından HTML'i çıkarır (markdown çiti ya da baştaki açıklama varsa atılır)."""
    t = (text or "").strip()
    m = _FENCE_RE.search(t)
    if m and "<html" in m.group(1).lower():
        t = m.group(1).strip()
    low = t.lower()
    start = low.find("<!doctype")
    if start < 0:
        start = low.find("<html")
    if start > 0:
        t = t[start:]
    end = t.lower().rfind("</html>")
    if end >= 0:
        t = t[: end + len("</html>")]
    return t.strip()


def strip_continuation(text: str) -> str:
    """Devam parçasının başına model yine de çit koyduysa at."""
    t = text
    if t.lstrip().startswith("```"):
        t = t.lstrip().partition("\n")[2]
    return t.replace("\n```", "").rstrip("`")


def target_dir(name: str, base: Path | None = None) -> Path:
    """Aynı adlı site varsa üzerine yazmaz: portfolio, portfolio-2, …"""
    root = base or SITES_DIR
    slug = slugify(name)
    d = root / slug
    n = 2
    while (d / "index.html").exists():
        d = root / f"{slug}-{n}"
        n += 1
    return d


async def build(
    args: dict[str, Any],
    generate: Callable[[list[dict[str, Any]], int], Awaitable[tuple[str, bool]]],
    open_file: Callable[[str], Any] | None,
    status: Callable[[str], Awaitable[None]],
    base: Path | None = None,
) -> dict[str, Any]:
    brief = str(args.get("brief") or "").strip()
    if not brief:
        return {"ok": False, "error": "Nasıl bir site istendiği (brief) boş."}
    name = str(args.get("name") or "").strip() or brief[:30]
    framework = str(args.get("framework") or "react").strip().lower()
    react = framework != "html"

    await status(f"Siteyi yazıyorum: {name}")
    system = _SYSTEM.format(framework_rules=_REACT_RULES if react else _HTML_RULES)
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": brief}]
    raw, truncated = await generate(messages, MAX_TOKENS)
    parts = 0
    while (truncated or "</html>" not in raw.lower()) and parts < MAX_CONTINUATIONS and raw.strip():
        parts += 1
        await status(f"Site uzun oldu, devamını yazıyorum ({parts}/{MAX_CONTINUATIONS})")
        more, truncated = await generate(
            [*messages, {"role": "assistant", "content": raw}, {"role": "user", "content": _CONTINUE}], MAX_TOKENS
        )
        if not more.strip():
            break
        raw += strip_continuation(more)
    html = extract_html(raw)
    # Bu hatalarda sohbet modeli aracı yeniden çağırmasın: her deneme dakikalar sürüyor
    no_retry = " Aracı tekrar çağırma; kullanıcıya kısaca söyle."
    if "<html" not in html.lower() or "</html>" not in html.lower():
        return {"ok": False, "error": "Model sayfayı tamamlayamadı (yarım kaldı)." + no_retry}
    if react and "ReactDOM" not in html:
        return {"ok": False, "error": "Üretilen sayfada React kullanılmamış." + no_retry}

    d = target_dir(name, base)
    d.mkdir(parents=True, exist_ok=True)
    path = d / "index.html"
    path.write_text(html, encoding="utf-8")

    url = path.as_uri()
    opened = False
    if open_file is not None and args.get("open", True) is not False:
        try:
            open_file(url)
            opened = True
        except Exception:
            opened = False
    return {
        "ok": True,
        "path": str(path),
        "url": url,
        "framework": "react" if react else "html",
        "bytes": len(html.encode("utf-8")),
        "opened": opened,
        "note": "Site tek dosya; React CDN'den yüklenir, kurulum gerekmez." if react else "Site tek dosya.",
    }
