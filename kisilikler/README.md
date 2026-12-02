# Kişilikler

Mira'nın konuşma tarzını değiştirmek için bu klasöre bir `.toml` dosyası koy ve `.env` içinde
dosyanın adını seç. Bu klasördeki dosyalar depoya girmez (yalnız bu rehber girer), yani kişiliğin
sende kalır.

```toml
# kisilikler/neseli.toml  ->  .env: MIRA_PERSONA=neseli

# Yazılı sohbette sistem istemine eklenir
prompt = """
Kişiliğin: neşeli ve esprili bir arkadaş gibi konuş. Kısa cümleler kur, arada küçük şakalar yap.
"""

# İsteğe bağlı: Gemini Live sesinin tonu (vurgu, gülme, duraksama)
live_tone = """
SES TONU: gülümseyerek, enerjik ve canlı konuş.
"""

# İsteğe bağlı: true ise son konuşmadan bu yana geçen süre modele bildirilir
# ve sohbet sürerken önceki ruh halini koruması hatırlatılır
time_aware = false
```

Ad yalnız küçük harf, rakam, `-` ve `_` içerebilir. Dosya yoksa ya da okunamazsa Mira
varsayılan kişilikle devam eder ve günlüğe bir uyarı yazar. Dosyayı değiştirince sunucuyu yeniden
başlatmana gerek yok; bir sonraki mesajda yeni hali kullanılır.
