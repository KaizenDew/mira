# MIRA — Jarvis Tarzı Kişisel AI Asistan

**NVIDIA Nemotron 3 Ultra** (`nvidia/nemotron-3-ultra-550b-a55b`) ile çalışan, seni duyabilen, Türkçe konuşabilen, bilgisayarını kontrol eden ve ekranını görebilen kişisel masaüstü asistanı.

## Özellikler
- **Sesli & Yazılı Etkileşim:** Tarayıcı mikrofonuyla konuş (istersen *"Hey Mira"* sürekli dinleme moduyla), Mira Türkçe doğal sesle (`edge-tts`) cevap versin.
- **Sistem & Uygulama Kontrolü:** Uygulama açma, ses seviyesi, ekran parlaklığı, canlı CPU/RAM/pil durumu.
- **Dengeli Güvenlik:** Güvenli işlemler (uygulama açma, sistem bilgisi, web araması) otomatik çalışır; riskli işlemler (PowerShell komutu, uygulama kapatma, uyku/kilit, not silme) HUD ekranında **İzin Ver / Reddet** onayı ister.
- **Ekranı Görme:** *"Ekranıma bak, bu hata ne?"* dediğinde ekran görüntüsü alıp görsel modelle yorumlar.
- **Hafıza & Rutinler:** SQLite tabanlı notlar, zamanlı hatırlatıcılar, kalıcı hafıza ve *"Günaydın"* özeti.
- **Web & Medya:** Web araması, link/haber özetleme, YouTube'da müzik/video açma.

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

## Testleri Çalıştırma
```powershell
.\.venv\Scripts\pytest -v
```
