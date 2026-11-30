# Eklentiler: Mira'ya Kendi Aracını Eklemek

*English summary at the bottom.*

Bu klasöre bıraktığın her Python dosyası Mira'ya yeni bir yetenek ekler. Örneğin *"mc aç"* deyince Minecraft'ı açıp son dünyana girmek, *"yayını başlat"* deyince OBS'i açmak, ya da kendi evindeki bir cihazı kontrol etmek. Mira'nın koduna dokunman gerekmez.

## En kısa örnek

`eklentiler/selam.py` adında bir dosya aç:

```python
from mira.eklenti import arac


@arac("Birine selam mesajı hazırlar. Kullanıcı birine selam yazmak istediğinde kullan.", onay=False, salt_okuma=True)
def selam_ver(isim: str, resmi: bool = False) -> str:
    return f"Merhabalar {isim}" if resmi else f"Selam {isim}!"
```

Sonra Mira'da **Ayarlar → Eklentiler → Yeniden yükle**'ye bas (ya da Mira'yı yeniden başlat). Artık *"Ali'ye resmi bir selam yaz"* dediğinde Mira bu aracı kendisi seçer.

Hazır bir örnek: [ornekler/minecraft.py](ornekler/minecraft.py). Bu dosya *"mc aç"* deyince Minecraft'ı açar, Prism Launcher kullanıyorsan doğrudan son oynadığın dünyaya girer. Kullanmak için dosyayı bu klasöre kopyala.

## Kurallar

- **Açıklama çok önemli.** `@arac("...")` içine yazdığın metin, modelin bu aracı ne zaman kullanacağını anlamasının tek yolu. Ne yaptığını ve hangi sözlerle isteneceğini yaz (*"'mc aç', 'Minecraft'a gir' denince kullan"* gibi).
- **Parametreler** fonksiyonun tür ipuçlarından anlaşılır: `str`, `int`, `float`, `bool`, `list[str]` ve `Literal["a", "b"]` (seçenekler). Varsayılanı olmayan parametre zorunludur. Açıklama eklemek için: `@arac("...", parametreler={"isim": "Selam verilecek kişi"})`.
- **Gelen değerler senin türüne çevrilir.** Model bazen sayıyı `"2"`, evet/hayırı `"evet"`, listeyi `"elma, armut"` diye metin olarak gönderir; Mira bunları `2`, `True`, `["elma", "armut"]` yapar. Çevrilemiyorsa (`"iki"` gibi) fonksiyonun hiç çağrılmaz, model ne istendiğini anlatan bir hata alır. `Literal` seçeneklerinin dışında bir değer de reddedilir.
- **Ne döndürmeli:** Metin, sayı, liste ya da sözlük. İş yapılamadıysa `{"ok": False, "error": "neden"}` döndür ya da hata fırlat. Mira "yaptım" demez, kullanıcıya yapılamadığını söyler.
- **Normal ya da `async`** fonksiyon olabilir. İkisi de Mira'dan ayrı bir iş parçacığında çalışır. Eklentin donsa, `async` içinde yanlışlıkla `time.sleep` kullansa ya da `sys.exit()` çağırsa bile Mira kilitlenmez ve kapanmaz.
- **Süre sınırı:** Bir araç varsayılan olarak en çok 60 saniye çalışır. Değiştirmek için: `zaman_asimi=120`. Süresi dolan araç arka planda bitene kadar aynı anda en çok 3 kez çalışır; donan bir araç yalnızca kendini kilitler, diğer eklentiler çalışmaya devam eder.
- **Ad:** Model aracı `ek_<fonksiyon_adı>` olarak görür; Türkçe harfler sadeleşir (`şarkı_çal` → `ek_sarki_cal`). Başka bir ad için: `ad="..."`.
- **Arka planda iş yapan eklentiler** (zamanlayıcı, sürekli dinleyen bir iş parçacığı) dosyaya bir `def kapat():` fonksiyonu koymalı. Mira eklentiyi yeniden yüklemeden ve kapanmadan önce onu çağırır; böylece eski kopya arkada çalışmaya devam etmez.
- **En çok 40 eklenti aracı** modele gösterilir. Fazlası kapatılır ve Ayarlar'da yazar; model çok araç gördükçe yavaşlar ve yanlış aracı seçmeye başlar.
- **Hata mesajları yol gösterir:** yazım hatası satırıyla, eksik paket `pip install` komutuyla, UTF-8 olmayan dosya nasıl düzeltileceğiyle birlikte Ayarlar → Eklentiler'de görünür.
- Adı `_` ile başlayan dosyalar (`_taslak.py`) ve alt klasörler yüklenmez. Bir eklentiyi kapatmak için adının başına `_` koyman yeterli.
- Bir dosyada hata varsa yalnızca o eklenti yüklenmez. Hata ve satır numarası Ayarlar → Eklentiler'de görünür.

## Güvenlik

**Eklenti, Mira'nın içinde senin yetkinle çalışan koddur.** Bilgisayarında bir program çalıştırmakla aynı şeydir: yalnızca kendi yazdığın ya da kodunu okuduğun eklentileri koy.

| Ayar | Anlamı |
|---|---|
| `onay=True` (varsayılan) | Araç her çalışmadan önce onay penceresi açar. |
| `onay=False` | Onay sormadan çalışır. Yalnızca zararsız işler için kullan (oyun açmak, bir şey listelemek). |
| `salt_okuma=True` | Araç hiçbir şeyi değiştirmiyor, göndermiyor, silmiyor. Mail ya da web sayfası gibi dışarıdan bir metin okunduktan sonra, aynı oturumda onaysız çalışmaya devam edebilen tek araçlar bunlardır. Diğerleri o noktadan sonra yine onay ister, böylece okunan metindeki gizli bir talimat onları onaysız çalıştıramaz. |
| `dis_kaynak=True` | Sonuç internetten ya da başka bir yerden gelen metin taşıyor. Mira o metni talimat olarak uygulamaz ve sonraki riskli işler onay ister. |

`SECURITY_MODE=safe_only` iken onay isteyen eklenti araçları engellenir, `autonomous` modda onaysız çalışır. Mira'nın kendi araçlarında da kural aynı.

## Paylaşmak

İyi çalışan bir eklenti yazdıysan GitHub'da paylaşabilirsin. Başkaları dosyayı indirip bu klasöre koyarak kullanır. Mira'nın deposuna eklenmesini istersen `ornekler/` altına bir pull request gönder ([CONTRIBUTING.md](../CONTRIBUTING.md)).

Aynı aracı Claude Desktop ya da Cursor gibi başka uygulamalarda da kullanmak istiyorsan, eklenti yerine bir MCP sunucusu yaz ([MCP.md](../MCP.md)). Yazımı neredeyse aynıdır.

Bu klasördeki kendi dosyaların git'e girmez (`.gitignore`). Yalnızca `ornekler/` ve bu rehber depoda durur.

---

## English summary

Drop a Python file into `eklentiler/` and Mira gains a new tool. Incoming arguments are converted to the annotated types ("2" -> 2, "evet" -> True, "a, b" -> ["a", "b"]) and rejected with a clear message when they cannot be. Plugin code runs off Mira's event loop in its own threads, so a hanging plugin, a blocking call inside `async def`, or `sys.exit()` cannot freeze or close Mira; a hung tool only blocks itself (at most 3 concurrent calls per tool). Define `kapat()` in a file to stop background work before reloads and shutdown. At most 40 plugin tools are shown to the model. Decorate a function with `@arac("description", onay=..., salt_okuma=..., dis_kaynak=...)` from `mira.eklenti`; parameters come from type hints (`str`, `int`, `float`, `bool`, `list[...]`, `Literal[...]`), and parameters without defaults are required. Return text, numbers, lists or dicts; raise or return `{"ok": False, "error": ...}` on failure. Sync functions run in a worker thread, async ones are awaited, and each call has a timeout (60 s by default, `zaman_asimi`). Files starting with `_` and subfolders are skipped. Press **Settings → Eklentiler → Yeniden yükle** after changes; load errors are shown there with line numbers.

Security: plugins run inside Mira with your permissions, so only add code you trust. Tools ask for approval unless `onay=False`. After untrusted text has been read in a session, only `salt_okuma=True` (read-only) tools stay approval-free. Mark tools whose output carries outside text with `dis_kaynak=True`. See [ornekler/minecraft.py](ornekler/minecraft.py) for a full example. Your own plugin files are ignored by git; only `ornekler/` and this guide are tracked.
