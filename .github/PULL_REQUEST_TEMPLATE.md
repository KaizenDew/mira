## Ne değişti? / What changed?
<!-- Kullanıcı ne fark edecek? İlgili issue: #... / What will users notice? Related issue: #... -->

## Nasıl denendi? / How was it tested?
- [ ] `pytest -q`
- [ ] `ruff check .`
- [ ] `web/`: `npm test` ve `npm run build`
- [ ] `android/` değiştiyse `.\android\build.ps1` / if `android/` changed
- [ ] Gerçek kullanımda denendi (bilgisayar / telefon) / Tried for real (PC / phone)

## Güvenlik / Safety
- [ ] Yeni araç varsa `TOOL_RISK`'te doğru risk sınıfında / New tools have the right class in `TOOL_RISK`
- [ ] Anahtar, `.env`, `data/` ya da kişisel bilgi eklenmedi / No keys, `.env`, `data/` or personal data committed
