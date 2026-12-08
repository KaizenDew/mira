# MIRA — Sesli Kişisel Yapay Zekâ Asistanı

*[English](README.en.md)*

Seni duyabilen, Türkçe konuşabilen, bilgisayarını ve Android telefonunu kontrol eden ve ekranını görebilen kişisel masaüstü asistanı. En kolayı ücretsiz bir **Google Gemini** anahtarıyla kullanmak ([aistudio.google.com](https://aistudio.google.com/apikey)); internetsiz çalışsın istersen bilgisayarında **yerel bir model** (Ollama) da kullanabilirsin. Claude, OpenAI ve diğer sağlayıcılar da desteklenir.

> **Şu anki sürüm: 0.9.1-beta (açık beta).** İndirme, Android APK'sı ve sürüm notları: **[Releases](https://github.com/KaizenDew/mira/releases)**. Bu sürümde yeni: İngilizce arayüz ve cevaplar, anahtarların ve hafızanın diskte şifrelenmesi, yavaş model uyarısı ve güncelleme notu ([tüm değişiklikler](CHANGELOG.md)). Hata görürsen *issue* aç ve `data/logs/mira.log`'u ekle (anahtar içermez).

## Özellikler
- **Sesli & Yazılı Etkileşim:** Tarayıcı mikrofonuyla konuş (istersen *"Hey Mira"* sürekli dinleme moduyla), Mira **cümle cümle canlı Türkçe sesle** (`edge-tts`, Emel/Ahmet seçilebilir) cevap versin. `Esc` veya **Sustur** butonuyla anında susturabilirsin.
- **Canlı Sohbet:** Bir kez *"Hey Mira"* de, sonra her seferinde adını söylemeden konuş; Mira konuşurken araya girersen susar. *"Görüşürüz"* deyince ya da sessiz kalınca biter. Gemini anahtarı varsa sohbet **Gemini Live** ile çok daha hızlı ve doğal olur (ücretsiz kota); kota bitince ücretsiz sese kendiliğinden döner. Bilgisayarda ve Android uygulamasında (1.5+) çalışır; telefonda ses bilgisayar üzerinden gider, Gemini anahtarı bilgisayarda kalır.
- **Sistem & Uygulama Kontrolü:** Uygulama açma, ses seviyesi, ekran parlaklığı, canlı CPU/RAM/pil durumu.
- **Dosya, PDF & Pano Araçları:** Bilgisayarda dosya arama, metin/kod/PDF okuma ve özetleme, Windows panosunu (`Ctrl+C`) okuyup özetleme veya panoya kopyalama.
- **Dengeli Güvenlik:** Güvenli işlemler otomatik çalışır; riskli işlemler (PowerShell komutu, dosya yazma, uygulama kapatma, uyku/kilit, not ve beceri silme, pencere kapatan ya da kilitleyen klavye kısayolları) HUD ekranında **İzin Ver / Reddet** onayı ister.
- **Ekranı Görme:** *"Ekranıma bak, bu hata ne?"* dediğinde ekran görüntüsü alıp görsel modelle yorumlar.
- **Ekranı Canlı Görme:** Gemini Live sohbetinde *"Ekranıma bak"* de (ya da **Ekranı göster** düğmesine bas); Mira ekranı canlı izler, ekran değişince fark eder. *"Bakmayı bırak"* deyince, sohbet bitince ya da 5 dakika sonra kapanır. Açıkken arayüzde kırmızı **Ekranı görüyor** göstergesi ve masaüstü kapsülünde **EKRAN** yazar. Görüntüler kaydedilmez, yalnızca açık Live oturumuna gider; ekran değişmedikçe yeni kare gönderilmez.
- **Hafıza:** SQLite tabanlı notlar, zamanlı hatırlatıcılar ve kalıcı hafıza. Eski sohbetler arka planda birkaç cümlelik özetlere dönüşür; *"Geçen hafta tatil hakkında ne konuşmuştuk?"* diye sorabilirsin. *"Konuşmalarımızı unut"* deyince (onayla) sohbet geçmişi ve özetler silinir.
- **Mail Yazma:** *"Ali'ye yarınki toplantıyı soran bir mail yaz"* taslak oluşturur; *"gönder"* ya da *"şu maile yanıt ver"* dersen gönderir. Gönderme her güvenlik modunda (otonom dahil) onay penceresi açar. Bu izin için Google'a bir kez yeniden bağlanman gerekir (`http://127.0.0.1:8765/api/google/login`).
- **Otomatik Yedek (yerel / bulut / ikisi):** Hafıza günde bir kez zip olarak yedeklenir. Kurulumda seçilir (`BACKUP_MODE=local|cloud|both|auto`): yerel `backups\`, bulut OneDrive / Google Drive / Dropbox klasörü ya da doğrudan Google Drive'daki *Mira-Yedek* klasörü (Mira yalnızca kendi dosyalarını görür). Son 14 yedek tutulur; bağlantı jetonları varsayılan olarak yedeğe girmez.
- **Çoklu Yapay Zekâ:** Gemini, Ollama (internetsiz), Claude, OpenAI, Groq, OpenRouter, DeepSeek, Mistral, xAI ya da OpenAI uyumlu herhangi bir adres. Biri düşerse sıradakine geçer; kod, ekranı görme ve arka plan özet işleri ayrı sağlayıcıya verilebilir (Ayarlar → Yapay zekâ).
- **Gelişmiş Hafıza:** Konuşmalardan kalıcı bilgileri (aile, tercihler, hedefler…) kendisi öğrenir; kategorili ve önem puanlı tutar, her mesajda yalnızca ilgili olanları hatırlar. Şifre/kart gibi bilgileri kaydetmez. Ayarlar → Hafıza'dan sabitle/sil.
- **Kendiliğinden Haber Verme:** Takvim yaklaşınca, önemli mail gelince, pil azalınca, disk dolunca sorulmadan söyler; sessiz saatlere uyar.
- **Kendi Tarayıcısı:** *"Bana uygun fiyatlı bir kulaklık bul ve aç"* — görünmez tarayıcısıyla arar, sayfaları okur, bağlantılara tıklar, en iyisini senin ekranında açar.
- **Cihazlar Arası Devir:** *"Bunu telefona aktar"* — çalan müzik, açık sayfa ve kaldığınız yer diğer cihaza geçer.
- **Ekranı İzlerken Araya Girme:** *"Ekranımı izle, hata görürsen söyle"* — en fazla 60 dakika ekrana göz kulak olur, önemli bir şey görünce kendiliğinden konuşur.
- **Durum Ekranı:** Üst çubuktaki nabız simgesi (ya da `Ctrl+K` → *Durum ve kullanım*) hangi araçların ne sıklıkla çalıştığını, hataları, modelin ilk cevap süresini ve son yedeği gösterir; oradan elle yedek de alınır.
- **Beceriler:** Sohbette *"Film zamanı dediğimde sesi %60 yap"* diyerek öğretirsin; sözü söylediğinde adımlar uygulanır. Sol panelden tek tıkla da çalışır (*Günaydın*, *Çalışma Modu*, *Sistem Kontrolü* ve öğrettiklerin).
- **Alkışla Uyandırma:** Ayarlar'dan açınca iki kez alkışlamak "Hey Mira" yerine geçer; ses yalnızca tarayıcıda ölçülür (HUD sekmesi açık kalmalı).
- **Web & Medya:** Web araması, link/haber özetleme, YouTube'da müzik/video açma.
- **Kendi Eklentin:** `eklentiler/` klasörüne tek bir Python dosyası bırakarak Mira'ya kendi aracını eklersin; örneğin *"mc aç"* deyince Minecraft'ı açıp son dünyana girmek. Nasıl yazılacağı: **[eklentiler/README.md](eklentiler/README.md)**.
- **Yeni Yetenekler (MCP):** Claude Desktop ve Cursor'da kullanılan hazır MCP sunucularını (dosyalar, GitHub, akıllı ev…) `data/mcp.json`'a ekleyerek Mira'ya yeni araçlar kazandırırsın; kod yazmak gerekmez. Araçları varsayılan olarak onay ister. Nasıl yapılacağı ve kendi sunucunu yazmak: **[MCP.md](MCP.md)**.
- **İngilizce:** Ayarlar'ın en üstündeki **Dil / Language** ile arayüz İngilizce olur; o zaman Mira da İngilizce cevap verir, İngilizce dinler ve çok dilli bir sesle okur.
- **Şifreli Saklama:** API anahtarları ve bağlantı jetonları Windows'un kullanıcı şifrelemesiyle (DPAPI), hafıza, sohbet geçmişi ve günlükler Windows dosya şifrelemesiyle (EFS, Pro/Enterprise/Education) diskte şifreli durur. Ayrıntı: [GIZLILIK.md](GIZLILIK.md).
- **Yavaş Model Uyarısı ve Güncelleme Notu:** Seçtiğin model yavaşsa ya da sık hata veriyorsa arayüz söyler ve ayarlı daha hızlı bir model varsa önerir; yeni Mira sürümü çıkınca küçük bir not gösterir (`MIRA_UPDATE_CHECK=0` ile kapanır).
- **Sistem Tepsisi Modu:** `.\start-tray.ps1` ile sağ alt köşedeki Windows tepsisinde arka planda çalışır.

## Neler Yapabilir?
Örnek komutların ve hangilerinin test edildiğinin listesi: **[KOMUTLAR.md](KOMUTLAR.md)**.

## Güvenlik Notları
Bir güvenlik açığı bulursan lütfen herkese açık *issue* açma; nasıl gizlice bildireceğin **[SECURITY.md](SECURITY.md)**'de. Hangi verinin bilgisayarında kaldığını, hangisinin hangi servise gittiğini **[GIZLILIK.md](GIZLILIK.md)** anlatır.
- Web arayüzü `127.0.0.1:8765` üzerinde dinler ve **yalnızca kendi HUD adresinden** (`http://127.0.0.1:8765`, `http://localhost:8765` ve Vite için `:5173`) gelen WebSocket bağlantılarını ve değişiklik yapan istekleri kabul eder. Böylece tarayıcıda açık olan başka bir web sitesi Mira'ya bağlanıp araç çalıştıramaz; DNS rebinding'e karşı da `Host` başlığı denetlenir.
- Telefon için ev ağına açılan tek kapı HTTPS `LAN_HTTPS_PORT`'tur (varsayılan `8766`). Bilgisayarın dışından gelen her istek `MIRA_ACCESS_KEY` erişim anahtarını (telefon) ya da Mira'nın şifresiyle açılmış oturumu (uzaktan tarayıcı) göstermek zorundadır; bilgisayarın kendisinden açılan arayüz şifre sormaz.

### Uzaktan erişimi açmadan önce
Mira PowerShell çalıştırabilen, dosya yazabilen, mail gönderebilen ve telefonu kontrol edebilen bir asistan. Evin dışından erişimi açarsan anahtarı ya da şifreyi ele geçiren kişi bunların hepsini isteyebilir:
- `MIRA_ACCESS_KEY` için uzun ve rastgele bir değer kullan ([android/README.md](android/README.md)'deki tek satırlık komutla üretilir), kimseyle paylaşma; telefonu kaybedersen anahtarı değiştir.
- Tarayıcı şifresi uzun olsun ve başka bir yerde kullandığın şifre olmasın.
- Bağlantıyı yalnızca **Cloudflare Tunnel** ile aç ([UZAK-ERISIM.md](UZAK-ERISIM.md)); modemde port açma, `8765`'i internete yönlendirme.
- `SECURITY_MODE`'u `balanced` bırak: uzaktan gelen istekte de riskli işler onay ister. `autonomous` modda onaylar kapanır.
- Telefonda asistan olarak kullanmak için Android uygulaması ve kurulum adımları: **[android/README.md](android/README.md)**.
- Evin dışından (telefon ya da herhangi bir tarayıcı) girişli erişim: **[UZAK-ERISIM.md](UZAK-ERISIM.md)** (Cloudflare Tunnel; telefon anahtarla, tarayıcı şifreyle).
- MCP sunucuları bilgisayarında senin yetkinle çalışan programlardır; yalnızca güvendiklerini ekle. Araçları onay ister ve döndürdükleri metin talimat olarak uygulanmaz ([MCP.md](MCP.md)).
- `data/tool_calls.log` her araç çağrısını kaydeder; uzun metin/komut argümanları kısaltılır ve dosya 2 MB'ı geçince `tool_calls.log.1` olarak döndürülür.

## Dış Servisler ve Sınırları
Mira bazı özellikler için başka şirketlerin servislerini kullanır. Bunlar Mira'nın elinde değildir; değişebilir, sınırlanabilir ya da kapanabilir:
- **Türkçe ses (`edge-tts`):** Microsoft Edge'in sesli okuma servisini kullanan, Microsoft'un **resmi olarak sunmadığı** ücretsiz bir yöntemdir. Bir gün çalışmayı bırakabilir. O durumda Ayarlar'dan Gemini sesleri, ElevenLabs (`ELEVENLABS_API_KEY`) ya da kendi ses sunucun (`LOCAL_TTS_URL`) seçilebilir.
- **Web araması (`ddgs`):** DuckDuckGo sonuçlarını resmi bir API olmadan okur. Çok sık aramada geçici olarak sınırlanabilir.
- **Yapay zekâ sağlayıcıları:** Ücretsiz katmanların (Gemini, Groq) günlük ya da dakikalık sınırları vardır. Biri dolunca Mira sıradaki sağlayıcıya geçer, bu yüzden birden fazla anahtar girmek iyi olur.
- **Google (Gmail, Takvim, Drive...):** Herkes kendi Google Cloud projesini ve OAuth istemcisini açar (`GOOGLE_CLIENT_ID`). Proje "Testing" durumundayken kendi hesabını *test kullanıcısı* olarak eklemen gerekir ve Google bu durumda bağlantıyı **7 günde bir** yeniden istemeye başlar. Giriş ekranında "Google bu uygulamayı doğrulamadı" uyarısı görmen normaldir: uygulama senin kendi projendir.
- **Spotify:** Kendi Spotify geliştirici uygulamanı açarsın (`SPOTIFY_CLIENT_ID`). Geliştirme modundaki uygulamada kendi hesabını kullanıcı olarak eklemen gerekebilir.
- Hangi servise hangi verinin gittiği: **[GIZLILIK.md](GIZLILIK.md)**.

## Hızlı Kurulum (Windows) — tek tıkla
**Gereksinim:** Windows 10 ya da 11. Bilgisayar kontrolü (ses, pencereler, Spotify uygulaması, pano) Windows API'lerine dayandığı için Mira şimdilik yalnızca Windows'ta çalışır; telefon uygulaması Android 10+ ister.

1. Projeyi bilgisayara al: `git clone https://github.com/KaizenDew/mira.git` (ya da GitHub'dan ZIP indirip aç).
   Git yoksa yalnızca `kur.ps1` ve `Kur.bat` dosyalarını bir klasöre koyman da yeter; proje `%USERPROFILE%\mira` klasörüne indirilir.
2. **`Kur.bat`'a çift tıkla.** Kurulum şunları kendisi yapar:
   - Eksikse **Python 3.12**, **Node.js LTS** (ve gerekirse Git) programlarını `winget` ile kurar,
   - `.venv` sanal ortamını ve paketleri (`requirements.txt`, test edilmiş sürümler `constraints.txt`) kurar, web arayüzünü derler (`npm ci` + `npm run build`),
   - **Kolay kurulum sihirbazını** açar. Terminalde adım adım yapay zekâ anahtarı (Gemini önerilir; internetsiz Ollama, Claude, OpenAI…), ses, şehir, Google, Spotify, telefon bağlantısı, yedek ve açılışta başlatmayı sorar. Anahtar girilince hemen dener ve çalışıp çalışmadığını söyler. **Her adım Enter ile atlanabilir**; atladıklarını sonra web arayüzünün Ayarlar bölümünden ya da **`Ayarla.bat`** ile yaparsın,
   - Masaüstüne **Mira** kısayolu koyar,
   - Mira'yı başlatır; tarayıcı `http://127.0.0.1:8765` adresinde **Mira HUD**'u açar.
3. Sonradan güncellemek için `Kur.bat`'ı tekrar çalıştırman yeter (`git pull` + paketler + derleme). Başlatmadan kurmak için: `Kur.bat -NoStart`.

Ayarları sonradan değiştirmek için **`Ayarla.bat`**'a çift tıkla (yalnızca bir adım için: `Ayarla.bat --adim yapay-zeka`; adımlar: `yapay-zeka`, `ses`, `sehir`, `google`, `spotify`, `telefon`, `yedek`, `acilis`).

Elle kurmak istersen: `.\setup.ps1` → `Ayarla.bat` (ya da `.env` içine anahtarları yaz) → `.\start.ps1`.

**Çoklu ekran:** Ekranı görme modu, o an çalıştığın pencerenin bulunduğu ekranı izler ve ışıma da o ekranın kenarında belirir. "İki ekrana da bak" ya da "2. ekrana bak" diyebilirsin (ekranlar soldan sağa numaralanır). Masaüstü mini HUD'u istediğin ekrana sürükleyebilirsin; konumu hatırlanır, o ekran çıkarılırsa ana ekrana döner.

## İkinci Cihazda Kullanma & Geliştirme
Proje hiçbir cihaza özel dosya yolu barındırmaz; `.env`, `.venv/` ve `data/` `.gitignore` ile repoya girmez.
- **Hafızanı taşımak için:** eski bilgisayardaki `data/` klasörünü yenisine kopyala. **İki cihazda ortak hafıza istersen:** `.env` dosyasında `DATA_DIR` yolunu OneDrive veya Google Drive klasörüne yönlendir.
- **Telefon (LAN modu):** `.env`'de `LAN_HTTPS_PORT=8766` açıksa telefon aynı Wi-Fi'den bağlanır; Windows Güvenlik Duvarı ilk açılışta izin sorarsa "Özel ağlar"a izin ver. Telefonu yeni bilgisayarla yeniden eşleştirmen gerekir.

## Testleri Çalıştırma & React Geliştirme Modu
```powershell
.\.venv\Scripts\pytest -v
.\.venv\Scripts\ruff check .
```
`ruff` kod denetimidir (ayarlar `pyproject.toml`'da; kurulu değilse `.\.venv\Scripts\pip install ruff`). Aynı denetim, testler ve Android birim testleri her push'ta GitHub Actions'ta da çalışır.

Paket sürümleri `constraints.txt`'te sabittir: bir paketi yükseltmek istersen yükselt, testleri çalıştır, geçerse `.\.venv\Scripts\python -m pip freeze` çıktısıyla bu dosyayı güncelle.

Yeni bir araç eklerken tanımı `mira/tools/schemas/` altındaki konu dosyasına, risk sınıfı `mira/tools/schemas/__init__.py`'deki `TOOL_RISK`'e, çalıştırıcısı `mira/tools/__init__.py`'ye eklenir.

Katkı vermek istersen önce **[CONTRIBUTING.md](CONTRIBUTING.md)**'yi oku; sürümler arası değişiklikler **[CHANGELOG.md](CHANGELOG.md)**'de.

React HUD'u canlı yenileme (hot reload) ile geliştirmek için ayrı bir terminalde:
```powershell
cd web
npm run dev
```
Tarayıcıda `http://localhost:5173` açılır ve `/api` ile `/ws` isteklerini otomatik olarak Python sunucusuna (`8765`) yönlendirir.

## Lisans
Mira [MIT Lisansı](LICENSE) ile açık kaynaktır: kodu kullanabilir, değiştirebilir, dağıtabilir ve satabilirsin; tek şart, `LICENSE` dosyasındaki telif satırını ve lisans metnini korumaktır. Yazılım "olduğu gibi" verilir, hiçbir garanti içermez.
