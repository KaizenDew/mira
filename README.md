# MIRA — Jarvis Tarzı Kişisel AI Asistan

**NVIDIA Nemotron 3 Ultra** (`nvidia/nemotron-3-ultra-550b-a55b`) ile çalışan, seni duyabilen, Türkçe konuşabilen, bilgisayarını kontrol eden ve ekranını görebilen kişisel masaüstü asistanı.

## Özellikler
- **Sesli & Yazılı Etkileşim:** Tarayıcı mikrofonuyla konuş (istersen *"Hey Mira"* sürekli dinleme moduyla), Mira **cümle cümle canlı Türkçe sesle** (`edge-tts`, Emel/Ahmet seçilebilir) cevap versin. `Esc` veya **Sustur** butonuyla anında susturabilirsin.
- **Canlı Sohbet:** Bir kez *"Hey Mira"* de, sonra her seferinde adını söylemeden konuş; Mira konuşurken araya girersen susar. *"Görüşürüz"* deyince ya da sessiz kalınca biter. Gemini anahtarı varsa sohbet **Gemini Live** ile çok daha hızlı ve doğal olur (ücretsiz kota); kota bitince ücretsiz sese kendiliğinden döner. Şimdilik bilgisayardaki arayüzde çalışır.
- **Sistem & Uygulama Kontrolü:** Uygulama açma, ses seviyesi, ekran parlaklığı, canlı CPU/RAM/pil durumu.
- **Dosya, PDF & Pano Araçları:** Bilgisayarda dosya arama, metin/kod/PDF okuma ve özetleme, Windows panosunu (`Ctrl+C`) okuyup özetleme veya panoya kopyalama.
- **Dengeli Güvenlik:** Güvenli işlemler otomatik çalışır; riskli işlemler (PowerShell komutu, dosya yazma, uygulama kapatma, uyku/kilit, not ve beceri silme, pencere kapatan ya da kilitleyen klavye kısayolları) HUD ekranında **İzin Ver / Reddet** onayı ister.
- **Ekranı Görme:** *"Ekranıma bak, bu hata ne?"* dediğinde ekran görüntüsü alıp görsel modelle yorumlar.
- **Hafıza:** SQLite tabanlı notlar, zamanlı hatırlatıcılar ve kalıcı hafıza.
- **Beceriler:** Sohbette *"Film zamanı dediğimde sesi %60 yap"* diyerek öğretirsin; sözü söylediğinde adımlar uygulanır. Sol panelden tek tıkla da çalışır (*Günaydın*, *Çalışma Modu*, *Sistem Kontrolü* ve öğrettiklerin).
- **Alkışla Uyandırma:** Ayarlar'dan açınca iki kez alkışlamak "Hey Mira" yerine geçer; ses yalnızca tarayıcıda ölçülür (HUD sekmesi açık kalmalı).
- **Web & Medya:** Web araması, link/haber özetleme, YouTube'da müzik/video açma.
- **Sistem Tepsisi Modu:** `.\start-tray.ps1` ile sağ alt köşedeki Windows tepsisinde arka planda çalışır.

## Neler Yapabilir?
Örnek komutların ve hangilerinin test edildiğinin listesi: **[KOMUTLAR.md](KOMUTLAR.md)**.

## Güvenlik Notları
- Mira yalnızca `127.0.0.1` üzerinde dinler ve **yalnızca kendi HUD adresinden** (`http://127.0.0.1:8765`, `http://localhost:8765` ve Vite için `:5173`) gelen WebSocket bağlantılarını ve değişiklik yapan istekleri kabul eder. Böylece tarayıcıda açık olan başka bir web sitesi Mira'ya bağlanıp araç çalıştıramaz; DNS rebinding'e karşı da `Host` başlığı denetlenir.
- Bilgisayarın dışından gelen her istek `MIRA_ACCESS_KEY` erişim anahtarını göstermek zorundadır. Web arayüzü bu yüzden yalnızca bilgisayarın kendisinden açılır.
- Telefonda asistan olarak kullanmak için Android uygulaması ve kurulum adımları: **[android/README.md](android/README.md)**.
- `data/tool_calls.log` her araç çağrısını kaydeder; uzun metin/komut argümanları kısaltılır ve dosya 2 MB'ı geçince `tool_calls.log.1` olarak döndürülür.

## Hızlı Kurulum (Windows)
1. [build.nvidia.com](https://build.nvidia.com) üzerinden ücretsiz bir `NVIDIA_API_KEY` al.
2. Proje klasöründe PowerShell aç ve çalıştır:
   ```powershell
   .\setup.ps1
   ```
3. Oluşan `.env` dosyasına API anahtarını yaz:
   ```env
   NVIDIA_API_KEY=nvapi-...
   ```
4. Mira'yı başlat:
   ```powershell
   .\start.ps1
   ```
   Tarayıcı otomatik olarak `http://127.0.0.1:8765` adresinde **Mira HUD** arayüzünü açar.

## İkinci Cihazda Kullanma & Geliştirme
Proje hiçbir cihaza özel dosya yolu barındırmaz:
1. Projeyi özel bir GitHub reposuna gönder (`.env`, `.venv/` ve `data/` otomatik olarak `.gitignore` ile hariç tutulur).
2. Diğer Windows bilgisayarında:
   ```powershell
   git clone <repo-url>
   cd mira
   .\setup.ps1
   # .env içine NVIDIA_API_KEY değerini gir
   .\start.ps1
   ```
3. **İki cihazda ortak hafıza istersen:** `.env` dosyasında `DATA_DIR` yolunu OneDrive veya Google Drive klasörüne yönlendir.

## Testleri Çalıştırma & React Geliştirme Modu
```powershell
.\.venv\Scripts\pytest -v
```
React HUD'u canlı yenileme (hot reload) ile geliştirmek için ayrı bir terminalde:
```powershell
cd web
npm run dev
```
Tarayıcıda `http://localhost:5173` açılır ve `/api` ile `/ws` isteklerini otomatik olarak Python sunucusuna (`8765`) yönlendirir.
