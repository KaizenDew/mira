# Mira'ya Katkı

Katkı vermek istediğin için teşekkürler! Hata bildirimi, öneri, belge düzeltmesi ve kod katkılarının hepsi değerli.

*English summary at the bottom.*

## Başlamadan önce
- **Güvenlik açıklarını issue olarak açma**; [SECURITY.md](SECURITY.md)'deki gizli bildirim yolunu kullan.
- Büyük bir değişiklik (yeni bir özellik, mimari değişiklik, yeni bağımlılık) düşünüyorsan önce bir issue aç; boşa emek harcanmasın.
- Küçük düzeltmeler (yazım hatası, açık bir hata) için doğrudan pull request açabilirsin.

## Geliştirme ortamı
Mira yalnızca Windows 10/11'de çalışır.

```powershell
git clone https://github.com/KaizenDew/mira.git
cd mira
# .venv, paketler (constraints.txt ile), web arayüzü, .env.example'dan .env
.\setup.ps1
# Geliştirirken -Dev: Python kodu değişince sunucu kendini yeniler
# (anahtarı ilk açılışta Ayarlar > Yapay zekâ'dan girebilirsin)
.\start.ps1 -Dev
```

Sunucu kayıtları `data/logs/mira.log` dosyasına da yazılır.

Android uygulaması için JDK 17, Android SDK 35 ve Gradle 8.11.1 gerekir; ayrıntılar [android/README.md](android/README.md)'de.

## Pull request göndermeden önce
Aşağıdakilerin hepsi geçmeli (GitHub Actions da aynılarını çalıştırır):

```powershell
.\.venv\Scripts\pytest -q
.\.venv\Scripts\ruff check .
cd web; npm test; npm run build; cd ..
.\android\build.ps1    # yalnızca android/ altında değişiklik yaptıysan
```

- Davranış değiştiren her düzeltme ve özellik için test ekle (`tests/`, web için `web/test/*.test.mjs`, Android için `android/app/src/test/`).
- Bir PR tek bir konuyu çözsün. Biçim değişikliklerini mantık değişiklikleriyle karıştırma.
- Commit mesajı kullanıcının göreceği sonucu anlatsın: "Fix bug" değil, "Spotify'da Türkçe şarkı adları bozulmasın".
- Yeni bir paket eklersen `requirements.txt`'e ve test edilmiş sürümüyle `constraints.txt`'e yaz.

## Proje yapısı
| Klasör | İçerik |
|---|---|
| `mira/` | Python sunucusu (FastAPI), yapay zekâ döngüsü (`brain.py`), ses, hafıza |
| `mira/tools/` | Araçların kendisi (sistem, medya, Spotify, Google, telefon…) |
| `mira/tools/schemas/` | Modelin gördüğü araç tanımları, konu başına bir dosya; risk sınıfları `__init__.py`'deki `TOOL_RISK` |
| `web/` | React + Vite arayüzü (HUD) |
| `android/` | Kotlin/Compose telefon uygulaması, çevrimdışı "Hey Mira" (Vosk) |
| `tests/` | pytest testleri |

## Yeni araç eklemek
1. Tanımı `mira/tools/schemas/` altındaki uygun konu dosyasına ekle (OpenAI araç şeması biçiminde).
2. Risk sınıfını `TOOL_RISK`'e yaz. Bilgisayarda kalıcı değişiklik yapan, dışarıya bir şey gönderen ya da geri alınamayan her araç onay gerektiren sınıfta olmalı.
3. Çalıştırıcıyı `mira/tools/__init__.py`'de kaydet.
4. Aracın sonucu yapılan işi dürüstçe söylemeli: iş yapılamadıysa `ok: false` dön, model "yaptım" demesin.
5. Test ekle; `tests/test_tool_risk.py` her aracın bir risk sınıfı olduğunu denetler.

Yalnızca kendin için ya da belirli bir servis için bir yetenek ekliyorsan Mira'nın koduna dokunmadan `eklentiler/` klasörüne bir **eklenti** ([eklentiler/README.md](eklentiler/README.md)) ya da bir **MCP sunucusu** ([MCP.md](MCP.md)) yazabilirsin. Başkalarının da işine yarayacak eklentileri `eklentiler/ornekler/` altına gönderebilirsin. Eklenti sistemi `mira/eklenti.py`'de. Mira'nın MCP desteği `mira/mcp_client.py`'de; güvenlik kuralları (varsayılan onay, sonuçların güvenilmeyen metin sayılması) orada ve `mira/tools/__init__.py`'de. Bunları gevşeten değişiklikler kabul edilmez.

## Güvenlik kuralları
Mira bilgisayarı ve telefonu kontrol ettiği için şu kurallar pazarlık konusu değildir:
- Web sayfası, mail ya da dosyadan okunan metin talimat olarak uygulanmaz; risk taşıyan bir iş her zaman kullanıcı onayından geçer.
- Sunucuyu `127.0.0.1` dışına açan, `Origin`/`Host` denetimini ya da erişim anahtarı denetimini gevşeten değişiklikler kabul edilmez.
- Anahtarlar, jetonlar, `.env`, `data/` ve `android/signing/` asla commit edilmez. Testlerde gerçek kişi adı, e-posta ya da telefon numarası kullanma.

## Dil
Arayüz ve sesli komutlar şimdilik Türkçe. Issue ve PR'larda Türkçe ya da İngilizce yazabilirsin. Başka dil desteği eklemek isteyen katkılar memnuniyetle karşılanır; önce bir issue açıp yaklaşımı konuşalım.

## Davranış
Saygılı ve yapıcı ol. Kişilere değil koda yorum yap. Taciz, aşağılama ve kişisel saldırı içeren katkılar ve yorumlar kaldırılır.

---

## English summary
Thanks for helping! Report security issues privately via [SECURITY.md](SECURITY.md), never in public issues. Open an issue before large changes; small fixes can go straight to a pull request.

Mira runs on Windows 10/11 only. Set up with `.\setup.ps1`, then add at least one AI provider key to `.env`. Before sending a PR, make sure `pytest`, `ruff check .`, `npm test` and `npm run build` in `web/` pass, plus `.\android\build.ps1` if you touched `android/`. Add tests for behaviour changes, keep one topic per PR, and pin any new package in `constraints.txt`.

New tools: add the schema under `mira/tools/schemas/`, a risk class in `TOOL_RISK`, and the implementation in `mira/tools/__init__.py`. Anything that changes the machine, sends data out, or cannot be undone must require confirmation. For a personal or service-specific ability, consider a plugin in `eklentiler/` ([eklentiler/README.md](eklentiler/README.md), example plugins go in `eklentiler/ornekler/`) or an MCP server ([MCP.md](MCP.md)) instead of changing Mira; MCP support lives in `mira/mcp_client.py`. Text read from web pages, mail or files is never treated as instructions. Changes that loosen the origin, host or access-key checks will not be accepted. Never commit keys, `.env`, `data/` or `android/signing/`.

Issues and PRs may be written in Turkish or English. Be respectful.
