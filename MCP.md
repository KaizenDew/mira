# Mira'ya Yeni Yetenek Eklemek (MCP)

*English summary at the bottom.*

Mira, **MCP (Model Context Protocol)** sunucularına bağlanabilir. MCP, yapay zekâ asistanlarına araç eklemek için kullanılan açık bir standarttır. Claude Desktop, Cursor ve VS Code gibi uygulamalar da aynı sunucuları kullanır, yani hazırda yazılmış yüzlerce sunucu var: dosyalar, GitHub, veritabanları, akıllı ev, not uygulamaları...

Bağladığın sunucunun araçları Mira'nın kendi araçlarının yanına eklenir. *"Notlar klasöründe geçen haftaki toplantı dosyasını bul"* gibi bir şey istediğinde Mira uygun aracı kendisi seçer. Kod yazman gerekmez.

## Bir sunucu nasıl eklenir?

1. Proje klasöründeki `mcp.example.json` dosyasını `data/mcp.json` olarak kopyala (içinde aşağıdaki denenmiş sunucular var).
2. İstemediklerini sil, yenilerini ekle. Kullanmak istediğin sunucunun sayfasında genellikle Claude Desktop için bir ayar örneği vardır, onu `"mcpServers"` içine olduğu gibi yapıştırabilirsin.
3. Mira'da **Ayarlar → Bağlantılar (MCP) → Yeniden yükle** düğmesine bas (ya da Mira'yı yeniden başlat).
4. Sunucu "bağlı" görünüyorsa hazırdır. Adına tıklayınca araçları listelenir.

`npx` ile çalışan sunucular için [Node.js](https://nodejs.org) kurulu olmalı. Mira'nın kurulumu zaten Node.js kurar.

## Denenmiş sunucular

Bunlar Mira'da gerçek modelle denendi ve iyi çalışıyor. Hepsi ücretsiz, hiçbiri hesap ya da anahtar istemiyor. `mcp.example.json` tam olarak bu listedir: `data/mcp.json` olarak kopyalaman yeterli.

| Ad | Ne yapar | Örnek istek | Onay |
|---|---|---|---|
| `exa` ([Exa](https://exa.ai)) | Web'de arar ve sayfa içeriğini getirir | *"Exa ile ara: bu hafta çıkan Python sürümü hangisi?"* | Sormaz |
| `tarayici` ([Playwright MCP](https://github.com/microsoft/playwright-mcp)) | Görünmez bir Edge penceresinde siteyi açar, okur, tıklar, form doldurur. JavaScript ile yüklenen sayfaları da okur. | *"Tarayıcıyla python.org/downloads'u aç, son sürüm ne?"* | Sayfa açma ve okuma sormaz. Tıklama, yazma ve form doldurma her seferinde sorar. |
| `deepwiki` ([DeepWiki](https://deepwiki.com)) | Herkese açık GitHub depolarını açıklar | *"DeepWiki'ye sor: fastapi/fastapi'de Depends nasıl çalışıyor?"* | İlk soruyu sormaz |
| `context7` ([Context7](https://context7.com)) | Kütüphanelerin güncel belgelerini getirir | *"Context7 ile React useEffect temizleme örneği"* | Sormaz |
| `mslearn` ([Microsoft Learn](https://learn.microsoft.com)) | Microsoft, Windows, Azure ve .NET belgelerinde arar | *"Microsoft dokümanlarına göre PowerShell'de kalıcı ortam değişkeni"* | Sormaz |
| `cloudflare-docs` | Cloudflare belgelerinde arar | *"Cloudflare belgelerine göre tüneli servis olarak kurma"* | Sormaz |

Toplam 22 araç. Notlar:
- Exa ve Context7'nin anahtarsız kullanımında günlük bir sınır var. Çok kullanırsan kendi sitelerinden ücretsiz anahtar alıp `headers` ile ekleyebilirsin.
- Bu sunuculara yalnızca sorduğun şey gider. Tarayıcı ise açtığı sitelere normal bir ziyaretçi gibi girer. Senin hesaplarına giriş yapmış değildir, çerezleri de saklamaz (`--isolated`). Sayfa kayıtlarını `data/playwright-mcp/` klasörüne yazar.
- Bir istekte dışarıdan gelen metin okunduktan sonra, salt okuma olmayan araçlar (sayfa açma, DeepWiki'ye ikinci soru gibi) güvenlik için yine onay ister (aşağıdaki Güvenlik bölümüne bak).
- Hesap gerektiren sunucular (GitHub, Notion, Slack...) bu listede yok. Bunların çoğu "Google ile giriş yap" tarzı bir giriş (OAuth) istiyor, Mira bunu henüz desteklemiyor. API anahtarıyla bağlanan sürümleri eklenebilir, ama burada denenmedi.

## Ayar dosyası

```json
{
  "mcpServers": {
    "notlar": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:/Users/Kullanici/Documents/Notlar"],
      "trust": "read_only"
    },
    "uzak-sunucu": {
      "url": "https://ornek.com/mcp",
      "headers": { "Authorization": "Bearer ${UZAK_SUNUCU_ANAHTARI}" },
      "tools": ["search", "get_item"]
    }
  },
  "maxTools": 40
}
```

Her sunucu için:

| Alan | Ne işe yarar |
|---|---|
| `command`, `args` | Bilgisayarında çalışan bir sunucuyu başlatan komut. |
| `env` | Sunucuya verilen ortam değişkenleri (ör. bir API anahtarı). |
| `cwd` | Komutun çalışacağı klasör (isteğe bağlı). |
| `url`, `headers` | İnternetteki bir sunucunun adresi ve istekle giden başlıklar. `command` ile `url`'den yalnızca biri yazılır. |
| `trust` | `"ask"` (varsayılan): her araç onay ister. `"read_only"`: sunucunun yalnızca okuma yaptığını söylediği araçlar onaysız çalışır, diğerleri yine onay ister. |
| `tools` | Yalnızca bu araçlar açılır. Yazmazsan sunucunun bütün araçları açılır. |
| `autoApprove` | Onay sormadan çalışacak araçların listesi (ör. `["ask_wiki_question"]`). Sunucu araçlarını "salt okuma" diye işaretlemiyorsa ama sen aracın hiçbir şeyi değiştirmediğini biliyorsan kullan. Adı Cline'daki aynı alanla ortaktır. |
| `disabled` | `true` ise sunucu başlatılmaz. Ayarlar ekranındaki düğme bunu değiştirir. |
| `timeout` | Bir araç çağrısı için beklenecek en uzun süre, saniye (varsayılan 60). |

`maxTools`, Mira'ya eklenecek MCP araçlarının toplam sınırıdır (varsayılan 40). Model her mesajda bütün araçların tanımını okur. Araç sayısı arttıkça cevaplar yavaşlar ve model yanlış aracı seçmeye başlar. Sınır aşılınca fazlası kapatılır ve Ayarlar'da gösterilir. En iyisi `tools` ile yalnızca kullandığın araçları açmak.

### Şifre ve anahtarlar

Anahtarları `mcp.json`'a doğrudan yazma. Yerine `${AD}` yaz ve değeri `.env` dosyasına ekle:

```
# .env
UZAK_SUNUCU_ANAHTARI=buraya-anahtar
```

`${AD}` yazımı `env`, `args`, `url` ve `headers` içinde çalışır. `.env`'de olmayan bir ad yazarsan sunucu açılmaz ve Ayarlar'da hangi adın eksik olduğu yazar.

## Güvenlik

**Bir MCP sunucusu, bilgisayarında senin yetkinle çalışan bir programdır.** Bir uygulama kurmak gibidir: yalnızca güvendiğin, kaynağını bildiğin sunucuları ekle.

Mira bu yüzden MCP araçlarına temkinli davranır:

- MCP araçları varsayılan olarak **her seferinde onay ister**. Onay penceresinde aracın hangi sunucudan geldiği yazar.
- `trust: "read_only"` dersen yalnızca sunucunun "salt okuma" diye işaretlediği araçlar onaysız çalışır. Bu işareti sunucunun kendisi koyar. Güvenmediğin bir sunucuya bu ayarı verme.
- `autoApprove` listesine yazdığın araçlar onaysız çalışır. Bu senin açık kararın olduğu için sunucunun "yıkıcı" işaretinden önce gelir (Playwright gibi bazı sunucular sayfa açmayı bile "yıkıcı" işaretler). Buraya yalnızca ne yaptığını bildiğin araçları yaz. Ayarlar ekranı, listede olup sunucuda bulunmayan adları (yazım hatası) gösterir.
- Aynı oturumda dışarıdan gelen bir metin (web sayfası, mail, herhangi bir MCP cevabı) okunduktan sonra yalnızca onaysız **ve** salt okuma olan araçlar onaysız kalır. `autoApprove`'daki bir sayfa açma ya da soru sorma aracı o noktadan sonra yine onay ister; böylece bir sayfadaki gizli talimat aracı onaysız kullanıp verini başka bir yere taşıyamaz.
- Sunucunun "yıkıcı" diye işaretlediği araçlar, `autoApprove`'da değillerse güvenlik modu `autonomous` olsa bile onay ister.
- `SECURITY_MODE=safe_only` iken onay isteyen MCP araçları engellenir. Onaysız olanlar (`read_only` ya da `autoApprove`) Mira'nın diğer güvenli araçları gibi çalışır.
- Bir MCP aracından dönen her cevap **dışarıdan gelen metin** sayılır, tıpkı bir mail ya da web sayfası gibi. İçinde "şunu da yap" gibi bir talimat olsa bile Mira bunu uygulamaz. Aynı istekteki sonraki riskli işlemler senin onayını bekler.
- Sunucunun hata mesajları ve kayıtları `data/logs/mcp-<sunucu>.log` dosyasına yazılır. Araç çağrıları da diğer araçlar gibi `data/tool_calls.log`'a kaydedilir. MCP sonuçlarının içeriği bu dosyaya yazılmaz.

Hangi verinin nereye gittiği: MCP aracına verilen bilgiler o sunucuya gider. İnternetteki bir sunucuysa bilgisayarından çıkar. Ayrıntı: [GIZLILIK.md](GIZLILIK.md).

## Kendi sunucunu yazmak

Mira'nın yapamadığı bir şeyi eklemek istiyorsan küçük bir MCP sunucusu yazabilirsin. Python ile yazılmış en kısa örnek:

```python
# hava_sunucum.py
from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

server = MCPServer("hava")


@server.tool(annotations=ToolAnnotations(read_only_hint=True))
def sicaklik(sehir: str) -> str:
    """Bir şehrin şu anki sıcaklığını söyler."""
    return f"{sehir}: 21 derece"  # burada gerçek bir servise sorabilirsin


if __name__ == "__main__":
    server.run()
```

Fonksiyonun açıklaması (`"""..."""`) modele aracın ne işe yaradığını anlatır. Türkçe ve açık yaz. Sonra `data/mcp.json`'a ekle:

```json
"hava": {
  "command": "C:/Users/Kullanici/Mira/.venv/Scripts/python.exe",
  "args": ["C:/Users/Kullanici/hava_sunucum.py"],
  "trust": "read_only"
}
```

Gerçek bir örnek için [tests/fixtures/mcp_demo_server.py](tests/fixtures/mcp_demo_server.py) dosyasına bak. Mira'nın testleri bu sunucuyu kullanır. Başka diller (TypeScript, Go, C#...) için resmi kitaplıklar: <https://modelcontextprotocol.io>.

Yazdığın sunucuyu başkalarıyla paylaşmak istersen GitHub'a koyup bir *issue* ile haber verebilirsin. İyi çalışan sunucuları bu sayfada listeleyebiliriz.

## Şimdilik desteklenmeyenler

- Google ya da GitHub girişi gibi **OAuth ile bağlanan** internet sunucuları. Şimdilik yalnızca `headers` içine yazılan bir anahtarla bağlanan sunucular çalışır.
- MCP'nin araçlar dışındaki özellikleri: kaynaklar (*resources*), hazır komutlar (*prompts*) ve sunucunun Mira'nın yapay zekâsına soru sorması (*sampling*).
- Araçların döndürdüğü görseller modele gösterilmez, yalnızca metin kullanılır.

## Sorun giderme

- **Sunucu çökerse** Mira onu kendiliğinden yeniden başlatır ve sıradaki çağrı sunucunun açılmasını bekler. Çökmeye yol açan çağrı tekrarlanmaz, çünkü işi yarım kalmış olabilir. 5 dakikada 3 kez üst üste çöken sunucu bırakılır; Ayarlar'da "üst üste çöktü" yazar, düzelttikten sonra **Yeniden yükle**'ye bas.
- **Araç cevap vermezse** `timeout` saniyesi (varsayılan 60, en az 1) dolunca Mira beklemeyi bırakır ve modele bildirir.
- **`mcp.json` okunamazsa** Ayarlar'da nedeni yazar. En sık iki hata: Windows yollarındaki tek `\` (yerine `/` kullan, ör. `C:/Users/...`) ve JSON'a yazılan yorum satırları ya da fazladan virgül.

- **"Program bulunamadı":** `command`'daki program kurulu değil ya da PATH'te yok. `npx` için Node.js'i kur, sonra Mira'yı yeniden başlat.
- **"Sunucu zamanında açılmadı":** `npx` sunucuyu ilk seferde indirir, bu biraz sürebilir. **Yeniden yükle**'ye bas.
- **"`.env` dosyasında eksik":** `${AD}` ile andığın değişkeni `.env`'ye ekle.
- Daha fazla ayrıntı için `data/logs/mcp-<sunucu>.log` dosyasına bak.

---

## English summary

Mira is an MCP client. `mcp.example.json` holds servers tested with Mira that need no account or key: Exa (web search), Playwright (headless Edge browser, page opening and reading without approval, clicks and typing with approval), DeepWiki, Context7, Microsoft Learn and Cloudflare docs, 22 tools in total. Copy `mcp.example.json` to `data/mcp.json`, add servers in the same `"mcpServers"` format used by Claude Desktop and Cursor (`command`/`args`/`env` for local servers, `url`/`headers` for Streamable HTTP servers), then press **Settings → Bağlantılar (MCP) → Yeniden yükle**. Write secrets as `${NAME}` and put the value in `.env`.

Mira-specific fields: `trust` (`"ask"` by default; `"read_only"` lets tools the server marks read-only run without approval), `tools` (allow list), `autoApprove` (tools that run without approval, same field name as Cline; this explicit choice overrides the server's destructive hint, but after untrusted text has been read in the session only read-only tools stay approval-free), `disabled`, `timeout` (seconds). `maxTools` caps the total number of MCP tools exposed to the model (default 40).

Security: an MCP server is a program running with your permissions, so only add servers you trust. MCP tools ask for approval by default. Tools marked destructive ask even in `autonomous` mode. In `safe_only`, MCP tools that need approval are blocked. Every MCP result is treated as untrusted text, like mail or web pages, so later risky actions in the same request need approval. Crashed servers are restarted automatically (the call that crashed it is not repeated; at most 3 restarts in 5 minutes), and the next call waits for the restart. Not supported yet: OAuth-protected remote servers, resources, prompts, sampling, and image results.
