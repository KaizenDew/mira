// "Hey Mira" çağrısını ayıklar.
// Dönüş: çağrı yoksa null; yalnızca ad söylendiyse ""; devamında komut varsa komut.
// Ad tek başına bir kelime olmalı: "miras", "Miraç", "hey miralay" çağrı değildir (kalabalıkta
// başkalarının sözü yanlışlıkla Mira'yı açıyordu, 2026-12-01).
export function wakeCommand(said, name = "Mira") {
  const wake = name.toLocaleLowerCase("tr");
  const low = said.toLocaleLowerCase("tr");
  const escaped = wake.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  // Başta "Mira" ya da herhangi bir yerde "hey Mira"; ardından harf gelmemeli
  const match = new RegExp(`(^|hey\\s+)${escaped}(?![\\p{L}\\p{N}])[,.!?\\s]*`, "u").exec(low);
  if (!match) return null;
  if (match[1] === "" && match.index !== 0) return null;
  if (match[1] !== "" && match.index > 0 && /[\p{L}\p{N}]/u.test(low[match.index - 1])) return null;
  // Küçük harfe çevirme uzunluğu değiştirmediği için aynı konumdan asıl metin kesilir
  return (said.slice(0, match.index) + said.slice(match.index + match[0].length)).trim();
}
