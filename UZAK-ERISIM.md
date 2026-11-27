# Mira'ya evin dışından erişim

Mira, bilgisayarını kontrol edebildiği için internete **girişsiz açılmaz**. Bağlantı **Cloudflare Tunnel**
ile kurulur: bilgisayar Cloudflare'e kendisi bağlanır, modemde port açmak gerekmez, ev IP adresin görünmez.
İçeri girmek için:

| Nereden | Nasıl girilir |
|---|---|
| Evde, Android telefon | Wi-Fi üzerinden doğrudan bilgisayara (eskisi gibi) |
| Dışarıda, Android telefon | Uygulama kendiliğinden `https://mira.alanadin.com` adresine geçer; Mira'nın **erişim anahtarıyla** girer (QR koddan gelir) |
| Başka bir telefon, tablet, bilgisayar (iPhone dahil) | Tarayıcıda `https://mira.alanadin.com` → Mira'nın **şifresi** |

Güvenlik:
- Tünelden gelen her istek internetten gelmiş sayılır (Cloudflare'in eklediği başlıklardan anlaşılır);
  anahtar ya da geçerli oturum yoksa reddedilir. Bilgisayardaki web arayüzü eskisi gibi şifresiz açılır.
- Şifre düz metin olarak saklanmaz (`data/web_login.json` içinde scrypt özeti). Tarayıcı imzalı, 30 gün
  geçerli bir oturum çerezi alır (HttpOnly, Secure, SameSite=Strict).
- Aynı adresten 15 dakikada 5, toplamda saatte 20 hatalı şifreden sonra giriş bir süre kapanır.
- Şifreyi değiştirince bütün tarayıcıların oturumu kapanır.

Bilgisayar açık ve Mira çalışıyor olmalı.

## Kurulum (bir kere, bu bilgisayarda)

1. `cloudflared`'ı kur ve Cloudflare hesabına bağla (tarayıcıda alan adını seçip onaylarsın):

   ```powershell
   winget install --id Cloudflare.cloudflared -e
   cloudflared tunnel login
   ```

2. Tüneli ve alt alan adını oluştur:

   ```powershell
   cloudflared tunnel create mira
   cloudflared tunnel route dns mira mira.alanadin.com
   ```

3. `data\cloudflared.yml` dosyasını yaz (`<ID>` yerine 2. adımda çıkan tünel kimliği):

   ```yaml
   tunnel: <ID>
   credentials-file: C:\Users\<kullanıcı>\.cloudflared\<ID>.json
   ingress:
     - hostname: mira.alanadin.com
       service: http://localhost:8765
     - service: http_status:404
   ```

4. `.env` dosyasına ekle:

   ```env
   MIRA_ACCESS_KEY=...       # telefon için, en az 24 karakter (android/README.md'deki komutla üret)
   LAN_HTTPS_PORT=8766
   MIRA_PUBLIC_URL=https://mira.alanadin.com
   ```

5. Tarayıcı şifresini belirle (yazarken görünmez, en az 12 karakter):

   ```powershell
   .\.venv\Scripts\python.exe -m mira.web_login
   ```

6. Mira'yı yeniden başlat (masaüstündeki **Mira** kısayolu). Tünel Mira ile birlikte açılır ve kapanır.

Tünel Cloudflare panelinde oluşturulduysa 2. ve 3. adım yerine `.env`'ye `CLOUDFLARE_TUNNEL_TOKEN=...` yazmak da olur.

## Telefonda

Bilgisayarda `http://127.0.0.1:8765/pair` adresindeki QR kodu okut. Kod uzak adresi de taşır.
Ayarlar ekranında "Evin dışında: mira.alanadin.com" yazıyorsa hazırdır.

## Bir cihazın erişimini kaldırmak

- Tarayıcılar: şifreyi değiştir (5. adım); bütün oturumlar kapanır.
- Telefon kaybolursa: `.env`'deki `MIRA_ACCESS_KEY`'i değiştir, Mira'yı yeniden başlat, kalan telefonlarda QR'ı yeniden okut.

## İsteğe bağlı: Cloudflare Access ile ikinci kilit

Cloudflare Zero Trust'ın ücretsiz planı (kart bilgisi ister) açılırsa istekler bilgisayara ulaşmadan
Cloudflare'de de durdurulabilir. Mira bunu da destekler:
- Access uygulaması (`mira.alanadin.com`) + izin verilen e-postalar + telefon için Service Token.
- `.env`: `CF_ACCESS_CLIENT_ID` / `CF_ACCESS_CLIENT_SECRET` (telefona QR ile gider) ve tarayıcı jetonu
  doğrulaması için `CF_ACCESS_TEAM_DOMAIN` / `CF_ACCESS_AUD`.
