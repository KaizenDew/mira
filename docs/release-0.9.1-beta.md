# Mira 0.9.1-beta

İngilizce ve şifreli saklama. / English and encryption at rest.

## Güncelleme / Update
`Kur.bat`'ı yeniden çalıştır (`git pull` + paketler + derleme). Android: aşağıdaki APK'yı kur.

*English: run `Kur.bat` again to update. Install the APK below on Android.*

## Öne çıkanlar / Highlights
- İngilizce arayüz; İngilizce seçilince Mira İngilizce cevap verir, dinler ve konuşur / English UI, and with it English replies, speech recognition and voice
- API anahtarları ve jetonlar DPAPI ile, hafıza ve günlükler EFS ile diskte şifreli / Keys and tokens encrypted with DPAPI, memory and logs with EFS
- Yavaş ya da sık hata veren model için uyarı ve daha hızlı model önerisi / Hint when the model is slow or failing, with a faster suggestion
- Yeni sürüm çıkınca küçük güncelleme notu / Small notice when a new version is out
- Yeni kurulumlarda önerilen: ücretsiz Gemini ya da yerel model (Ollama) / Recommended for new installs: free Gemini or a local model (Ollama)

Tam liste / Full list: [CHANGELOG.md](../CHANGELOG.md)

## Bilinen sınırlar / Known limits
- EFS yalnızca Windows Pro/Enterprise/Education'da; Home'da hafıza şifresiz kalır. / EFS needs Windows Pro/Enterprise/Education.
- Gemini Live sesli sohbet, kurulum sihirbazı ve Android uygulaması hâlâ Türkçe. / Gemini Live voice chat, the setup wizard and the Android app are still Turkish.
- Gemini Live ile ses okuma beta; yalnızca Windows test edildi. / Gemini Live voice reading is beta; only Windows is tested.
