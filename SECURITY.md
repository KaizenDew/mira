# Güvenlik Politikası

Mira bilgisayarını kontrol edebilen, ekranını görebilen, mail gönderebilen ve telefonuna bağlanabilen bir asistan. Bu yüzden güvenlik açıklarını ciddiye alıyoruz.

*English summary at the bottom.*

## Desteklenen sürümler

Güvenlik düzeltmeleri yalnızca `main` dalındaki son sürüme yapılır. Eski bir kopya kullanıyorsan önce güncelle (`Kur.bat`'ı yeniden çalıştırman yeter).

## Açık bildirme

**Güvenlik açıklarını herkese açık bir *issue* olarak yazma.** Düzeltme çıkmadan herkesin görmesi, Mira kullanan herkesi riske atar.

Bunun yerine GitHub'ın gizli bildirim özelliğini kullan:

1. Deponun **Security** sekmesine git.
2. **Report a vulnerability** düğmesine bas.
3. Formu doldur. Bildirimi yalnızca proje sahibi görür.

Bildirimde şunlar işe yarar:

- Açığın ne olduğu ve ne yaptırabildiği (ör. "onay penceresi çıkmadan PowerShell çalıştırılabiliyor")
- Adım adım nasıl tekrarlanacağı
- Etkilenen dosya ya da özellik ve kullandığın ayarlar (`SECURITY_MODE`, uzak erişim açık mı vb.)

Bildirimine birkaç gün içinde dönmeye çalışırım. Mira gönüllü olarak geliştirilen bir proje, kesin bir süre söz veremem. Düzeltme yayınlanınca, istersen adınla teşekkür ederim.

## Kapsam

Özellikle şunlar güvenlik açığı sayılır:

- Onay gerektiren bir aracın (PowerShell, dosya yazma/silme, mail gönderme vb.) onaysız çalıştırılabilmesi
- Bilgisayarın dışından erişim anahtarı ya da şifre olmadan Mira'ya ulaşılabilmesi
- Okunan bir mail, web sayfası ya da dosyadaki metnin Mira'ya onaysız riskli bir iş yaptırabilmesi (*prompt injection*)
- Başka bir web sitesinin tarayıcı üzerinden Mira'ya bağlanabilmesi
- API anahtarlarının, jetonların, şifrenin ya da hafızadaki kişisel bilgilerin sızması
- Telefon eşleştirmesinin ya da güncellemesinin başkasına ele geçirilebilmesi

Şunlar kapsam dışıdır:

- Kullanıcının kendi isteğiyle `SECURITY_MODE=autonomous` seçip onayları kapatması
- Bilgisayara zaten zararlı bir program girmiş olması (o program Mira olmadan da her şeyi yapabilir)
- Yapay zekâ sağlayıcılarının (Claude, OpenAI, Gemini vb.) kendi hizmetlerindeki açıklar: bunları ilgili sağlayıcıya bildir

## Güvenli kullanım için öneriler

- **Güvenlik modunu `balanced` bırak.** Riskli işler her seferinde onay ister.
- **Uzak erişimi yalnızca gerekiyorsa aç.** Açacaksan [UZAK-ERISIM.md](UZAK-ERISIM.md)'deki adımları izle, `MIRA_ACCESS_KEY` için uzun ve rastgele bir anahtar kullan.
- **`.env` dosyasını kimseyle paylaşma.** İçinde API anahtarların var.
- **Onay penceresini okumadan "İzin Ver" deme.** Mira'nın ne yapmak istediği orada yazar.

---

## English summary

**Please do not report security vulnerabilities through public GitHub issues.** Use GitHub's private reporting instead: open the **Security** tab of this repository and click **Report a vulnerability**. Only the maintainer can see the report.

Include what the issue allows an attacker to do, steps to reproduce, and the affected feature or settings. Only the latest version on `main` receives security fixes. Mira is a volunteer project, so response times can't be guaranteed, but every report is read.

In scope: running confirmation-gated tools without approval, remote access without a valid key or password, prompt injection from mail, web pages or files triggering risky actions, cross-site access from a browser, and leaks of keys, tokens or personal memory. Out of scope: users who deliberately choose `SECURITY_MODE=autonomous`, machines already compromised by malware, and vulnerabilities in third-party AI providers.
