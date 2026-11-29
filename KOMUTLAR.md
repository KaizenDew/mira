# Mira'ya Neler Diyebilirsin?

Mira'ya yazarak ya da sesle (mikrofon / "Hey Mira") doğal Türkçe konuşabilirsin; komutları ezberlemene gerek yok. Aşağıdaki örnekler 2026-11-26'da test edildi.

**Test sütunu:**
- **✔** Araç bu bilgisayarda gerçekten çalıştırıldı ve doğru sonuç verdi.
- **◐** Mira'nın komutu doğru araca yönlendirdiği gerçek modelle doğrulandı, ama aracın kendisi testte çalıştırılmadı. Sebebi: ayarlarını değiştirirdi ya da ekranında bir şey açardı.

🔒 işaretli işlemler "Dengeli" güvenlik modunda önce HUD'da **İzin ver / Reddet** sorar.

## Müzik ve medya
| Örnek | Ne yapar | Test |
|---|---|---|
| "Spotify'da Mevsim Sonbahar çal" | Orijinal kaydı (ad + sanatçı) bulur ve **Spotify Web API** ile arka planda çalar: pencere öne gelmez, fare kullanılmaz; Spotify kapalıysa simge durumunda açılır. API bağlı değilse masaüstünde Çal butonuna fareye dokunmadan basar | ✔ (API ile ~5 sn, gerçek denemede doğrulandı) |
| "Şu an ne çalıyor?" | Çalan şarkıyı ve sanatçıyı söyler | ✔ |
| "Şarkıyı durdur", "Sonraki şarkıya geç" | Oynatmayı kontrol eder | ◐ |
| "YouTube'da Tarkan Kuzu Kuzu aç" | İlk videoyu bulup otomatik oynatır | ◐ |
| "Sıraya Mevsim Sonbahar'ı ekle" | Spotify çalma sırasına ekler (API bağlantısı gerekir) | ◐ |

**Spotify API bağlantısı (Premium gerekir):** developer.spotify.com'da bir uygulama oluştur, Redirect URI olarak
`http://127.0.0.1:8765/api/spotify/callback` yaz, Client ID'yi HUD'da **Ayarlar → Spotify**'a yapıştırıp **Spotify'a bağlan**'a bas.

## Bilgisayar ve ayarlar
| Örnek | Ne yapar | Test |
|---|---|---|
| "Bilgisayarımın durumu nasıl?" | CPU, RAM, disk, pil ve ağ durumu (her seferinde gerçekten ölçer) | ✔ |
| "Sistemimi tara, sorun var mı?" | Hızlı tanı ve öneriler | ✔ |
| "IP adresim ne?", "Hangi Wi-Fi'dayım?" | Ağ bilgisi | ✔ |
| "Sesi yüzde 30 yap", "Sesi kapat" | Ana ses | ◐ |
| "Spotify'ın sesini biraz kıs" | Tek bir uygulamanın sesi | ◐ |
| "Parlaklığı 60 yap" | Ekran parlaklığı | ◐ |
| "Bilgisayarı kilitle" 🔒 | Kilitle / uyut / kapat / yeniden başlat | ◐ |
| "DNS önbelleğini temizle" 🔒 | DNS, geçici dosyalar, Explorer, ses hizmeti onarımları. **Bu bilgisayarda yönetici yetkisi istiyor**; Mira bunu açıkça söyler | ✔ |

## Uygulamalar ve pencereler
| Örnek | Ne yapar | Test |
|---|---|---|
| "Not Defteri'ni aç", "VS Code'u aç" | Uygulamayı adıyla açar | ◐ |
| "VS Code ile Chrome'u yan yana koy" | Ekranı ikiye böler (açık değilse açar) | ◐ |
| "Spotify'ı sağa yasla", "Chrome'u büyüt" | Pencere düzenleme | ◐ |
| "Hangi pencereler açık?" | Açık pencereleri listeler | ✔ |
| "Tüm pencereleri küçült" | Masaüstünü gösterir | ◐ |
| "Kodlama profilini başlat" | Kayıtlı profildeki tüm uygulamaları açar | ◐ |
| "Oyun diye profil oluştur: Discord, Steam" | Profil kaydeder | ✔ |

## Ekran, web ve dosyalar
| Örnek | Ne yapar | Test |
|---|---|---|
| "Ekranıma bak, bu hata ne?" | Ekran görüntüsünü yapay zekâyla yorumlar (~6 sn) | ✔ |
| "Chrome'da İstanbul hava durumunu arat" | Tarayıcıda gerçek sekme açar | ◐ |
| "Dolar kuru şu an ne kadar?" | Arka planda web'den bilgi bulur | ✔ |
| "Bu sayfayı özetle: <link>" | Sayfayı okuyup özetler | ✔ |
| "Bilgisayarımda rapor adında dosya ara" | Masaüstü/Belgeler/İndirilenler'de arar | ✔ |
| "Şu PDF'i özetle: <yol>" | Metin, kod ve PDF okur | ✔ |
| "İndirilenler'de eski dosyalar var mı?" | Analiz eder, hiçbir şeyi değiştirmez | ✔ |
| "İndirilenler'i düzenle" 🔒 | Türe göre klasörler / eski dosyaları arşivler | ◐ |
| "Belgeler klasörünü yedekle" 🔒 | Zaman damgalı ZIP yedeği | ✔ |
| "Panodaki metni özetle", "Bunu panoya kopyala" | Pano okuma/yazma (Türkçe karakterler dahil) | ✔ |

## Hafıza, notlar ve hatırlatıcılar
| Örnek | Ne yapar | Test |
|---|---|---|
| "10 dakika sonra su içmemi hatırlat" | Hatırlatıcı (zamanı gelince sesli söyler) | ✔ |
| "Yarın 9'da toplantıyı hatırlat" | Tarih-saatli hatırlatıcı | ✔ |
| "Not al: yarın toplantı saat 3'te", "Notlarımı göster" | Notlar | ✔ |
| "Benim adım Taha, bunu unutma" | Kalıcı hafıza (sonraki sohbetlerde hatırlar) | ✔ |
| "Günaydın, bugünkü özetimi ver" | Saat, hava, hatırlatmalar, notlar | ✔ |
| "Geçen hafta tatil hakkında ne konuşmuştuk?" | Eski sohbet özetlerinde ve mesajlarda arar | birim testi |
| "Konuşmalarımızı unut" | Sohbet geçmişini ve özetleri siler (onay ister) | birim testi |
| "Hafızamı şimdi yedekle" | Hemen yedek alır (günlük yedek zaten kendiliğinden) | birim testi |

## Mail
| Örnek | Ne yapar | Test |
|---|---|---|
| "Okunmamış maillerim var mı?", "Ali'nin son mailini özetle" | Gmail'de arar ve okur | ✔ |
| "Ali'ye yarınki toplantıyı soran bir mail taslağı hazırla" | Taslak oluşturur, göndermez | birim testi |
| "Ayşe'ye 'yarın 10'da görüşelim' diye mail gönder" | Gönderir; önce onay penceresi açılır (otonom modda da) | birim testi |
| "Faturadaki son maile 'ödedim' diye yanıt ver" | Aynı zincire yanıt gönderir (onaylı) | birim testi |

Mail yazmak için Google'a bir kez yeniden bağlan: `http://127.0.0.1:8765/api/google/login` (yeni "Gmail'de taslak oluşturma ve gönderme" iznini işaretle).

## Beceriler (Mira'ya yeni şeyler öğretmek)
| Örnek | Ne yapar | Test |
|---|---|---|
| "Film zamanı dediğimde sesi %60 yap, parlaklığı %30'a indir" | Beceriyi kaydeder; o an adımları çalıştırmaz | ✔ |
| "Film zamanı" | Öğrettiğin adımları uygular | ✔ |
| "Bidahakine bir şarkı aç dediğimde Spotify'dan lofi çal" | Sık söylediğin bir söze kendi anlamını verir | ✔ |
| "Neler öğrendin?" | Becerileri listeler | ✔ |
| "Film zamanı becerisini unut" | Beceriyi siler | ✔ |

Aynı sözü yeniden öğretirsen güncellenir. Beceriler sol paneldeki **Beceriler** listesinde görünür (tıklayınca çalışır, **+** ile elle de eklenir). Becerinin adı da tetikleyicidir: "Günaydın" dersen Günaydın becerisi çalışır.

## Klavye ve otomasyon
| Örnek | Ne yapar | Test |
|---|---|---|
| "Not Defteri'ne şunu yaz: …" 🔒 | Ghost Type R: odaktaki pencereye gerçekten yazar | ◐ |
| "F5'e bas", "Alt+Tab yap" | Klavye kısayolu gönderir | ◐ |
| "PowerShell'de şunu çalıştır: …" 🔒 | Komut çalıştırır | ✔ |

## Yeni: kendi tarayıcısı, cihaz devri, ekranı izleme ve hafıza
| Örnek | Ne yapar | Test |
|---|---|---|
| "Bana 1500 TL altı kablosuz kulaklık bul ve aç" | Kendi görünmez tarayıcısıyla arar, sayfaları açıp okur, gerekirse bağlantılara tıklar; en uygun sayfayı **senin ekranında** açar ve neden onu seçtiğini söyler. Satın alma / giriş yapmaz | ◐ (birim testi) |
| "Bunu telefona aktar", "Telefondan devam edeyim" | Çalan Spotify'ı, son açılan sayfayı ve kaldığınız yeri diğer cihaza geçirir | ◐ (birim testi) |
| "Müziği bilgisayara geçir" | Spotify çalmasını bilgisayara aktarır | ◐ |
| "Ekranımı izle, kodda hata görürsen söyle" | Ekrana göz kulak olur (en fazla 60 dk), önemli bir şey görünce kendiliğinden konuşur | ◐ (birim testi) |
| "İzlemeyi bırak" | Ekran izlemeyi durdurur | ◐ |
| "Şunu hatırla: annemin doğum günü 12 Mart" | Uzun süreli hafızaya yazar; konuşmalardan da kendisi öğrenir | ✔ (birim testi) |
| "Benim hakkımda ne biliyorsun?" | Hafızasındaki anıları söyler; Ayarlar → Hafıza'dan silebilir/sabitleyebilirsin | ✔ (birim testi) |

**Kendiliğinden haber verme:** takvimde etkinlik yaklaşınca, önemli mail gelince, pil azalınca ya da disk dolunca sorulmadan söyler; sabah ilk açılışta selam verir. Ayarlar → Kendiliğinden haber ver (sessiz saatler varsayılan 23-08).

**Yapay zekâ sağlayıcıları:** Ayarlar → Yapay zekâ bölümünden Claude, OpenAI, Gemini, NVIDIA, Groq, OpenRouter, DeepSeek, Mistral, xAI, Ollama (internetsiz) ya da OpenAI uyumlu herhangi bir adres eklenebilir. Biri hata verirse sıradakine geçilir; kod ve ekranı görme işleri ayrı sağlayıcıya yönlendirilebilir.

**Yedek:** kurulumda ya da Ayarlar → Yedek'ten *bu bilgisayar*, *bulut* (OneDrive / Google Drive / Dropbox klasörü ya da doğrudan Google Drive) veya *ikisi birden*.

## Testleri kendin çalıştırmak
```powershell
.\.venv\Scripts\pytest -q                       # birim testleri (30)
.\.venv\Scripts\python tests\smoke_tools.py     # araçları bu bilgisayarda dener (ayarlarına dokunmaz)
.\.venv\Scripts\python tests\eval_commands.py   # 32 Türkçe komutun doğru araca gidip gitmediğini ölçer
```
