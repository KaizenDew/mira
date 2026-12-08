# Mira 0.9.0-beta

İlk açık beta. / First public beta.

## Kurulum / Install (Windows 10/11)
1. Projeyi indir: `git clone https://github.com/KaizenDew/mira.git` ya da ZIP.
2. `kur.ps1`'i çalıştır. Kurulum sihirbazı terminalde adım adım yapay zekâ anahtarını ve diğer ayarları sorar; her adım atlanabilir.
3. Sonradan ayarları değiştirmek için `Ayarla.bat`.

Android: aşağıdaki APK'yı telefona kur, uygulamada bilgisayarla eşleştir.

*English: clone or download, run `kur.ps1`, follow the terminal wizard (every step can be skipped), and use `Ayarla.bat` later to change settings. Install the APK below on Android and pair it with the PC.*

## Öne çıkanlar / Highlights
- Terminalde adım adım kurulum sihirbazı / Step-by-step terminal setup wizard
- Dışarıya veri göndermeden önce daha geniş onay koruması / Wider guard before sending data out after reading untrusted content
- Güvenli çıkış, sunucu günlüğü, çökme ekranı / Safe logout, server log, crash screen
- Kısaltma ve birimlerin doğru okunması / Abbreviations and units read correctly
- Model sunucusu önbelleği sayesinde çok daha hızlı yazılı sohbet / Much faster text chat thanks to prompt caching

Tam liste / Full list: [CHANGELOG.md](../CHANGELOG.md)

## Bilinen sınırlar / Known limits
- Beta: hata görürsen issue aç ve `data/logs/mira.log`'u ekle (anahtar içermez). / Please open an issue with `data/logs/mira.log` attached.
- Gemini Live ile ses okuma beta. / Gemini Live voice reading is beta.
- Yalnızca Windows test edildi. / Only Windows is tested.
- Veriler bilgisayarda şifresiz durur; ayrıntı: [GIZLILIK.md](../GIZLILIK.md). / Data is stored unencrypted on the PC.
