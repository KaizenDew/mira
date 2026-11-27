# Mira'ya evin dışından erişim (Cloudflare)

Mira, bilgisayarını kontrol edebildiği için internete **girişsiz açılmaz**. Kurulum iki kilitten oluşur:

1. **Cloudflare Access**: `mira.alanadin.com` adresine gelen her istek önce Cloudflare'de durur.
   Tarayıcıdan gelen kişi e-postasına gelen tek kullanımlık kodla giriş yapar; yalnızca izin verdiğin
   e-postalar girebilir. Telefon uygulaması bunu bir **hizmet jetonuyla** kendisi yapar.
2. **Mira'nın kendi denetimi**: İstek bilgisayara ulaştığında Mira ya erişim anahtarını (telefon) ya da
   Cloudflare'in imzaladığı giriş jetonunu (tarayıcı) doğrular. Cloudflare'de bir ayar yanlış olsa bile
   kimliksiz istek reddedilir.

Bağlantı **Cloudflare Tunnel** ile kurulur: bilgisayar Cloudflare'e kendisi bağlanır, modemde port
açmak gerekmez, ev IP adresin görünmez.

| Nereden | Nasıl |
|---|---|
| Evde, Android telefon | Wi-Fi üzerinden doğrudan bilgisayara (eskisi gibi) |
| Dışarıda, Android telefon | Uygulama kendiliğinden `mira.alanadin.com` adresine geçer |
| Başka bir telefon, tablet, bilgisayar (iPhone dahil) | Tarayıcıda `https://mira.alanadin.com` → e-posta koduyla giriş |

Bilgisayar açık ve Mira çalışıyor olmalı.

## Cloudflare'de yapılacaklar (bir kere)

[one.dash.cloudflare.com](https://one.dash.cloudflare.com) adresinde Zero Trust panelini aç. İlk kez
açıyorsan bir takım adı seçmen ve **Free** planı seçmen istenir (50 kişiye kadar ücretsiz).

### 1. Tünel

**Networks → Tunnels → Create a tunnel → Cloudflared**, adı `mira`.
Kurulum ekranındaki komutta `--token` ya da `service install` sonrasındaki uzun metin tünel jetonudur;
kopyala. O komutu çalıştırmana gerek yok, Mira tüneli kendisi başlatır.

**Public Hostname** adımında:
- Subdomain: `mira`, Domain: alan adın
- Service: **HTTP**, URL: `localhost:8765`

### 2. Telefon için hizmet jetonu

**Access → Service Auth → Service Tokens → Create Service Token**, adı `mira-telefon`.
**Client ID** ve **Client Secret** değerlerini kopyala (sır yalnızca bir kez gösterilir).

### 3. Giriş kuralı (Access uygulaması)

**Access → Applications → Add an application → Self-hosted**:
- Application name: `Mira`, Domain: `mira` + alan adın
- İki kural (policy) ekle:
  - `Ben` → Action **Allow** → Include **Emails**: kendi e-postan (izin vereceğin başka kişiler de buraya)
  - `Telefon uygulaması` → Action **Service Auth** → Include **Service Token**: `mira-telefon`
- Giriş yöntemi olarak **One-time PIN** açık olsun.

Kaydettikten sonra uygulamanın **Overview** sekmesindeki **Application Audience (AUD) Tag** değerini kopyala.
Takım adresin **Settings → Custom Pages** ya da panelin adres çubuğunda `<takım>.cloudflareaccess.com` olarak görünür.

## Bilgisayarda

`.env` dosyasına ekle (değerleri kimseyle paylaşma):

```env
MIRA_ACCESS_KEY=...            # telefon için, en az 24 karakter (README'deki komutla üret)
LAN_HTTPS_PORT=8766
MIRA_PUBLIC_URL=https://mira.alanadin.com
CLOUDFLARE_TUNNEL_TOKEN=...    # 1. adım
CF_ACCESS_CLIENT_ID=...        # 2. adım
CF_ACCESS_CLIENT_SECRET=...    # 2. adım
CF_ACCESS_TEAM_DOMAIN=takim.cloudflareaccess.com
CF_ACCESS_AUD=...              # 3. adım
```

`cloudflared` kurulu olmalı:

```powershell
winget install --id Cloudflare.cloudflared -e
```

Mira'yı yeniden başlat (masaüstündeki **Mira** kısayolu). Tünel Mira ile birlikte açılır ve kapanır.

## Telefonda

Bilgisayarda `http://127.0.0.1:8765/pair` adresindeki QR kodu **yeniden** okut. Kod artık uzak adresi ve
hizmet jetonunu da taşır. Ayarlar ekranında "Evin dışında: mira.alanadin.com" yazıyorsa hazırdır.

## Bir cihazın erişimini kaldırmak

- Tarayıcı girişi: Access uygulamasındaki `Ben` kuralından e-postayı çıkar.
- Telefon kaybolursa: Service Token'ı sil ve yenisini oluştur, `.env`'yi güncelle, Mira'yı yeniden başlat,
  diğer telefonlarda QR'ı yeniden okut. `MIRA_ACCESS_KEY`'i de değiştir.
