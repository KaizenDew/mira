// Masaüstü HUD'una (mira.desktop_hud) bildirilen kısa metin.

// Masaüstü HUD'u için kısa, düz metin: markdown işaretleri atılır, sondan kırpılır.
export function hudTail(text, max = 160) {
  const clean = (text || "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[*_`#>~]+/g, "")
    .replace(/\s+/g, " ")
    .trim();
  if (clean.length <= max) return clean;
  const cut = clean.slice(-max);
  const space = cut.indexOf(" ");
  return "…" + (space > 0 && space < 30 ? cut.slice(space + 1) : cut);
}

export function hudText(phase, heard, messages) {
  if (phase === "listening") return heard;
  if (phase === "speaking" || phase === "writing") {
    for (let i = messages.length - 1; i >= 0; i--) {
      const m = messages[i];
      if (m.role === "assistant" || (m.role === "note" && m.tone === "reminder")) return hudTail(m.text);
    }
  }
  return "";
}
