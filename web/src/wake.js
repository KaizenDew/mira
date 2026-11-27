// "Hey Mira" çağrısını ayıklar.
// Dönüş: çağrı yoksa null; yalnızca ad söylendiyse ""; devamında komut varsa komut.
export function wakeCommand(said, name = "Mira") {
  const wake = name.toLocaleLowerCase("tr");
  const low = said.toLocaleLowerCase("tr");
  const called = low.includes(`hey ${wake}`) || low.startsWith(wake);
  if (!called) return null;
  const escaped = wake.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = new RegExp(`(hey\\s+)?${escaped}[,.!?\\s]*`).exec(low);
  // Küçük harfe çevirme uzunluğu değiştirmediği için aynı konumdan asıl metin kesilir
  return (said.slice(0, match.index) + said.slice(match.index + match[0].length)).trim();
}
