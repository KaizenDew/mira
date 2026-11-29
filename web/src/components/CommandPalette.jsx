import React, { useEffect, useMemo, useRef, useState } from "react";
import { CornerDownLeft, Search } from "lucide-react";

// Ctrl+K: rutinler, profiller, hazır komutlar ve ayarlar tek yerde. Yazdığın şey hiçbirine
// uymuyorsa Enter doğrudan Mira'ya gönderir.
export default function CommandPalette({ open, onClose, mira, onOpenSettings, onOpenStats, onToggleTheme }) {
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const inputRef = useRef(null);

  useEffect(() => {
    if (open) {
      setQ("");
      setIdx(0);
      setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  const items = useMemo(() => {
    const list = [
      ...mira.memory.routines.map((r) => ({ group: "Beceri", label: r.name, hint: r.prompt, run: () => mira.send(r.prompt) })),
      ...mira.memory.profiles.map((p) => ({ group: "Profil", label: `${p.name} profilini başlat`, hint: (p.apps || []).join(", "), run: () => mira.send(`'${p.name}' çalışma profilini başlat.`) })),
      { group: "Komut", label: "Ekranıma bak", run: () => mira.send("Ekranıma bak, ne görüyorsun?") },
      { group: "Komut", label: "Bilgisayarı tara", run: () => mira.send("Sistemimi tara ve sorun varsa söyle.") },
      { group: "Komut", label: "Şu an ne çalıyor?", run: () => mira.send("Spotify'da şu an ne çalıyor?") },
      { group: "Komut", label: "Günlük özet", run: () => mira.send("Bugünkü özetimi ver.") },
      { group: "Ayar", label: mira.speak ? "Sesli yanıtı kapat" : "Sesli yanıtı aç", run: () => mira.setSpeak(!mira.speak) },
      { group: "Ayar", label: mira.wakeMode ? `"Hey ${mira.config.assistant_name}" modunu kapat` : `"Hey ${mira.config.assistant_name}" modunu aç`, run: () => mira.toggleWake(!mira.wakeMode) },
      { group: "Ayar", label: "Temayı değiştir", run: onToggleTheme },
      { group: "Ayar", label: "Ses ve ayarlar…", run: onOpenSettings },
      { group: "Ayar", label: "Durum ve kullanım", hint: "araçlar, hatalar, yanıt süresi, yedek", run: onOpenStats },
      { group: "Ayar", label: "Durum ve kullanım…", hint: "araçlar, hatalar, yanıt süresi, yedek", run: onOpenStats },
      { group: "Ayar", label: "Sohbeti temizle", run: mira.clear },
    ];
    const needle = q.trim().toLocaleLowerCase("tr");
    if (!needle) return list;
    return list.filter((i) => `${i.label} ${i.hint || ""} ${i.group}`.toLocaleLowerCase("tr").includes(needle));
  }, [mira, q, onOpenSettings, onOpenStats, onToggleTheme]);

  useEffect(() => { setIdx(0); }, [q]);

  if (!open) return null;

  const run = (item) => {
    onClose();
    if (item) item.run();
    else if (q.trim()) mira.send(q);
  };

  return (
    <div className="scrim" onMouseDown={onClose}>
      <div className="palette" role="dialog" aria-label="Komut paleti" onMouseDown={(e) => e.stopPropagation()}>
        <div className="palette-input">
          <Search size={16} />
          <input
            ref={inputRef}
            value={q}
            placeholder="Bir komut ara ya da doğrudan yaz…"
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(i + 1, items.length - 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(i - 1, 0)); }
              else if (e.key === "Enter") { e.preventDefault(); run(items[idx]); }
              else if (e.key === "Escape") onClose();
            }}
          />
          <kbd>Esc</kbd>
        </div>
        <ul className="palette-list">
          {items.map((it, i) => (
            <li key={`${it.group}-${it.label}`}>
              <button type="button" className={i === idx ? "on" : ""} onMouseEnter={() => setIdx(i)} onClick={() => run(it)}>
                <span className="pg">{it.group}</span>
                <span className="pl">{it.label}</span>
                {it.hint && <span className="ph">{it.hint}</span>}
                {i === idx && <CornerDownLeft size={13} className="pe" />}
              </button>
            </li>
          ))}
          {!items.length && q.trim() && (
            <li className="palette-send">
              <button type="button" className="on" onClick={() => run(null)}>
                <span className="pg">Gönder</span>
                <span className="pl">“{q.trim()}”</span>
                <CornerDownLeft size={13} className="pe" />
              </button>
            </li>
          )}
        </ul>
      </div>
    </div>
  );
}
