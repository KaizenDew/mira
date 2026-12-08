# Mira Android asistanı

Telefonda varsayılan dijital asistan olarak çalışan Mira. Asistan tuşuna basınca alttan bir panel
açılır: konuşursun, bilgisayardaki Mira cevaplar, cevap seslendirilir. Riskli işlemlerde onay sorar.

**Öne çıkanlar**
- **"Hey Mira":** Telefona dokunmadan seslen; ekran kapalı ya da kilitliyken bile panel açılır ve seni
  dinler. Uyandırma kelimesi tamamen telefonda, internetsiz algılanır; ses hiçbir yere gönderilmez.
  Sessizlikte tanıyıcı çalışmaz, pil dostudur.
- **Canlı sohbet (1.5+):** Bilgisayarda Gemini anahtarı varsa "Hey Mira" ya da mikrofon düğmesi Gemini
  Live sohbetini açar: adını tekrar söylemeden konuşursun, Mira konuşurken araya girebilirsin.
  "Görüşürüz" deyince ya da 45 saniye sessiz kalınca kapanır. Ses bilgisayar üzerinden gider; anahtar
  bilgisayarda kalır. Kota dolarsa kendiliğinden normal sese döner. Ayarlar → Ses → Canlı sohbet ile kapatılır.
- **Kilit ekranında:** Kilidi açmadan soru sorabilirsin. Panel yalnızca o anki soru-cevabı gösterir;
  riskli bir işlemi onaylamak ve uygulamayı açmak kilidi açmayı ister.
- **Bütün entegrasyonlar:** Spotify, Google Takvim/Görevler, Gmail, YouTube, Drive, Kişiler, Health ve
  bilgisayar kontrolü telefondan sesle çalışır (bilgisayardaki Mira'nın araçlarını kullanır).
- **QR ile eşleştirme:** Adres, anahtar ve sertifika parmak izi tek kodla gelir; elle bir şey yazmazsın.
- **Kendi kendini onaran bağlantı:** Bilgisayarın IP'si değişirse uygulama ağda aynı sertifikayı
  taşıyan bilgisayarı bulur ve yeni adrese geçer.
- **Telefonda anında:** Alarm, zamanlayıcı, fener, pil, telefondaki uygulamayı açma, yol tarifi ve kişi
  arama bilgisayara gitmeden çalışır.
- **Boşluksuz ses:** Cümle cümle gelen ses tek oynatma listesinde çalar; diğer uygulamaların sesi kısılır.
- **Canlı küre:** Dinlerken senin sesine, konuşurken kendi sesine tepki verir.
- **Hızlı ayarlar kutucuğu** ve bilgisayardaki web arayüzüyle ortak sohbet geçmişi.

Mira'nın beyni ve araçları bilgisayarda çalışır; bilgisayar açık ve aynı Wi-Fi'da olmalı. Telefonda
anında çalışan komutlar ve "Hey Mira" algılaması bilgisayar kapalıyken de çalışır.

## 1. Bilgisayar

`.env` dosyasında şu iki satır olmalı:

```env
MIRA_ACCESS_KEY=...
LAN_HTTPS_PORT=8766
```

Anahtarı üretmek için:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print('MIRA_ACCESS_KEY=' + secrets.token_urlsafe(24))"
```

Mira'yı `.\start.ps1` ile başlat. Pencerede telefon adresi ve sertifika parmak izi yazar.
Eşleştirme QR kodu için bilgisayarda tarayıcıda `http://127.0.0.1:8765/pair` adresini aç.
Bu sayfa erişim anahtarını içerir ve yalnızca bilgisayarın kendisinden açılır.

`HOST` değerini `127.0.0.1` olarak bırak. Telefon için ayrı bir HTTPS dinleyici açılır; yerel olmayan
her istek anahtar ister. Windows güvenlik duvarı açıksa 8766 portuna yerel ağdan izin vermek gerekir.

## 2. Derleme

JDK 17, Android SDK (platform 35, build-tools 34) ve Gradle 8.11.1 gerekir. Araçlar
`%LOCALAPPDATA%\Programs\mira-build-tools` ve `%LOCALAPPDATA%\Android\Sdk` altındaysa proje klasöründe:

```powershell
.\android\build.ps1
```

Android SDK başka bir klasördeyse önce `$env:ANDROID_HOME = "<SDK klasörü>"` yaz.

İlk derlemede "Hey Mira" ses modeli ([Vosk](https://alphacephei.com/vosk/models) `vosk-model-small-en-us-0.15`,
~40 MB) bir kere indirilip `android\app\src\main\assets\vosk-model` klasörüne konur ve APK'ya gömülür.
Betik birim testlerini çalıştırır ve optimize (R8) sürümü üretir:
`android\app\build\outputs\apk\release\app-release.apk`.

APK sabit bir anahtarla imzalanır: ilk derlemede bilgisayarın hata ayıklama anahtarı
`android\signing\mira.keystore` dosyasına kopyalanır ve sonraki bütün derlemeler onu kullanır.
Her derleme otomatik olarak daha büyük bir sürüm kodu alır. Bu iki şey sayesinde yeni sürüm
telefondakinin üzerine, silmeden ve veriler korunarak kurulur. **`mira.keystore` dosyasını sakla**
(Git'e girmez): kaybolursa telefondaki uygulamayı bir kere silip kurman gerekir.

### Güncelleme

Telefon Mira'ya bağlanınca bilgisayarda daha yeni bir derleme var mı diye bakar
(`/api/app/latest`). Varsa ana ekranda **Mira 1.x hazır · Güncelle** şeridi çıkar; dokununca APK
indirilir, SHA-256 özeti doğrulanır ve Android'in kurucusu açılır. İlk seferde Android "bu
kaynaktan yüklemeye izin ver" ister; izni verip geri dönünce kurulum kendiliğinden devam eder.
Ayarlar > Uygulama'dan elle de denetlenebilir. Yani yeni sürüm için yalnızca bilgisayarda
`.\android\build.ps1` çalıştırman yeterli.

### GitHub için yayın APK'sı (yalnızca proje sahibi)

GitHub Releases'a konan hazır APK, bilgisayarın hata ayıklama anahtarıyla değil, şifreli ayrı bir
**yayın anahtarıyla** imzalanır. Kendi derlediğin APK'lar bundan etkilenmez: normal
`.\android\build.ps1` her zaman `mira.keystore` ile imzalar.

**1. Anahtarı bir kez oluştur.** Proje klasöründe çalıştır. Komut şifreyi iki kez sorar: şifreyi
sen belirle, en az 12 karakter olsun (yazarken ekranda görünmez).

```powershell
& "$((Get-ChildItem "$env:LOCALAPPDATA\Programs\mira-build-tools\jdk" -Directory -Filter "jdk-17*" | Select-Object -First 1).FullName)\bin\keytool.exe" -genkeypair -v -keystore android\signing\release.keystore -alias mira -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=KaizenDew, O=Mira"
```

**2. Anahtarı ve şifresini iki ayrı yerde yedekle** (ör. USB bellek ve şifre yöneticisi).
`android\signing\` Git'e girmez. Bu anahtar kaybolursa GitHub'dan kuran herkes uygulamayı silip
yeniden kurmak zorunda kalır; çalınırsa başkası "Mira güncellemesi" diye sahte APK imzalayabilir.

**3. Yayın APK'sını derle.** Şifre sorulur, yalnızca bu derleme sırasında bellekte durur.

```powershell
.\android\build.ps1 -Release
```

Sonuç `android\dist\Mira-<sürüm>.apk` ve yanında `.sha256` özet dosyasıdır; ikisini de GitHub
Release'e yükle. APK bilgisayarın telefona sunduğu güncelleme klasöründen taşınır, çünkü farklı
imzalı olduğu için telefonun onu kurması reddedilirdi. Kendi telefonuna yeniden güncelleme sunmak
için ardından bir kez normal `.\android\build.ps1` çalıştır.

## 3. Telefonda

1. APK'yı kur ve Mira'yı aç.
2. **QR kodu tara** ile bilgisayardaki kodu okut. Telefonun kendi kamerasıyla okutmak da Mira'yı açar.
3. Mikrofon iznini ver.
4. **Asistan ayarlarını aç** ile varsayılan dijital asistan olarak Mira'yı seç.

Ayarlar'dan sesli cevabı ve sesi değiştirebilir, kişi araması için izin verebilir, hızlı ayarlar
kutucuğunu ekleyebilirsin.

### "Hey Mira"yı açma

Ayarlar > **Hey Mira** > **"Hey Mira" ile uyandır**. Mikrofon ve bildirim iznini ver. Sonra aynı yerde:

- **Panel anında açılsın → İzin ver** ("Diğer uygulamaların üzerinde göster"). Bu izin olmadan Mira
  ekran açıkken paneli açamaz; yine de dinler, bilgisayara sorar, cevabı seslendirir ve bildirimde gösterir.
- **Arka planda kesintisiz → Kısıtlamayı kaldır.** Xiaomi, Samsung gibi telefonlarda pil tasarrufu
  dinlemeyi kesebilir; ayrıca telefonun ayarlarında Mira için "otomatik başlatma"yı aç.
- **Kilitliyken ekranı açsın → İzin ver** (Android 14 ve üstü).

Dinlerken bildirim çubuğunda küçük bir "Hey Mira dinleniyor" bildirimi durur (Android bunu zorunlu
tutar); oradaki **Kapat** ile durdurabilirsin. Mira konuşurken ya da sen konuşurken uyandırma
kelimesi beklenmez, böylece kendi sesiyle tetiklenmez.

**Nasıl test edildi:** Algılama, Mira'nın Türkçe sesleriyle (Emel, Ahmet; üç hızda) bilgisayarda
denendi: "Hey Mira" içeren 24 cümlenin hepsi yakalandı; "Hemen gel buraya", "Bir miras kaldı",
"Hey bakar mısın", "Hey Siri" gibi 60 benzer cümlede yanlış tetiklenme olmadı. Telefonun ses kapısıyla
aynı mantık, uzaktan konuşma ve oda gürültüsüyle de 24/24 verdi. Çok benzer isimler ("hey Melis")
nadiren tetikleyebilir.

Telefon yeniden başladıktan sonra Android bazı sürümlerde mikrofonu arka planda açtırmaz; o durumda
"Hey Mira bekliyor" bildirimine bir kez dokunman yeter.
