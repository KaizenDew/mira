# Değişiklik Günlüğü / Changelog

Kullanıcının fark edeceği değişiklikler burada. Ayrıntı için `git log`.
*Notable user-facing changes. Mira does not have numbered PC releases yet; entries are grouped by date. The Android app version is shown in brackets.*

## Yayınlanmadı / Unreleased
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
