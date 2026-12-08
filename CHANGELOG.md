# Değişiklik Günlüğü / Changelog

Kullanıcının fark edeceği değişiklikler burada. Ayrıntı için `git log`.
*Notable user-facing changes. From 0.9.0-beta on, the PC, web and Android apps share one version number. Older entries are grouped by date, with the old Android app version in brackets.*

## 0.9.1-beta — 2026-12-08

**İngilizce**
- Web arayüzü İngilizce de kullanılabiliyor: Ayarlar'ın en üstündeki **Dil / Language** seçeneğinden Türkçe ya da English seçilir, seçim tarayıcıda saklanır. Varsayılan Türkçe. *The web UI is now also available in English (Settings → Dil / Language).*
- Arayüz İngilizceyken Mira da İngilizce cevap verir, sesli komutu İngilizce dinler ve Emel/Ahmet yerine çok dilli bir sesle okur (Gemini sesleri zaten çok dilli). *With the English UI, Mira replies, listens and speaks in English.*

**Güvenlik**
- API anahtarları, erişim anahtarı, tünel jetonu ve Google/Spotify jetonları diskte Windows'un kullanıcı şifrelemesiyle (DPAPI) saklanıyor; eski düz `.env` ilk açılışta kendiliğinden şifrelenir (`MIRA_ENCRYPT_SECRETS=0` ile kapanır).
- Hafıza, sohbet geçmişi ve günlükler (`data/`) Windows dosya şifrelemesiyle (EFS) korunuyor; arama ve yedekleme aynen çalışır. Windows Pro/Enterprise/Education gerekir, Home'da şifresiz kalır (`MIRA_ENCRYPT_DATA=0` ile kapanır).

**Kullanım**
- Seçtiğin yapay zekâ modeli yavaşsa (son cevaplarda ilk kelime 15 sn'den geç geliyorsa) ya da sık sık başarısız oluyorsa arayüz bunu söyler; ayarlı başka bir model belirgin şekilde hızlıysa onu önerir.
- Mira'nın yeni sürümü çıkınca arayüzde ve Ayarlar'ın altında küçük bir not çıkar (GitHub'a 12 saatte bir yalnızca sürüm numarası sorulur; `MIRA_UPDATE_CHECK=0` ile kapanır). Güncellemek için `Kur.bat`'ı yeniden çalıştırman yeter.
- Yeni kurulumlarda önerilen yapay zekâ ücretsiz Gemini anahtarı ya da internetsiz yerel model (Ollama). Ana sağlayıcı seçilmemişse Gemini kullanılır.

## 0.9.0-beta — 2026-12-08
İlk açık beta. Bilgisayar, web arayüzü ve Android uygulaması artık aynı sürüm numarasını kullanıyor (Android'deki eski 1.8.x numarası yerine 0.9.0-beta; telefon güncellemeyi yine silmeden üzerine kurar).

**Kurulum**
- Terminalde adım adım kurulum sihirbazı: önce yapay zekâ anahtarı (gerekirse anında denenir), sonra ses, şehir, Google, Spotify, telefon, yedek ve Windows açılışı. Her adım atlanabilir. Sonradan `Ayarla.bat` ile yeniden açılır.
- Yapay zekâ anahtarı yoksa arayüz bunu açıkça söyler ve Ayarlar'daki doğru bölüme götürür. Anahtar denemesi başarısız olursa nedeni anlaşılır bir dille gösterilir.
- `setup.ps1` Python 3.12 ve üstünü arar, Türkçe karakterler bozulmuyor.

**Güvenlik ve sağlamlık**
- Arama sonuçları, takvim, Drive, YouTube, pano, yerel dosyalar ve ekran içeriği de "güvenilmez metin" sayılır: bunları okuduktan sonra Mira dışarıya veri göndermeden önce sorar.
- Çıkış yapınca oturum çerezi sunucuda da geçersiz olur; Cloudflare başlığı yalnızca tünelden gelirse dikkate alınır.
- `start.ps1` artık üretim modunda başlar (`-Dev` ile yeniden yükleme) ve yalnızca bu klasördeki Mira'yı kapatır.
- Sunucu günlüğü `data/logs/mira.log` (dönüşümlü, en çok ~3 MB); konuşulan metin günlüğe yazılmaz. Arayüz çökerse yeniden yükleme ekranı çıkar ve hata günlüğe düşer.

**Konuşma ve ses**
- Kısaltmalar ve birimler doğru okunuyor: Prof., Dr., Mah., Sok., km/sa, °C, TL, ₺, $, € ve marka adları.
- Gemini ses kotası bittiğinde seçili ses Live modeliyle okunur (beta; `MIRA_LIVE_TTS=0` ile kapanır). Yedek ses çalınca bildirilir.
- Mira dinlerken ya da konuşurken müzik kısılır.
- "Hey Mira" benzer adlara (kira, lira, nida, Miraç…) uyanmıyor; canlı sohbet arka plandaki konuşmalar yüzünden açık kalmıyor.
- Spotify şarkıyı kullanıcının kendi sözlerinden bulur; ses aç/kıs tek adımda çalışır.

**Hız ve sağlayıcılar**
- Sistem istemi sabit kaldığı için yerel ve uzak model sunucuları önbelleği kullanabiliyor (ölçümde yanıtlar 22–47 sn'den 3–5 sn'ye indi).
- Qwen şablonlu llama.cpp/Ollama sunucularında yazılı sohbet artık HTTP 500 vermiyor; takılan sağlayıcıdan 40 sn sonra yedeğe geçiliyor.
- Takılan ya da hata veren sağlayıcı 10 dakika sona alınır: sonraki mesajlar onu beklemeden (40 sn'ye kadar) doğrudan çalışan yedekle başlar.
- Arayüz dosyaları sıkıştırılarak gider (JS 323 KB → 101 KB) ve tarayıcı önbelleğinde kalır: telefondan açılış daha hızlı.
- NVIDIA için Kimi K3.1 Pro önerisi.

**Arayüz**
- Telefonda ilk ekran sığıyor; daha okunur soluk metin rengi; ince kaydırma çubukları.

**Eklentiler, MCP ve belgeler**
- Eklentiler ve MCP sağlamlaştırıldı: donan, `async` içinde kilitleyen ya da `sys.exit()` çağıran eklentiler Mira'yı kilitleyemez; modelden gelen değerler doğru türe çevrilir; Türkçe adlar ve yükleme hataları anlaşılır. Çöken MCP sunucuları kendiliğinden yeniden başlar.
- Eklentiler: `eklentiler/` klasörüne bırakılan Python dosyaları Mira'ya yeni araç ekler; Ayarlar'da **Eklentiler** bölümü ve örnek Minecraft eklentisi var. Rehber: [eklentiler/README.md](eklentiler/README.md).
- MCP desteği: `data/mcp.json`'a eklenen MCP sunucularının araçları Mira'da kullanılabilir. Araçlar varsayılan olarak onay ister; onaysız çalışacaklar `autoApprove` ile seçilebilir. Ayarlar'da **Bağlantılar (MCP)** bölümü var. Rehber: [MCP.md](MCP.md).
- İngilizce README, katkı rehberi, issue ve PR şablonları eklendi; README'deki güvenlik bölümü uzaktan erişim için genişletildi.

## 2026-11-30 [Android 1.8]
- Web araması yeniden sonuç veriyor: arama motorları sırayla denenir.
- Aynı araç aynı istekte aynı ayarlarla iki kez çalışmıyor (medya tuşları gibi tekrarlanabilen araçlar hariç).
- Telefon tarayıcısında yazı kutusu artık ekranın altında kesilmiyor.
- "Hey Mira" arka planda konuşma varken daha iyi yakalanıyor (bilgisayar ve telefon); yanlış uyanma artmadı.
- Telefonu Google Asistan gibi kontrol etme: ses, zil, Rahatsız Etmeyin, parlaklık, ekran kapanma süresi, fener, alarm, kamera, telefonu bul.
- Dinleme bildirimi gizlenebiliyor, video ya da sohbet sesinde yanlış uyanma azaldı, bilgisayarda ses ayarı düzeldi.
- Mira'nın yapmadığı bir işi "yaptım" demesi engellendi.
- Windows açılışında otomatik başlatma artık sorarak açılıyor.
- Spotify'da Türkçe şarkı adları bozulmuyor.
- MIT lisansı ve güvenlik açığı bildirme politikası (SECURITY.md).
- Geliştirici: paket sürümleri `constraints.txt`'te sabit, ruff denetimi, Android birim testleri CI'da.

## 2026-11-29
- Birçok yapay zekâ sağlayıcısı (Claude, OpenAI, Gemini, Groq, OpenRouter, DeepSeek, Mistral, xAI, Ollama…) ve aralarında otomatik geçiş.
- Gelişmiş hafıza, kendiliğinden haber verme, Mira'nın kendi tarayıcısı, görsel yorumlama.

## 2026-11-27
- Android uygulaması: çevrimdışı "Hey Mira", Google entegrasyonları, numarayla arama ve geri arama.
- Sohbette öğretilen beceriler, alkışla uyandırma, daha güvenli onaylar.
- "Hey Mira"yı tekrar etmeden canlı sohbet (Gemini Live), ekranı canlı görme, tek tıkla kurulum.
- Cloudflare Tunnel ile evin dışından erişim; tarayıcıdan şifreyle giriş; telefonu internet üzerinden eşleştirme.
- Bilgisayarda tarayıcı sekmesi olmadan konuşma.

## 2026-11-26
- Spotify Web API ile arka planda çalma, masaüstü mini HUD, "Hey Mira"nın arka planda dinlemesi.

## 2026-11-25
- İlk sürüm: sesli ve yazılı asistan, sistem ve uygulama kontrolü, dosya/PDF/pano araçları, rutinler, React HUD, Spotify ve YouTube, çalışma profilleri, pencere yönetimi.
