# Gizlilik: Verilerin Nereye Gidiyor?

Mira seni dinleyebilen, ekranını görebilen, maillerini okuyabilen bir asistan. Bu sayfa hangi verinin bilgisayarında kaldığını, hangisinin ne zaman ve kime gittiğini anlatır.

*English summary at the bottom.*

## Kısaca

- **Mira'nın bir sunucusu yok.** Proje sahibi dahil kimse senin verini görmez. Mira tamamen senin bilgisayarında çalışır.
- **İz sürme yok.** Kullanım istatistiği, reklam ya da analiz servisi yok.
- **Hafızan bilgisayarında kalır.** Notlar, hatırlatıcılar, sohbet geçmişi ve öğrendiği bilgiler `data/` klasöründe durur.
- **Bir şey sorduğunda, cevaplamak için gereken kısım seçtiğin yapay zekâ sağlayıcısına gider.** Bu, Mira'nın çalışabilmesi için şart. Hangi sağlayıcıyı kullanacağını sen seçersin.
- **Tamamen internetsiz kullanmak istersen** Ollama'yı seç: bu durumda konuşmaların bilgisayarından çıkmaz (ses ve web araması gibi özellikler yine internet kullanır, aşağıya bak).

## Bilgisayarında kalanlar

Hepsi `data/` klasöründe (ya da `.env`'deki `DATA_DIR` ile seçtiğin yerde) durur:

| Dosya | İçinde ne var |
|---|---|
| `memory.db` | Sohbet geçmişi ve özetleri, notlar, hatırlatıcılar, öğrendiği kalıcı bilgiler, beceriler |
| `tool_calls.log` | Hangi aracın ne zaman çalıştığı (uzun metinler kısaltılır; sağlık ve rehber bilgisi yazılmaz) |
| `logs/mira.log` | Sunucu kaydı: açılış, bağlantılar, hatalar. Sohbet ve mail metni yazılmaz. En fazla 4 MB tutulur |
| `google_token.json`, `spotify_token.json` | Google ve Spotify bağlantı jetonları (şifreli, aşağıya bak) |
| `web_login.json` | Tarayıcı şifrenin özeti (şifrenin kendisi saklanmaz) |
| `vosk-wake/`, `vosk-tr/` | "Hey Mira"yı internetsiz tanıyan ses modelleri |

`.env` dosyasında da API anahtarların durur. `.env` ve `data/` hiçbir zaman GitHub'a gönderilmez (`.gitignore`).

**Anahtarlar, jetonlar ve hafıza şifreli.** `.env`'deki API anahtarları, erişim anahtarı, tünel jetonu ve client secret'lar ile Google/Spotify jetonları Windows'un kendi kullanıcı şifrelemesiyle (DPAPI) `dpapi:...` olarak saklanır. Bunları yalnızca bu bilgisayardaki senin Windows hesabın çözebilir: dosya başka bir bilgisayara ya da başka bir kullanıcıya kopyalanırsa işe yaramaz. Eski düz metin `.env` Mira ilk açıldığında kendiliğinden şifrelenir (`MIRA_ENCRYPT_SECRETS=0` yazarsan şifrelenmez).

Hafıza ve sohbet geçmişi (`memory.db`), günlükler ve `data/` klasöründeki diğer dosyalar Windows'un dosya şifrelemesiyle (EFS) korunur: diskte şifreli durur, yalnızca senin Windows hesabın açar; Mira ve arama her zamanki gibi çalışır. EFS yalnızca Windows Pro, Enterprise ve Education'da (NTFS diskte) vardır; Home sürümünde bu dosyalar şifresiz kalır (`data/logs/mira.log`'da yazar). Ses modelleri (`vosk-*`) ve yedekler şifrelenmez; yedeklerin yeni bilgisayarda açılabilmesi gerekir. `MIRA_ENCRYPT_DATA=0` ile kapanır. Windows bir kez "dosya şifreleme anahtarını yedekle" diye sorabilir: yedeklemen iyi olur, Windows hesabın bozulursa o anahtar olmadan bu dosyalar açılmaz.

Bu şifrelemeler hesabının kendisini korur, hesabın içindekilere karşı korumaz: bilgisayarına senin oturumunla erişen biri (ya da senin hesabınla çalışan bir program) anahtarları da çözebilir. Bu yüzden:

- Windows hesabına şifre koy, bilgisayarın taşınabilirse disk şifrelemeyi (BitLocker ya da Cihaz şifrelemesi) aç.
- `data/` klasörünü başka bir yere kopyalarken ya da paylaşırken içinde hafızanın olduğunu unutma. Bulut yedeğine jetonlar varsayılan olarak girmez; `BACKUP_INCLUDE_SECRETS=1` ile girerse yeni bilgisayarda da çalışsın diye yedekte **şifresiz** durur, o yedeği gizli tut.
- Yeni bir bilgisayara geçince `.env`'deki anahtarları yeniden girmen gerekir (kurulum sihirbazı ya da Ayarlar).
- Bilgisayarın çalınırsa ya da emin olamazsan Google ve Spotify hesaplarından Mira'nın erişimini kaldır, API anahtarlarını sağlayıcının sitesinden yenile.

**Ekran görüntüleri diske kaydedilmez.** Bellekte alınır, yapay zekâya gönderilir ve atılır.

**Silmek istersen:** *"Konuşmalarımızı unut"* dersen (onayla) sohbet geçmişi ve özetler silinir. Ayarlar → Hafıza'dan tek tek bilgi silebilirsin. Her şeyi silmek için Mira'yı kapatıp `data/` klasörünü sil.

## Dışarıya gidenler

### Yapay zekâ sağlayıcısı (Claude, OpenAI, Gemini, NVIDIA, Groq, OpenRouter, DeepSeek, Mistral, xAI ya da kendi adresin)

Her mesajında sağlayıcıya şunlar gider:

- Yazdığın ya da söylediğin mesaj ve sohbetin son kısmı
- Hafızadaki kalıcı bilgilerinden o mesajla ilgili olanlar (ör. "kızının adı Elif")
- Mira'nın o mesaj için çalıştırdığı araçların sonuçları: okuduğu mail, dosya, web sayfası, takvim etkinliği vb.
- *"Ekranıma bak"* dediğinde ekran görüntüsü

Arka planda eski sohbetler özetlenirken ve konuşmalardan kalıcı bilgi çıkarılırken de sohbet metni sağlayıcıya gider. Bu iş için ayrı bir sağlayıcı seçebilirsin (`AI_SUMMARY_PROVIDER`), örneğin internetsiz çalışan Ollama.

Sağlayıcının bu verileri nasıl sakladığı ve modellerini eğitmek için kullanıp kullanmadığı **o sağlayıcının kendi politikasına bağlıdır.** Özellikle ücretsiz katmanlarda (ör. Gemini ücretsiz kotası) veriler hizmeti geliştirmek için kullanılabilir. Kullandığın sağlayıcının gizlilik politikasını oku.

### Canlı sohbet ve canlı ekran (Gemini Live)

Gemini anahtarı girdiysen canlı sohbette **sesin** Google'a gider. *"Ekranıma bak"* dediğinde **ekran görüntüleri** de gider (yalnızca ekran değişince yeni kare gönderilir). Açık olduğu sürece arayüzde kırmızı **Ekranı görüyor** göstergesi yanar. Görüntüler kaydedilmez.

### Mira'nın sesi (Microsoft Edge sesleri)

Mira'nın Türkçe cevapları `edge-tts` ile sese çevrilir. Bunun için **Mira'nın söyleyeceği cevap metni** Microsoft'un sesli okuma servisine gider. Senin sesin gitmez. ElevenLabs anahtarı girdiysen cevap metni ElevenLabs'e gider.

### Seni duyma (konuşmayı yazıya çevirme)

- **"Hey Mira" uyandırma sözü:** Bilgisayarda ve telefonda tamamen internetsiz algılanır (Vosk). Uyandırma sözünü bekleyen ses hiçbir yere gönderilmez.
- **Alkışla uyandırma:** Ses yalnızca tarayıcıda ölçülür, hiçbir yere gönderilmez.
- **Tarayıcıdan konuşunca:** Konuşma, tarayıcının kendi konuşma tanıma servisiyle yazıya çevrilir. Chrome ve Edge bunun için sesi genellikle Google'ın ya da Microsoft'un sunucularına gönderir.
- **Telefonda konuşunca:** Telefonun konuşma tanıma servisi kullanılır (çoğu Android telefonda Google).
- **Bilgisayarda tarayıcısız konuşunca:** Gemini Live varsa ses Google'a gider. Yoksa konuşma bilgisayarda, internetsiz yazıya çevrilir (Vosk).

### Bağladığın hesaplar

- **Google (Gmail, Takvim, Görevler, Drive, YouTube, Kişiler, Health):** Mira bu verileri yalnızca sen istediğinde ya da kendiliğinden haber verme (`PROACTIVE`) açıksa okur. Okuduğu içerik cevap için yapay zekâ sağlayıcısına gider (yukarıya bak). Google'a bağlanmak için kendi Google geliştirici hesabını kullanırsın, araya başka kimse girmez.
- **Spotify:** Çalan şarkı ve çalma listeleri için Spotify'a bağlanır.

### MCP sunucuları

`data/mcp.json`'a bir MCP sunucusu eklediysen ([MCP.md](MCP.md)), o sunucunun aracına verilen bilgiler (ör. aranan sözcük, dosya adı) o sunucuya gider ve sunucunun döndürdüğü cevap yapay zekâ sağlayıcısına gider. Bilgisayarında çalışan bir sunucu verileri başka bir yere gönderebilir; internetteki bir sunucuya (`url`) giden her şey bilgisayarından çıkar. Ne yaptığı o sunucunun kendisine bağlıdır. Mira'nın elinde değildir. Hiç sunucu eklemediysen (varsayılan) hiçbir şey gitmez.

### Diğer internet istekleri

- **Web araması ve sayfa okuma:** Aradığın sözcükler DuckDuckGo'ya, açtığı sayfalar o sitelere gider.
- **Hava durumu:** Şehir adı `wttr.in` servisine gider.
- **Müzik arama:** Şarkı adı Apple'ın iTunes arama servisine ve YouTube'a gidebilir.
- **Ses modelleri:** İlk kullanımda Vosk modelleri `alphacephei.com`'dan bir kez indirilir.
- **Güncelleme denetimi:** En çok 12 saatte bir GitHub'a (`api.github.com`) Mira'nın son sürüm numarası sorulur. Yalnızca herkese açık sürüm listesi istenir, kişisel hiçbir bilgi gitmez. `MIRA_UPDATE_CHECK=0` ile kapanır.

### Telefon ve uzaktan erişim

- **Aynı Wi-Fi'de:** Telefonla bilgisayar arasındaki trafik şifreli (HTTPS) gider, internete çıkmaz.
- **Evin dışından (Cloudflare Tunnel):** Açtıysan trafik Cloudflare üzerinden geçer. Bağlantı şifrelidir, ama Cloudflare bir ara nokta olarak trafiği görebilecek konumdadır. Kapalıyken (varsayılan) hiçbir şey Cloudflare'e gitmez.

### Yedekler

Bulut yedeği seçtiysen hafıza yedeği OneDrive, Google Drive ya da Dropbox'a gider. Bağlantı jetonları ve tarayıcı şifresi varsayılan olarak yedeğe girmez.

## Önerilerim

- Hassas bir şey konuşacaksan (sağlık, para, iş sırları) kullandığın sağlayıcının politikasını bildiğinden emin ol, ya da Ollama kullan.
- Ekranı görme açıkken ekranda şifre ya da özel bir belge bırakma.
- Mira şifre ve kart numarası gibi bilgileri hafızasına kaydetmez. Yine de bunları ona söyleme.

---

## English summary

Mira has **no server of its own and no telemetry**: nobody, including the maintainer, sees your data. Memory, notes, chat history and tokens stay in the local `data/` folder. Screenshots are never written to disk. API keys and Google/Spotify tokens are encrypted with Windows DPAPI, and `memory.db`, logs and the other files in `data/` with Windows EFS (Pro/Enterprise/Education only; on Home they stay unencrypted; `MIRA_ENCRYPT_DATA=0` turns it off). Both are tied to your Windows account: anything running as you can still read them, so use an account password and disk encryption (BitLocker / Device encryption), and back up the EFS key if Windows asks. The server log (`data/logs/mira.log`) records events and errors, not chat or mail text.

What leaves your computer: your messages, relevant memory facts, tool results (mail, files, web pages, calendar) and screenshots you ask about go to the **AI provider you choose**. Background summaries also go to a provider (configurable via `AI_SUMMARY_PROVIDER`). How that data is stored or used for training depends on the provider's own policy, especially on free tiers. Gemini Live sends your voice, plus screen frames when screen sharing is on. Mira's spoken replies are sent as text to Microsoft's Edge text-to-speech service. The "Hey Mira" wake word is detected fully offline (Vosk). Browser and phone dictation use the browser's or phone's speech service, usually Google or Microsoft. Web searches go to DuckDuckGo, weather lookups to wttr.in, and music searches to iTunes and YouTube. Remote access, if you enable it, goes through Cloudflare. MCP servers you add in `data/mcp.json` receive the arguments of their tool calls, and what they do with them is up to each server; none are configured by default. With Ollama selected, conversations stay on your computer.
